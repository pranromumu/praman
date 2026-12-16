
"""Shared filesystem safety checks for PRAMAN repository operations."""

import stat
from pathlib import Path


def is_filesystem_link(path: Path) -> bool:
    """Return whether a filesystem entry is a symlink or reparse point."""

    file_stat = path.lstat()

    if stat.S_ISLNK(file_stat.st_mode):
        return True

    reparse_attribute = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)

    return bool(
        getattr(file_stat, "st_file_attributes", 0) & reparse_attribute
    )


def validate_directory_ancestry(directory: Path) -> Path:
    """Resolve a directory and reject links in its existing ancestry."""

    requested = Path(directory).absolute()
    current = Path(requested.anchor)

    for component in requested.parts[1:]:
        current = current / component

        if is_filesystem_link(current):
            raise ValueError(
                "Repository root cannot contain symbolic links "
                "or filesystem reparse points."
            )

    resolved = requested.resolve(strict=True)

    if not resolved.is_dir():
        raise ValueError("Repository root must be a directory.")

    return resolved


def validate_regular_file_path(
    root: Path,
    relative_path: Path,
) -> Path:
    """Validate path components and return a contained regular file."""

    if not isinstance(root, Path):
        raise TypeError("root must be a Path.")

    if not isinstance(relative_path, Path):
        raise TypeError("relative_path must be a Path.")

    if relative_path.is_absolute() or relative_path.drive:
        raise ValueError("Repository file path must be relative.")

    if "\x00" in str(relative_path):
        raise ValueError("Repository file path cannot contain a null byte.")

    if ":" in str(relative_path):
        raise ValueError("Repository file path cannot contain a drive or colon.")

    if ".." in relative_path.parts:
        raise ValueError("Repository file path cannot contain traversal.")

    validated_root = validate_directory_ancestry(root)
    current = validated_root

    for component in relative_path.parts:
        current = current / component

        if is_filesystem_link(current):
            raise ValueError(
                "Symbolic links and filesystem reparse points "
                "cannot be inspected."
            )

    resolved = current.resolve(strict=True)

    if not resolved.is_relative_to(validated_root):
        raise ValueError("Repository file is outside the repository root.")

    file_stat = resolved.stat()

    if not stat.S_ISREG(file_stat.st_mode):
        raise ValueError("Repository path must identify a regular file.")

    return resolved
