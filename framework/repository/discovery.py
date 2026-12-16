
"""Safe, bounded, read-only repository file discovery for PRAMAN."""

import os
from pathlib import Path

from framework.repository.filesystem import (
    is_filesystem_link,
    validate_directory_ancestry,
)
from framework.repository.models import RepositoryFile
from framework.repository.policies import (
    MAX_DIRECTORY_DEPTH,
    MAX_DISCOVERED_DIRECTORIES,
    MAX_DISCOVERED_FILES,
    MAX_FILE_SIZE_BYTES,
    MAX_TOTAL_DISCOVERED_BYTES,
    is_protected_directory,
    is_protected_file,
    is_supported_file,
)


def discover_repository_files(
    root_directory: str | Path,
) -> tuple[RepositoryFile, ...]:
    """Discover eligible repository files without reading their contents.

    Symbolic links and filesystem reparse points are never traversed.

    Directory depth is measured from the repository root:
    the root is depth 0 and its immediate child directories are depth 1.

    Raises:
        ValueError: If the root is invalid or a discovery resource limit
            would be exceeded.
        OSError: If the repository root or a directory cannot be accessed.
    """

    if not isinstance(root_directory, (str, Path)):
        raise ValueError("Repository root must be a string or Path.")

    if isinstance(root_directory, str) and not root_directory.strip():
        raise ValueError("Repository root cannot be empty.")

    if "\x00" in str(root_directory):
        raise ValueError("Repository root contains a null byte.")

    root = validate_directory_ancestry(Path(root_directory))

    discovered: list[RepositoryFile] = []
    total_size = 0

    # The root directory counts as the first discovered directory.
    pending_directories: list[tuple[Path, int]] = [(root, 0)]
    discovered_directory_count = 1

    while pending_directories:
        current_directory, current_depth = pending_directories.pop()

        with os.scandir(current_directory) as entries:
            # The original filename breaks ties between case-folded names.
            sorted_entries = sorted(
                entries,
                key=lambda entry: (entry.name.casefold(), entry.name),
            )

        child_directories: list[tuple[Path, int]] = []

        for entry in sorted_entries:
            entry_path = Path(entry.path)

            # Reject symbolic links, junctions, and other reparse points.
            if is_filesystem_link(entry_path):
                continue

            if entry.is_dir(follow_symlinks=False):
                if is_protected_directory(entry.name):
                    continue

                if current_depth >= MAX_DIRECTORY_DEPTH:
                    continue

                if discovered_directory_count >= MAX_DISCOVERED_DIRECTORIES:
                    raise ValueError(
                        "Repository discovery exceeded the maximum "
                        f"directory count of {MAX_DISCOVERED_DIRECTORIES}."
                    )

                child_directories.append(
                    (entry_path, current_depth + 1)
                )
                discovered_directory_count += 1
                continue

            if not entry.is_file(follow_symlinks=False):
                continue

            if is_protected_file(entry.name):
                continue

            if not is_supported_file(entry.name):
                continue

            file_stat = entry.stat(follow_symlinks=False)
            file_size = file_stat.st_size

            if file_size < 0:
                raise ValueError(
                    f"Invalid file size reported for: {entry.name}"
                )

            # Oversized individual files are excluded, not inspected.
            if file_size > MAX_FILE_SIZE_BYTES:
                continue

            if len(discovered) >= MAX_DISCOVERED_FILES:
                raise ValueError(
                    "Repository discovery exceeded the maximum "
                    f"file count of {MAX_DISCOVERED_FILES}."
                )

            if total_size + file_size > MAX_TOTAL_DISCOVERED_BYTES:
                raise ValueError(
                    "Repository discovery exceeded the maximum "
                    f"total size of {MAX_TOTAL_DISCOVERED_BYTES} bytes."
                )

            relative_path = entry_path.relative_to(root).as_posix()
            extension = entry_path.suffix.casefold()

            discovered.append(
                RepositoryFile(
                    relative_path=relative_path,
                    extension=extension,
                    size_bytes=file_size,
                )
            )

            total_size += file_size

        # Reverse insertion preserves ascending order with a LIFO stack.
        pending_directories.extend(reversed(child_directories))

    return tuple(discovered)
