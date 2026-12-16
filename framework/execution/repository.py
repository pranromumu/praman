
"""Trusted Git repository verification for PRAMAN controlled execution.

This module establishes repository identity and verifies execution test paths.
It does not execute tests, approve execution, or provide process isolation.
"""

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import threading
from framework.execution._git import run_git_command


DEFAULT_GIT_TIMEOUT_SECONDS = 10
MAX_GIT_TIMEOUT_SECONDS = 120
MAX_TEST_PATHS = 100
MAX_TEST_FILE_SIZE_BYTES = 2 * 1024 * 1024
MAX_GIT_METADATA_OUTPUT_BYTES = 64 * 1024

_SHA_PATTERN = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
_TREE_PATTERN = _SHA_PATTERN


@dataclass(frozen=True)
class RepositorySnapshot:
    """Identify a verified local Git repository state."""

    repository_root: str
    git_common_directory: str
    revision: str
    tree: str
    fingerprint: str

    def __post_init__(self) -> None:
        for field_name in (
            "repository_root",
            "git_common_directory",
            "revision",
            "tree",
            "fingerprint",
        ):
            if type(getattr(self, field_name)) is not str:
                raise TypeError(f"{field_name} must be a string.")

        if not self.repository_root or not Path(self.repository_root).is_absolute():
            raise ValueError("repository_root must be an absolute path.")

        if (
            not self.git_common_directory
            or not Path(self.git_common_directory).is_absolute()
        ):
            raise ValueError("git_common_directory must be an absolute path.")

        if not _SHA_PATTERN.fullmatch(self.revision):
            raise ValueError("revision must be a full Git commit hash.")

        if not _TREE_PATTERN.fullmatch(self.tree):
            raise ValueError("tree must be a full Git tree hash.")

        if not re.fullmatch(r"[0-9a-f]{64}", self.fingerprint):
            raise ValueError("fingerprint must be a SHA-256 digest.")


class RepositoryVerifier:
    """Verify Git repository identity and approved test-file membership."""

    def __init__(
        self,
        *,
        timeout_seconds: int = DEFAULT_GIT_TIMEOUT_SECONDS,
        max_test_paths: int = MAX_TEST_PATHS,
    ) -> None:
        if (
            type(timeout_seconds) is not int
            or not 1 <= timeout_seconds <= MAX_GIT_TIMEOUT_SECONDS
        ):
            raise ValueError("timeout_seconds is outside the permitted range.")

        if (
            type(max_test_paths) is not int
            or not 1 <= max_test_paths <= MAX_TEST_PATHS
        ):
            raise ValueError("max_test_paths is outside the permitted range.")

        self._timeout_seconds = timeout_seconds
        self._max_test_paths = max_test_paths

    def _run_git(
        self,
        directory: Path,
        arguments: tuple[str, ...],
        *,
        max_output_bytes: int = MAX_GIT_METADATA_OUTPUT_BYTES,
    ) -> bytes:
        """Run Git with bounded output and a controlled environment."""

        if (
            type(max_output_bytes) is not int
            or not 1 <= max_output_bytes <= MAX_TEST_FILE_SIZE_BYTES
        ):
            raise ValueError("Git output limit is outside the permitted range.")

        return run_git_command(
            directory,
            arguments,
            timeout_seconds=self._timeout_seconds,
            max_output_bytes=max_output_bytes,
        )

    @staticmethod
    def _validate_test_paths(
        test_paths: tuple[str, ...],
        maximum: int,
    ) -> tuple[str, ...]:
        if type(test_paths) is not tuple:
            raise TypeError("test_paths must be a tuple.")

        if not test_paths or len(test_paths) > maximum:
            raise ValueError("test_paths count is outside the permitted range.")

        if any(type(path) is not str for path in test_paths):
            raise TypeError("Every test path must be a string.")

        if tuple(sorted(set(test_paths))) != test_paths:
            raise ValueError("Test paths must be sorted and unique.")

        path_pattern = re.compile(
            r"^tests/(?:[A-Za-z0-9_.-]+/)*[A-Za-z0-9_.-]+\.py$"
        )

        for path in test_paths:
            if not path_pattern.fullmatch(path):
                raise ValueError("A test path is invalid.")

            if any(part in {".", ".."} for part in path.split("/")):
                raise ValueError("A test path contains traversal.")

        return test_paths

    def _validate_test_file_index_entry(
        self,
        repository_root: Path,
        test_path: str,
    ) -> None:
        """Reject selected files with nonstandard Git index flags."""

        output = self._run_git(
            repository_root,
            (
                "ls-files",
                "-v",
                "-z",
                "--",
                f":(literal){test_path}",
            ),
        )

        entries = output.split(b"\x00")

        if len(entries) != 2 or not entries[1] == b"":
            raise PermissionError(
                "A selected test file has an invalid Git index entry."
            )

        entry = entries[0]

        if len(entry) < 3 or entry[1:2] != b" ":
            raise PermissionError(
                "A selected test file has an invalid Git index entry."
            )

        tag = entry[:1]
        returned_path = entry[2:]
        if (
            tag != b"H"
            or returned_path != test_path.encode("utf-8")
        ):
            raise PermissionError(
                "A selected test file has unsupported Git index flags."
            )

    def _validate_test_file_tree_entry(
        self,
        repository_root: Path,
        revision: str,
        test_path: str,
    ) -> None:
        """Require the approved Git tree to contain a regular file."""

        output = self._run_git(
            repository_root,
            (
                "ls-tree",
                "-z",
                revision,
                "--",
                f":(literal){test_path}",
            ),
        )

        entries = output.split(b"\x00")

        if len(entries) != 2 or entries[1] != b"":
            raise PermissionError(
                "A test path is not an exact tracked Git entry."
            )

        try:
            metadata, returned_path = entries[0].split(b"\t", 1)
            mode, object_type, object_hash = metadata.decode(
                "ascii",
                errors="strict",
            ).split(" ")
            returned_path_text = returned_path.decode(
                "utf-8",
                errors="strict",
            )
        except (ValueError, UnicodeDecodeError) as exc:
            raise ValueError(
                "Git returned an invalid test entry."
            ) from exc

        if (
            returned_path_text != test_path
            or mode not in {"100644", "100755"}
            or object_type != "blob"
            or not _SHA_PATTERN.fullmatch(object_hash)
        ):
            raise PermissionError(
                "A test path is not a regular tracked Git file."
            )

    def _validate_working_tree_content(
        self,
        repository_root: Path,
        test_path: str,
        object_hash: str,
    ) -> None:
        """Require selected test contents to match the approved Git blob."""

        attributes_output = self._run_git(
            repository_root,
            (
                "check-attr",
                "-z",
                "--all",
                "--",
                test_path,
            ),
        )

        attribute_fields = attributes_output.split(b"\x00")

        if attribute_fields[-1] != b"":
            raise ValueError("Git returned invalid attribute data.")

        attribute_fields = attribute_fields[:-1]

        if len(attribute_fields) % 3 != 0:
            raise ValueError("Git returned incomplete attribute data.")

        unsupported_attributes = {
            b"filter",
            b"working-tree-encoding",
            b"ident",
        }

        for index in range(0, len(attribute_fields), 3):
            returned_path, attribute, value = attribute_fields[
                index:index + 3
            ]

            if returned_path != test_path.encode("utf-8"):
                raise ValueError("Git returned an unexpected attribute path.")

            if attribute in unsupported_attributes and value != b"unspecified":
                raise PermissionError(
                    "A selected test file uses unsupported Git content attributes."
                )

        size_output = self._run_git(
            repository_root,
            ("cat-file", "-s", object_hash),
        )

        size_text = self._decode_single_line(
            size_output,
            "Git blob size",
        )

        if not size_text.isascii() or not size_text.isdecimal():
            raise ValueError("Git returned an invalid blob size.")

        expected_size = int(size_text)

        if expected_size > MAX_TEST_FILE_SIZE_BYTES:
            raise PermissionError("A selected test file exceeds the size limit.")

        expected_content = self._run_git(
            repository_root,
            ("cat-file", "blob", object_hash),
            max_output_bytes=MAX_TEST_FILE_SIZE_BYTES,
        )

        if len(expected_content) != expected_size:
            raise ValueError("Git returned an incomplete blob.")

        test_file = repository_root.joinpath(*test_path.split("/"))

        descriptor = None

        try:
            # Refuse a final-component symlink where the OS supports it.
            flags = (
                os.O_RDONLY
                | getattr(os, "O_BINARY", 0)
                | getattr(os, "O_NOFOLLOW", 0)
            )

            before_open = test_file.lstat()

            if not stat.S_ISREG(before_open.st_mode):
                raise PermissionError(
                    "A selected test path is not a regular file."
                )

            attributes = getattr(before_open, "st_file_attributes", 0)
            reparse_point = getattr(
                stat,
                "FILE_ATTRIBUTE_REPARSE_POINT",
                0x400,
            )

            if attributes & reparse_point:
                raise PermissionError(
                    "A selected test path contains a reparse point."
                )

            descriptor = os.open(test_file, flags)
            opened_metadata = os.fstat(descriptor)

            if (
                not stat.S_ISREG(opened_metadata.st_mode)
                or opened_metadata.st_dev != before_open.st_dev
                or opened_metadata.st_ino != before_open.st_ino
            ):
                raise PermissionError(
                    "A selected test file changed during opening."
                )

            with os.fdopen(descriptor, "rb") as source:
                descriptor = None
                actual_content = source.read(
                    MAX_TEST_FILE_SIZE_BYTES + 1
                )

                after_read = os.fstat(source.fileno())
                after_open = test_file.lstat()

                if (
                    after_read.st_dev != opened_metadata.st_dev
                    or after_read.st_ino != opened_metadata.st_ino
                    or after_read.st_size != opened_metadata.st_size
                    or after_read.st_mtime_ns != opened_metadata.st_mtime_ns
                    or after_open.st_dev != opened_metadata.st_dev
                    or after_open.st_ino != opened_metadata.st_ino
                    or not stat.S_ISREG(after_open.st_mode)
                ):
                    raise PermissionError(
                        "A selected test file changed during reading."
                    )

        except OSError as exc:
            raise PermissionError(
                "A selected test file could not be read safely."
            ) from exc
        finally:
            if descriptor is not None:
                os.close(descriptor)

        if len(actual_content) > MAX_TEST_FILE_SIZE_BYTES:
            raise PermissionError("A selected test file exceeds the size limit.")

        expected_normalized = expected_content.replace(b"\r\n", b"\n")
        actual_normalized = actual_content.replace(b"\r\n", b"\n")

        expected_digest = hashlib.sha256(expected_normalized).digest()
        actual_digest = hashlib.sha256(actual_normalized).digest()

        if expected_digest != actual_digest:
            raise PermissionError(
                "A selected test file differs from its approved Git blob."
            )

    @staticmethod
    def _validate_directory_ancestry(directory: Path) -> None:
        """Reject symbolic links and reparse points in directory ancestry."""

        absolute_directory = Path(os.path.abspath(directory))
        current = Path(absolute_directory.anchor)

        for part in absolute_directory.parts[1:]:
            current = current / part

            try:
                metadata = current.lstat()
            except OSError as exc:
                raise PermissionError(
                    "Repository directory ancestry is unavailable."
                ) from exc

            attributes = getattr(metadata, "st_file_attributes", 0)
            reparse_point = getattr(
                stat,
                "FILE_ATTRIBUTE_REPARSE_POINT",
                0x400,
            )

            if stat.S_ISLNK(metadata.st_mode) or attributes & reparse_point:
                raise PermissionError(
                    "Repository directory ancestry contains a link or reparse point."
                )

            if not stat.S_ISDIR(metadata.st_mode):
                raise ValueError(
                    "Repository directory ancestry contains a non-directory."
                )

    @staticmethod
    def _validate_working_tree_test_file(
        repository_root: Path,
        test_path: str,
    ) -> None:
        """Require every selected path component to be a real filesystem entry."""

        current = repository_root
        parts = test_path.split("/")

        for index, part in enumerate(parts):
            current = current / part

            try:
                metadata = current.lstat()
            except OSError as exc:
                raise PermissionError(
                    "A selected test path is unavailable."
                ) from exc

            attributes = getattr(metadata, "st_file_attributes", 0)
            reparse_point = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)

            if attributes & reparse_point:
                raise PermissionError(
                    "A selected test path contains a reparse point."
                )

            if index < len(parts) - 1:
                if not stat.S_ISDIR(metadata.st_mode):
                    raise PermissionError(
                        "A selected test path contains an invalid directory."
                    )
            elif not stat.S_ISREG(metadata.st_mode):
                raise PermissionError(
                    "A selected test path is not a regular file."
                )

    @staticmethod
    def _decode_single_line(output: bytes, field_name: str) -> str:
        if type(output) is not bytes:
            raise TypeError("Git output must be bytes.")

        try:
            value = output.decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            raise ValueError(
                f"Git returned invalid UTF-8 for {field_name}."
            ) from exc

        if value.endswith("\n"):
            value = value[:-1]

        if value.endswith("\r"):
            value = value[:-1]

        if not value or "\n" in value or "\r" in value or "\x00" in value:
            raise ValueError(f"Git returned invalid {field_name}.")

        return value

    @staticmethod
    def _calculate_fingerprint(
        git_common_directory: str,
        revision: str,
        tree: str,
    ) -> str:
        payload = {
            "git_common_directory": git_common_directory,
            "revision": revision,
            "tree": tree,
            "schema_version": "1.0",
        }

        canonical = json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")

        return hashlib.sha256(canonical).hexdigest()

    def verify(
        self,
        directory: str | Path,
        *,
        test_paths: tuple[str, ...],
    ) -> RepositorySnapshot:
        """Verify a clean repository and its tracked test paths."""

        if not isinstance(directory, (str, Path)):
            raise TypeError("directory must be a string or Path.")

        directory_text = str(directory)

        if not directory_text.strip() or "\x00" in directory_text:
            raise ValueError("directory is invalid.")

        requested_directory = Path(directory_text)

        self._validate_directory_ancestry(requested_directory)

        resolved_directory = requested_directory.resolve(strict=True)

        if not resolved_directory.is_dir():
            raise ValueError("Repository directory must be a directory.")

        validated_paths = self._validate_test_paths(
            test_paths,
            self._max_test_paths,
        )

        root_output = self._run_git(
            resolved_directory,
            ("rev-parse", "--show-toplevel"),
        )
        root_text = self._decode_single_line(root_output, "repository root")
        repository_root = Path(root_text).resolve(strict=True)

        if not repository_root.is_dir():
            raise ValueError("Git repository root is not a directory.")

        common_output = self._run_git(
            repository_root,
            ("rev-parse", "--git-common-dir"),
        )
        common_text = self._decode_single_line(
            common_output,
            "Git common directory",
        )
        common_path = Path(common_text)

        if not common_path.is_absolute():
            common_path = repository_root / common_path

        git_common_directory = str(common_path.resolve(strict=True))

        if not Path(git_common_directory).is_dir():
            raise ValueError("Git common directory is invalid.")

        revision = self._decode_single_line(
            self._run_git(
                repository_root,
                ("rev-parse", "--verify", "HEAD^{commit}"),
            ),
            "commit revision",
        )

        tree = self._decode_single_line(
            self._run_git(
                repository_root,
                ("rev-parse", "--verify", "HEAD^{tree}"),
            ),
            "Git tree",
        )

        if not _SHA_PATTERN.fullmatch(revision):
            raise ValueError("Git returned an invalid commit revision.")

        if not _TREE_PATTERN.fullmatch(tree):
            raise ValueError("Git returned an invalid tree hash.")

        status = self._run_git(
            repository_root,
            (
                "status",
                "--porcelain=v1",
                "--untracked-files=all",
                "--ignore-submodules=none",
            ),
        )

        if status:
            raise PermissionError("Git working tree is not clean.")

        for test_path in validated_paths:
            self._validate_test_file_tree_entry(
                repository_root,
                revision,
                test_path,
            )

            self._validate_working_tree_test_file(
                repository_root,
                test_path,
            )

            self._validate_test_file_index_entry(
                repository_root,
                test_path,
            )

        status = self._run_git(
            repository_root,
            (
                "status",
                "--porcelain=v1",
                "--untracked-files=all",
                "--ignore-submodules=none",
            ),
        )

        if status:
            raise PermissionError("Git working tree is not clean.")

        for test_path in validated_paths:
            output = self._run_git(
                repository_root,
                (
                    "ls-tree",
                    "-z",
                    revision,
                    "--",
                    f":(literal){test_path}",
                ),
            )

            entries = output.split(b"\x00")

            if len(entries) != 2 or entries[1] != b"":
                raise PermissionError(
                    "A test path is not an exact tracked Git entry."
                )
            try:
                metadata, returned_path = entries[0].split(b"\t", 1)
                mode, object_type, object_hash = metadata.decode(
                    "ascii",
                    errors="strict",
                ).split(" ")
                returned_path_text = returned_path.decode(
                    "utf-8",
                    errors="strict",
                )
            except (ValueError, UnicodeDecodeError) as exc:
                raise ValueError("Git returned an invalid test entry.") from exc

            if (
                returned_path_text != test_path
                or mode not in {"100644", "100755"}
                or object_type != "blob"
                or not _SHA_PATTERN.fullmatch(object_hash)
            ):
                raise PermissionError(
                    "A test path is not a regular tracked Git file."
                )

            self._validate_working_tree_content(
                repository_root,
                test_path,
                object_hash,
            )

        # Confirm the repository remains clean after content verification.
        status = self._run_git(
            repository_root,
            (
                "status",
                "--porcelain=v1",
                "--untracked-files=all",
                "--ignore-submodules=none",
            ),
        )

        if status:
            raise PermissionError("Git working tree is not clean.")

        fingerprint = self._calculate_fingerprint(
            git_common_directory,
            revision,
            tree,
        )

        return RepositorySnapshot(
            repository_root=str(repository_root),
            git_common_directory=git_common_directory,
            revision=revision,
            tree=tree,
            fingerprint=fingerprint,
        )

    def reverify(
        self,
        snapshot: RepositorySnapshot,
        *,
        test_paths: tuple[str, ...],
    ) -> RepositorySnapshot:
        """Repeat verification and reject any changed repository identity."""

        if type(snapshot) is not RepositorySnapshot:
            raise TypeError("snapshot must be an exact RepositorySnapshot.")

        current = self.verify(
            snapshot.repository_root,
            test_paths=test_paths,
        )

        if current != snapshot:
            raise PermissionError(
                "Repository identity changed after approval."
            )

        return current
