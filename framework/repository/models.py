
"""Immutable, validated data models for PRAMAN Repo Guardian."""

from dataclasses import dataclass
from pathlib import PurePosixPath


def _validate_relative_path(value: str, field_name: str) -> None:
    """Validate a normalized, repository-relative POSIX path."""

    if type(value) is not str:
        raise TypeError(f"{field_name} must be a string.")

    if not value or not value.strip():
        raise ValueError(f"{field_name} cannot be empty.")

    if "\x00" in value:
        raise ValueError(f"{field_name} cannot contain a null byte.")

    if "\\" in value:
        raise ValueError(f"{field_name} must use POSIX path separators.")

    if ":" in value:
        raise ValueError(f"{field_name} cannot contain a drive or colon.")

    path = PurePosixPath(value)

    if path.is_absolute():
        raise ValueError(f"{field_name} must be relative.")

    if value != path.as_posix():
        raise ValueError(f"{field_name} must be a normalized relative path.")

    if any(part in ("", ".", "..") for part in value.split("/")):
        raise ValueError(f"{field_name} contains an invalid path component.")


@dataclass(frozen=True)
class RepositoryFile:
    """Represent an eligible repository file discovered for inspection."""

    relative_path: str
    extension: str
    size_bytes: int

    def __post_init__(self) -> None:
        _validate_relative_path(self.relative_path, "relative_path")

        if type(self.extension) is not str:
            raise TypeError("extension must be a string.")

        if self.extension:
            if (
                not self.extension.startswith(".")
                or self.extension == "."
                or "/" in self.extension
                or "\\" in self.extension
                or self.extension != self.extension.casefold()
            ):
                raise ValueError("extension must be a normalized file suffix.")

        if type(self.size_bytes) is not int:
            raise TypeError("size_bytes must be an integer.")

        if self.size_bytes < 0:
            raise ValueError("size_bytes cannot be negative.")


@dataclass(frozen=True)
class RepositoryInspection:
    """Represent the inspected content of a repository file."""

    relative_path: str
    content: str
    line_count: int
    size_bytes: int

    def __post_init__(self) -> None:
        _validate_relative_path(self.relative_path, "relative_path")

        if type(self.content) is not str:
            raise TypeError("content must be a string.")

        if type(self.line_count) is not int:
            raise TypeError("line_count must be an integer.")

        if self.line_count < 0:
            raise ValueError("line_count cannot be negative.")

        if type(self.size_bytes) is not int:
            raise TypeError("size_bytes must be an integer.")

        if self.size_bytes < 0:
            raise ValueError("size_bytes cannot be negative.")

        try:
            actual_size = len(self.content.encode("utf-8"))
        except UnicodeEncodeError:
            raise ValueError("content must be valid UTF-8 text.") from None

        if self.size_bytes != actual_size:
            raise ValueError("size_bytes does not match the UTF-8 content size.")

        if self.line_count != len(self.content.splitlines()):
            raise ValueError("line_count does not match the content.")


@dataclass(frozen=True)
class SourceReference:
    """Identify a precise source location within a repository file."""

    relative_path: str
    start_line: int
    end_line: int

    def __post_init__(self) -> None:
        _validate_relative_path(self.relative_path, "relative_path")

        if type(self.start_line) is not int:
            raise TypeError("start_line must be an integer.")

        if type(self.end_line) is not int:
            raise TypeError("end_line must be an integer.")

        if self.start_line < 1:
            raise ValueError("start_line must be positive.")

        if self.end_line < self.start_line:
            raise ValueError("end_line cannot be before start_line.")
