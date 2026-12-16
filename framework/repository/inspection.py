
"""Bounded, read-only repository file inspection for PRAMAN."""

import os
import stat
from pathlib import Path

from framework.repository.filesystem import validate_regular_file_path
from framework.repository.models import RepositoryInspection
from framework.repository.policies import (
    MAX_FILE_SIZE_BYTES,
    is_protected_directory,
    is_protected_file,
    is_supported_file,
)


def inspect_repository_file(
    root_directory: str | Path,
    relative_path: str | Path,
) -> RepositoryInspection:
    """Safely read one eligible repository file.

    The requested path must be relative to the repository root.

    Raises:
        ValueError: If the path is invalid, protected, unsupported,
            outside the repository, or exceeds the file-size limit.
        OSError: If the file cannot be accessed or changes during reading.
        UnicodeDecodeError: If the file is not valid UTF-8.
    """

    if not isinstance(root_directory, (str, Path)):
        raise ValueError("Repository root must be a string or Path.")

    if isinstance(root_directory, str) and not root_directory.strip():
        raise ValueError("Repository root cannot be empty.")

    if "\x00" in str(root_directory):
        raise ValueError("Repository root contains a null byte.")

    if not isinstance(relative_path, (str, Path)):
        raise ValueError("Repository file path must be a string or Path.")

    relative_path_text = str(relative_path)

    if not relative_path_text.strip():
        raise ValueError("Repository file path cannot be empty.")

    if "\x00" in relative_path_text:
        raise ValueError("Repository file path contains a null byte.")

    requested_relative_path = Path(relative_path_text)

    if requested_relative_path.is_absolute():
        raise ValueError("Repository file path must be relative.")

    if requested_relative_path.drive or ":" in relative_path_text:
        raise ValueError("Repository file path cannot contain a drive.")

    if ".." in requested_relative_path.parts:
        raise ValueError("Repository file path cannot contain traversal.")

    if any(
        is_protected_directory(part)
        for part in requested_relative_path.parts[:-1]
    ):
        raise ValueError("Repository file path contains a protected directory.")

    if not is_supported_file(requested_relative_path.name):
        raise ValueError("Repository file type is not supported.")

    if is_protected_file(requested_relative_path.name):
        raise ValueError("Repository file is protected.")

    resolved_path = validate_regular_file_path(
        Path(root_directory),
        requested_relative_path,
    )

    with resolved_path.open("rb") as stream:
        before_stat = os.fstat(stream.fileno())

        if not stat.S_ISREG(before_stat.st_mode):
            raise ValueError("Repository path must identify a regular file.")

        if before_stat.st_size > MAX_FILE_SIZE_BYTES:
            raise ValueError("Repository file exceeds the maximum file size.")

        content_bytes = stream.read(MAX_FILE_SIZE_BYTES + 1)

        after_stat = os.fstat(stream.fileno())

    if (
        before_stat.st_size != after_stat.st_size
        or before_stat.st_mtime_ns != after_stat.st_mtime_ns
        or before_stat.st_ino != after_stat.st_ino
    ):
        raise OSError("Repository file changed during inspection.")

    if len(content_bytes) > MAX_FILE_SIZE_BYTES:
        raise ValueError("Repository file exceeds the maximum file size.")

    if len(content_bytes) != after_stat.st_size:
        raise OSError("Repository file size changed during inspection.")

    content = content_bytes.decode("utf-8", errors="strict")

    return RepositoryInspection(
        relative_path=requested_relative_path.as_posix(),
        content=content,
        line_count=len(content.splitlines()),
        size_bytes=len(content_bytes),
    )
