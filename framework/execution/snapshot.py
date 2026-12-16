"""Verified materialization of an approved Git repository revision.

This module reads tracked Git blobs without checking out the repository,
running hooks, applying filters, or executing project code.

The resulting directory is a prepared source snapshot, not a security
sandbox. Filesystem isolation and enforcement belong to the execution worker.
"""

from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
import unicodedata

from framework.execution._git import run_git_command
from framework.execution.repository import RepositorySnapshot, RepositoryVerifier
from framework.execution.snapshot_manifest import (
    MAX_SNAPSHOT_FILE_SIZE_BYTES as MANIFEST_MAX_FILE_SIZE_BYTES,
    MAX_SNAPSHOT_FILES as MANIFEST_MAX_FILES,
    MAX_SNAPSHOT_TOTAL_SIZE_BYTES as MANIFEST_MAX_TOTAL_SIZE_BYTES,
    ExecutionSnapshotFile,
    ExecutionSnapshotManifest,
)


DEFAULT_SNAPSHOT_TIMEOUT_SECONDS = 10
MAX_SNAPSHOT_TIMEOUT_SECONDS = 120
MAX_SNAPSHOT_FILES = 500
MAX_SNAPSHOT_FILE_SIZE_BYTES = 2_097_152
MAX_SNAPSHOT_TOTAL_SIZE_BYTES = 20_971_520
MAX_SNAPSHOT_PATH_LENGTH = 512
MAX_SNAPSHOT_DIRECTORY_DEPTH = 20
MAX_SNAPSHOT_METADATA_BYTES = 2_097_152

_SHA1_PATTERN = re.compile(r"^[0-9a-f]{40}$")
_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")

_WINDOWS_RESERVED_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{number}" for number in range(1, 10)),
    *(f"LPT{number}" for number in range(1, 10)),
}


@dataclass(frozen=True)
class ExecutionSourceSnapshot:
    """Describe a materialized source tree for a verified Git revision."""

    snapshot_directory: str
    repository_fingerprint: str
    revision: str
    tree: str
    fingerprint: str
    file_count: int
    total_size_bytes: int
    manifest: ExecutionSnapshotManifest

    def __post_init__(self) -> None:
        for field_name in (
            "snapshot_directory",
            "repository_fingerprint",
            "revision",
            "tree",
            "fingerprint",
        ):
            if type(getattr(self, field_name)) is not str:
                raise TypeError(f"{field_name} must be a string.")

        if type(self.manifest) is not ExecutionSnapshotManifest:
            raise TypeError("manifest must be an exact ExecutionSnapshotManifest.")

        directory = Path(self.snapshot_directory)
        if not self.snapshot_directory or not directory.is_absolute():
            raise ValueError("snapshot_directory must be an absolute path.")
        if ".." in directory.parts:
            raise ValueError(
                "snapshot_directory must not contain parent-directory components."
            )

        if not _SHA256_PATTERN.fullmatch(self.repository_fingerprint):
            raise ValueError("repository_fingerprint must be a SHA-256 digest.")
        if not (
            _SHA1_PATTERN.fullmatch(self.revision)
            or _SHA256_PATTERN.fullmatch(self.revision)
        ):
            raise ValueError("revision must be a full Git commit hash.")
        if not (
            _SHA1_PATTERN.fullmatch(self.tree)
            or _SHA256_PATTERN.fullmatch(self.tree)
        ):
            raise ValueError("tree must be a full Git tree hash.")
        if len(self.revision) != len(self.tree):
            raise ValueError(
                "revision and tree must use the same Git object format."
            )
        if not _SHA256_PATTERN.fullmatch(self.fingerprint):
            raise ValueError("fingerprint must be a SHA-256 digest.")

        if (
            type(self.file_count) is not int
            or not 1 <= self.file_count <= MAX_SNAPSHOT_FILES
        ):
            raise ValueError("file_count is outside the permitted range.")
        if (
            type(self.total_size_bytes) is not int
            or not 0 <= self.total_size_bytes <= MAX_SNAPSHOT_TOTAL_SIZE_BYTES
        ):
            raise ValueError("total_size_bytes is outside the permitted range.")

        if self.repository_fingerprint != self.manifest.repository_fingerprint:
            raise ValueError(
                "Snapshot repository fingerprint does not match its manifest."
            )
        if self.revision != self.manifest.revision:
            raise ValueError("Snapshot revision does not match its manifest.")
        if self.tree != self.manifest.tree:
            raise ValueError("Snapshot tree does not match its manifest.")
        if self.file_count != len(self.manifest.files):
            raise ValueError("Snapshot file count does not match its manifest.")
        if self.total_size_bytes != self.manifest.total_size_bytes:
            raise ValueError("Snapshot total size does not match its manifest.")
        if self.fingerprint != self.manifest.fingerprint:
            raise ValueError("Snapshot fingerprint does not match its manifest.")


class ExecutionSourceSnapshotBuilder:
    """Build a bounded source directory from an exact approved Git revision."""

    def __init__(
        self,
        *,
        destination_parent: Path,
        timeout_seconds: int = DEFAULT_SNAPSHOT_TIMEOUT_SECONDS,
        max_files: int = MAX_SNAPSHOT_FILES,
        max_file_size_bytes: int = MAX_SNAPSHOT_FILE_SIZE_BYTES,
        max_total_size_bytes: int = MAX_SNAPSHOT_TOTAL_SIZE_BYTES,
        max_path_length: int = MAX_SNAPSHOT_PATH_LENGTH,
        max_directory_depth: int = MAX_SNAPSHOT_DIRECTORY_DEPTH,
    ) -> None:
        if not isinstance(destination_parent, Path):
            raise TypeError("destination_parent must be a Path.")

        if (
            type(timeout_seconds) is not int
            or not 1 <= timeout_seconds <= MAX_SNAPSHOT_TIMEOUT_SECONDS
        ):
            raise ValueError("Snapshot timeout is outside the permitted range.")

        limits = (
            ("max_files", max_files, MAX_SNAPSHOT_FILES),
            (
                "max_file_size_bytes",
                max_file_size_bytes,
                MAX_SNAPSHOT_FILE_SIZE_BYTES,
            ),
            (
                "max_total_size_bytes",
                max_total_size_bytes,
                MAX_SNAPSHOT_TOTAL_SIZE_BYTES,
            ),
            ("max_path_length", max_path_length, MAX_SNAPSHOT_PATH_LENGTH),
            (
                "max_directory_depth",
                max_directory_depth,
                MAX_SNAPSHOT_DIRECTORY_DEPTH,
            ),
        )
        for name, value, maximum in limits:
            if type(value) is not int or not 1 <= value <= maximum:
                raise ValueError(f"{name} is outside the permitted range.")

        if (
            MAX_SNAPSHOT_FILES != MANIFEST_MAX_FILES
            or MAX_SNAPSHOT_FILE_SIZE_BYTES != MANIFEST_MAX_FILE_SIZE_BYTES
            or MAX_SNAPSHOT_TOTAL_SIZE_BYTES != MANIFEST_MAX_TOTAL_SIZE_BYTES
        ):
            raise RuntimeError(
                "Snapshot builder limits do not match manifest limits."
            )

        self._destination_parent = destination_parent
        self._timeout_seconds = timeout_seconds
        self._max_files = max_files
        self._max_file_size_bytes = max_file_size_bytes
        self._max_total_size_bytes = max_total_size_bytes
        self._max_path_length = max_path_length
        self._max_directory_depth = max_directory_depth

    def _run_git(
        self,
        repository_root: Path,
        arguments: tuple[str, ...],
        *,
        max_output_bytes: int,
    ) -> bytes:
        return run_git_command(
            repository_root,
            arguments,
            timeout_seconds=self._timeout_seconds,
            max_output_bytes=max_output_bytes,
        )

    @staticmethod
    def _require_real_directory(path: Path, name: str) -> Path:
        """Resolve a real directory and reject links and reparse points."""

        absolute = Path(os.path.abspath(path))
        current = Path(absolute.anchor)
        for component in absolute.parts[1:]:
            current = current / component
            try:
                metadata = current.lstat()
            except OSError as exc:
                raise ValueError(f"{name} is unavailable.") from exc

            attributes = getattr(metadata, "st_file_attributes", 0)
            reparse_point = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024)
            if stat.S_ISLNK(metadata.st_mode) or attributes & reparse_point:
                raise ValueError(
                    f"{name} must not contain links or reparse points."
                )
            if not stat.S_ISDIR(metadata.st_mode):
                raise ValueError(f"{name} must be a directory.")

        try:
            resolved = absolute.resolve(strict=True)
        except OSError as exc:
            raise ValueError(f"{name} could not be resolved.") from exc

        if resolved != absolute:
            raise ValueError(f"{name} must use its canonical path.")
        return resolved

    def _decode_git_path(self, raw_path: bytes) -> str:
        try:
            path = raw_path.decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            raise ValueError("Git tree contains a non-UTF-8 path.") from exc

        if (
            not path
            or path.startswith("/")
            or "\\" in path
            or "\x00" in path
            or ":" in path
        ):
            raise ValueError("Git tree contains an unsafe path.")

        if unicodedata.normalize("NFC", path) != path:
            raise ValueError("Git tree contains a non-canonical Unicode path.")

        if len(raw_path) > self._max_path_length:
            raise ValueError("Git tree path exceeds the permitted length.")

        parts = path.split("/")
        if len(parts) > self._max_directory_depth + 1:
            raise ValueError("Git tree path exceeds the permitted depth.")

        for part in parts:
            if part in ("", ".", ".."):
                raise ValueError("Git tree contains an unsafe path component.")
            if any(
                ord(character) < 32
                or ord(character) == 127
                or character in '<>"|?*'
                for character in part
            ):
                raise ValueError(
                    "Git tree contains a Windows-invalid path character."
                )
            if part.endswith((" ", ".")):
                raise ValueError("Git tree contains a Windows-unsafe path.")
            if part.casefold() == ".git":
                raise ValueError("Git metadata paths are not permitted.")
            reserved_stem = part.split(".", 1)[0].upper()
            if reserved_stem in _WINDOWS_RESERVED_NAMES:
                raise ValueError("Git tree contains a reserved Windows name.")

        return path

    def _validate_tree_paths(self, entries: list[tuple[str, ...]]) -> None:
        """Reject case collisions and file/directory path conflicts."""

        known_paths = {}
        for entry in entries:
            relative_path = entry[0]
            parts = relative_path.split("/")
            for index in range(1, len(parts) + 1):
                current_path = "/".join(parts[:index])
                kind = "file" if index == len(parts) else "directory"
                key = current_path.casefold()
                previous = known_paths.get(key)
                if previous is not None:
                    previous_path, previous_kind = previous
                    if previous_path != current_path or previous_kind != kind:
                        raise ValueError(
                            "Git tree contains conflicting or case-colliding paths."
                        )
                known_paths[key] = (current_path, kind)

    @staticmethod
    def _git_object_digest(data: bytes, object_id: str) -> str:
        header = b"blob " + str(len(data)).encode("ascii") + b"\x00"
        if _SHA1_PATTERN.fullmatch(object_id):
            digest = hashlib.sha1()
        elif _SHA256_PATTERN.fullmatch(object_id):
            digest = hashlib.sha256()
        else:
            raise ValueError("Git tree contains an invalid object identifier.")
        digest.update(header)
        digest.update(data)
        return digest.hexdigest()

    def _verify_repository_identity(
        self,
        repository_snapshot: RepositorySnapshot,
    ) -> tuple[Path, RepositorySnapshot]:
        if type(repository_snapshot) is not RepositorySnapshot:
            raise TypeError(
                "repository_snapshot must be an exact RepositorySnapshot."
            )

        validated_snapshot = RepositorySnapshot(
            repository_root=repository_snapshot.repository_root,
            git_common_directory=repository_snapshot.git_common_directory,
            revision=repository_snapshot.revision,
            tree=repository_snapshot.tree,
            fingerprint=repository_snapshot.fingerprint,
        )

        repository_root = self._require_real_directory(
            Path(validated_snapshot.repository_root),
            "Repository root",
        )
        common_directory = self._require_real_directory(
            Path(validated_snapshot.git_common_directory),
            "Git common directory",
        )

        actual_root = self._run_git(
            repository_root,
            ("rev-parse", "--show-toplevel"),
            max_output_bytes=MAX_SNAPSHOT_METADATA_BYTES,
        ).decode("utf-8", errors="strict").strip()

        if Path(actual_root).resolve(strict=True) != repository_root:
            raise ValueError(
                "Repository root does not match the verified snapshot."
            )

        actual_common = self._run_git(
            repository_root,
            ("rev-parse", "--git-common-dir"),
            max_output_bytes=MAX_SNAPSHOT_METADATA_BYTES,
        ).decode("utf-8", errors="strict").strip()

        actual_common_path = Path(actual_common)
        if not actual_common_path.is_absolute():
            actual_common_path = repository_root / actual_common_path
        actual_common_path = actual_common_path.resolve(strict=True)

        if actual_common_path != common_directory:
            raise ValueError(
                "Git common directory does not match the verified snapshot."
            )

        actual_revision = self._run_git(
            repository_root,
            (
                "rev-parse",
                "--verify",
                f"{validated_snapshot.revision}^{{commit}}",
            ),
            max_output_bytes=MAX_SNAPSHOT_METADATA_BYTES,
        ).decode("ascii", errors="strict").strip()

        if actual_revision != validated_snapshot.revision:
            raise ValueError("Approved Git revision could not be verified.")

        actual_tree = self._run_git(
            repository_root,
            ("rev-parse", f"{validated_snapshot.revision}^{{tree}}"),
            max_output_bytes=MAX_SNAPSHOT_METADATA_BYTES,
        ).decode("ascii", errors="strict").strip()

        if actual_tree != validated_snapshot.tree:
            raise ValueError(
                "Approved Git tree does not match the repository snapshot."
            )

        expected_fingerprint = RepositoryVerifier._calculate_fingerprint(
            str(common_directory),
            validated_snapshot.revision,
            validated_snapshot.tree,
        )
        if expected_fingerprint != validated_snapshot.fingerprint:
            raise ValueError("Repository snapshot fingerprint is invalid.")

        return repository_root, validated_snapshot

    def _list_tree(
        self,
        repository_root: Path,
        revision: str,
    ) -> list[tuple[str, str, str]]:
        output = self._run_git(
            repository_root,
            ("ls-tree", "-r", "-z", "--full-tree", revision),
            max_output_bytes=MAX_SNAPSHOT_METADATA_BYTES,
        )
        entries = []
        for record in output.split(b"\x00"):
            if not record:
                continue

            try:
                metadata, raw_path = record.split(b"\t", 1)
                mode, object_type, object_id = metadata.decode("ascii").split(" ")
            except (ValueError, UnicodeDecodeError) as exc:
                raise ValueError("Git tree contains malformed metadata.") from exc

            if mode not in ("100644", "100755") or object_type != "blob":
                raise ValueError(
                    "Git tree contains a symlink, submodule, or unsupported entry."
                )

            if not (
                _SHA1_PATTERN.fullmatch(object_id)
                or _SHA256_PATTERN.fullmatch(object_id)
            ):
                raise ValueError("Git tree contains an invalid blob identifier.")

            if len(object_id) != len(revision):
                raise ValueError(
                    "Git blob object format does not match the repository."
                )

            relative_path = self._decode_git_path(raw_path)
            entries.append((relative_path, mode, object_id))

            if len(entries) > self._max_files:
                raise ValueError("Git tree exceeds the permitted file count.")
        if not entries:
            raise ValueError("Git tree contains no tracked files.")

        self._validate_tree_paths(entries)
        entries.sort(key=lambda entry: entry[0].encode("utf-8"))
        return entries

    def build(
        self,
        repository_snapshot: RepositorySnapshot,
    ) -> ExecutionSourceSnapshot:
        """Materialize and verify all tracked files at the approved revision."""

        repository_root, validated_snapshot = self._verify_repository_identity(
            repository_snapshot
        )
        entries = self._list_tree(repository_root, validated_snapshot.revision)

        destination_parent = self._require_real_directory(
            self._destination_parent,
            "Snapshot destination parent",
        )
        snapshot_directory = Path(
            tempfile.mkdtemp(
                prefix="praman-source-",
                dir=str(destination_parent),
            )
        )

        total_size = 0
        manifest_files = []
        try:
            for relative_path, git_mode, object_id in entries:
                blob = self._run_git(
                    repository_root,
                    ("cat-file", "blob", object_id),
                    max_output_bytes=self._max_file_size_bytes,
                )
                if len(blob) > self._max_file_size_bytes:
                    raise ValueError("Git blob exceeds the permitted file size.")

                if self._git_object_digest(blob, object_id) != object_id:
                    raise ValueError("Git blob failed its object-integrity check.")

                total_size += len(blob)
                if total_size > self._max_total_size_bytes:
                    raise ValueError("Git tree exceeds the permitted total size.")

                manifest_files.append(
                    ExecutionSnapshotFile(
                        relative_path=relative_path,
                        git_mode=git_mode,
                        git_object_id=object_id,
                        size_bytes=len(blob),
                        content_sha256=hashlib.sha256(blob).hexdigest(),
                    )
                )

                destination = snapshot_directory.joinpath(
                    *relative_path.split("/")
                )
                destination.parent.mkdir(parents=True, exist_ok=True)
                with destination.open("xb") as output_file:
                    output_file.write(blob)

                if os.name == "posix":
                    file_mode = 0o755 if git_mode == "100755" else 0o644
                    os.chmod(destination, file_mode)

            manifest = ExecutionSnapshotManifest(
                repository_fingerprint=validated_snapshot.fingerprint,
                revision=validated_snapshot.revision,
                tree=validated_snapshot.tree,
                files=tuple(manifest_files),
                total_size_bytes=total_size,
            )

            return ExecutionSourceSnapshot(
                snapshot_directory=str(snapshot_directory.resolve(strict=True)),
                repository_fingerprint=validated_snapshot.fingerprint,
                revision=validated_snapshot.revision,
                tree=validated_snapshot.tree,
                fingerprint=manifest.fingerprint,
                file_count=len(manifest.files),
                total_size_bytes=manifest.total_size_bytes,
                manifest=manifest,
            )
        except Exception:
            shutil.rmtree(snapshot_directory, ignore_errors=True)
            raise
