
"""Immutable manifest contracts for approved execution source snapshots.

The manifest records the exact files materialized from an approved Git tree.
Its fingerprint provides deterministic integrity identification, not
authentication or proof that a materialized directory is trustworthy.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata

from dataclasses import dataclass
from typing import Final


SNAPSHOT_MANIFEST_SCHEMA_VERSION: Final[str] = "1.0"

MAX_SNAPSHOT_FILES: Final[int] = 500
MAX_SNAPSHOT_FILE_SIZE_BYTES: Final[int] = 2 * 1024 * 1024
MAX_SNAPSHOT_TOTAL_SIZE_BYTES: Final[int] = 20 * 1024 * 1024
MAX_SNAPSHOT_PATH_BYTES: Final[int] = 512
MAX_SNAPSHOT_PATH_DEPTH: Final[int] = 21

_GIT_OBJECT_ID_RE = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

_ALLOWED_GIT_MODES = frozenset({"100644", "100755"})

_WINDOWS_INVALID_CHARACTERS = frozenset('<>:"|?*')

_WINDOWS_RESERVED_NAMES = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{number}" for number in range(1, 10)),
        *(f"LPT{number}" for number in range(1, 10)),
    }
)


def _require_exact_string(value: object, field_name: str) -> None:
    if type(value) is not str or not value:
        raise ValueError(f"{field_name} must be a non-empty string.")


def _validate_hex_digest(
    value: object,
    *,
    field_name: str,
    pattern: re.Pattern[str],
) -> None:
    if type(value) is not str or pattern.fullmatch(value) is None:
        raise ValueError(f"{field_name} has an invalid format.")


def validate_snapshot_relative_path(relative_path: object) -> None:
    """Validate a portable, repository-relative snapshot file path."""

    _require_exact_string(relative_path, "relative_path")

    try:
        encoded_path = relative_path.encode("utf-8", errors="strict")
    except UnicodeEncodeError as exc:
        raise ValueError(
            "relative_path must contain valid UTF-8 characters."
        ) from exc

    if len(encoded_path) > MAX_SNAPSHOT_PATH_BYTES:
        raise ValueError("relative_path exceeds the maximum path length.")

    if unicodedata.normalize("NFC", relative_path) != relative_path:
        raise ValueError("relative_path must use NFC Unicode normalization.")

    if (
        relative_path.startswith("/")
        or "\\" in relative_path
        or "\x00" in relative_path
        or ":" in relative_path
    ):
        raise ValueError("relative_path must be a safe relative POSIX path.")

    parts = relative_path.split("/")

    if len(parts) > MAX_SNAPSHOT_PATH_DEPTH:
        raise ValueError("relative_path exceeds the maximum directory depth.")

    if any(part in {"", ".", ".."} for part in parts):
        raise ValueError("relative_path contains an unsafe path component.")

    for part in parts:
        if part.endswith((".", " ")):
            raise ValueError(
                "relative_path components cannot end with dots or spaces."
            )

        if any(
            character in _WINDOWS_INVALID_CHARACTERS
            or ord(character) < 32
            or ord(character) == 127
            for character in part
        ):
            raise ValueError(
                "relative_path contains a platform-invalid character."
            )

        if part.casefold() == ".git":
            raise ValueError("relative_path cannot contain a .git component.")

        device_name = part.split(".", maxsplit=1)[0].upper()

        if device_name in _WINDOWS_RESERVED_NAMES:
            raise ValueError(
                "relative_path contains a reserved Windows device name."
            )


@dataclass(frozen=True, slots=True)
class ExecutionSnapshotFile:
    """Immutable metadata and content identity for one snapshot file."""

    relative_path: str
    git_mode: str
    git_object_id: str
    size_bytes: int
    content_sha256: str

    def __post_init__(self) -> None:
        validate_snapshot_relative_path(self.relative_path)

        if type(self.git_mode) is not str or self.git_mode not in _ALLOWED_GIT_MODES:
            raise ValueError("git_mode must be 100644 or 100755.")

        _validate_hex_digest(
            self.git_object_id,
            field_name="git_object_id",
            pattern=_GIT_OBJECT_ID_RE,
        )

        if type(self.size_bytes) is not int or self.size_bytes < 0:
            raise ValueError("size_bytes must be a non-negative integer.")

        if self.size_bytes > MAX_SNAPSHOT_FILE_SIZE_BYTES:
            raise ValueError(
                "size_bytes exceeds the maximum snapshot file size."
            )

        _validate_hex_digest(
            self.content_sha256,
            field_name="content_sha256",
            pattern=_SHA256_RE,
        )


@dataclass(frozen=True, slots=True)
class ExecutionSnapshotManifest:
    """Immutable description of the exact approved source snapshot."""

    repository_fingerprint: str
    revision: str
    tree: str
    files: tuple[ExecutionSnapshotFile, ...]
    total_size_bytes: int

    def __post_init__(self) -> None:
        _validate_hex_digest(
            self.repository_fingerprint,
            field_name="repository_fingerprint",
            pattern=_SHA256_RE,
        )

        _validate_hex_digest(
            self.revision,
            field_name="revision",
            pattern=_GIT_OBJECT_ID_RE,
        )

        _validate_hex_digest(
            self.tree,
            field_name="tree",
            pattern=_GIT_OBJECT_ID_RE,
        )

        if len(self.revision) != len(self.tree):
            raise ValueError(
                "revision and tree must use the same Git object format."
            )

        if type(self.files) is not tuple:
            raise ValueError("files must be an immutable tuple.")

        if not 1 <= len(self.files) <= MAX_SNAPSHOT_FILES:
            raise ValueError(
                f"files must contain between 1 and {MAX_SNAPSHOT_FILES} entries."
            )

        if any(type(item) is not ExecutionSnapshotFile for item in self.files):
            raise ValueError(
                "files must contain only ExecutionSnapshotFile instances."
            )
        if any(
            len(item.git_object_id) != len(self.revision)
            for item in self.files
        ):
            raise ValueError(
                "All file Git object IDs must use the repository object format."
            )

        paths = [item.relative_path for item in self.files]

        if paths != sorted(paths, key=lambda path: path.encode("utf-8")):
            raise ValueError("files must be ordered by UTF-8 path bytes.")

        if len(paths) != len(set(paths)):
            raise ValueError("files cannot contain duplicate paths.")

        file_path_set = set(paths)
        directory_spellings: dict[str, str] = {}
        folded_file_paths: set[str] = set()

        for path in paths:
            components = path.split("/")
            parent_components: list[str] = []

            for index, component in enumerate(components):
                parent_components.append(component)
                current_path = "/".join(parent_components)
                folded_path = current_path.casefold()

                if index < len(components) - 1:
                    if folded_path in folded_file_paths:
                        exact_file_path = next(
                            (
                                existing_path
                                for existing_path in file_path_set
                                if existing_path.casefold() == folded_path
                            ),
                            None,
                        )

                        if exact_file_path == current_path:
                            raise ValueError(
                                "A snapshot file cannot also be a parent directory."
                            )

                        raise ValueError(
                            "A snapshot file cannot have a "
                            "case-insensitive directory collision."
                        )

                    existing_spelling = directory_spellings.get(folded_path)

                    if (
                        existing_spelling is not None
                        and existing_spelling != current_path
                    ):
                        raise ValueError(
                            "files cannot contain case-insensitive "
                            "directory collisions."
                        )

                    directory_spellings[folded_path] = current_path

                    if current_path in file_path_set:
                        raise ValueError(
                            "A snapshot file cannot also be a parent directory."
                        )
                else:
                    if folded_path in folded_file_paths:
                        raise ValueError(
                            "files cannot contain case-insensitive path collisions."
                        )

                    if folded_path in directory_spellings:
                        raise ValueError(
                            "A snapshot file cannot collide with a directory."
                        )

                    folded_file_paths.add(folded_path)

        calculated_total = sum(item.size_bytes for item in self.files)

        if type(self.total_size_bytes) is not int or self.total_size_bytes < 0:
            raise ValueError(
                "total_size_bytes must be a non-negative integer."
            )

        if self.total_size_bytes != calculated_total:
            raise ValueError(
                "total_size_bytes does not match the sum of file sizes."
            )

        if calculated_total > MAX_SNAPSHOT_TOTAL_SIZE_BYTES:
            raise ValueError(
                "Snapshot exceeds the maximum total source size."
            )

    def validated_copy(self) -> ExecutionSnapshotManifest:
        """Return a newly constructed manifest after revalidating all fields."""

        if type(self) is not ExecutionSnapshotManifest:
            raise TypeError(
                "manifest must be an exact ExecutionSnapshotManifest."
            )
        if type(self.files) is not tuple:
            raise ValueError("files must be an immutable tuple.")

        validated_files = []

        for item in self.files:
            if type(item) is not ExecutionSnapshotFile:
                raise TypeError(
                    "manifest files must be exact ExecutionSnapshotFile objects."
                )

            validated_files.append(
                ExecutionSnapshotFile(
                    relative_path=item.relative_path,
                    git_mode=item.git_mode,
                    git_object_id=item.git_object_id,
                    size_bytes=item.size_bytes,
                    content_sha256=item.content_sha256,
                )
            )

        return ExecutionSnapshotManifest(
            repository_fingerprint=self.repository_fingerprint,
            revision=self.revision,
            tree=self.tree,
            files=tuple(validated_files),
            total_size_bytes=self.total_size_bytes,
        )

    def to_canonical_bytes(self) -> bytes:
        """Serialize a validated manifest deterministically for fingerprinting."""

        validated = self.validated_copy()

        payload = {
            "schema_version": SNAPSHOT_MANIFEST_SCHEMA_VERSION,
            "repository_fingerprint": validated.repository_fingerprint,
            "revision": validated.revision,
            "tree": validated.tree,
            "total_size_bytes": validated.total_size_bytes,
            "files": [
                {
                    "relative_path": item.relative_path,
                    "git_mode": item.git_mode,
                    "git_object_id": item.git_object_id,
                    "size_bytes": item.size_bytes,
                    "content_sha256": item.content_sha256,
                }
                for item in validated.files
            ],
        }

        serialized = json.dumps(
            payload,
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        )

        return serialized.encode("utf-8")

    @property
    def fingerprint(self) -> str:
        """Return the SHA-256 fingerprint of the canonical manifest."""

        return hashlib.sha256(self.to_canonical_bytes()).hexdigest()
