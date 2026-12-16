
"""Tests for PRAMAN repository filesystem safety checks."""

import os
import stat
from pathlib import Path
from types import SimpleNamespace

import pytest

from framework.repository.filesystem import (
    is_filesystem_link,
    validate_directory_ancestry,
    validate_regular_file_path,
)


def test_is_filesystem_link_accepts_regular_file(tmp_path: Path) -> None:
    file_path = tmp_path / "example.py"
    file_path.write_text("print('safe')", encoding="utf-8")

    assert is_filesystem_link(file_path) is False


def test_is_filesystem_link_accepts_regular_directory(
    tmp_path: Path,
) -> None:
    directory = tmp_path / "source"
    directory.mkdir()

    assert is_filesystem_link(directory) is False


def test_is_filesystem_link_detects_symbolic_link(
    tmp_path: Path,
) -> None:
    target = tmp_path / "target"
    target.mkdir()

    link = tmp_path / "link"

    try:
        link.symlink_to(target, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Directory symbolic links are unavailable.")

    assert is_filesystem_link(link) is True


def test_is_filesystem_link_detects_windows_reparse_point(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    file_path = tmp_path / "example.py"
    file_path.write_text("print('safe')", encoding="utf-8")

    original_lstat = Path.lstat

    def fake_lstat(path: Path):
        result = original_lstat(path)

        if path == file_path:
            return SimpleNamespace(
                st_mode=result.st_mode,
                st_file_attributes=0x400,
            )

        return result

    monkeypatch.setattr(Path, "lstat", fake_lstat)

    assert is_filesystem_link(file_path) is True


def test_validate_directory_ancestry_accepts_normal_directory(
    tmp_path: Path,
) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()

    result = validate_directory_ancestry(repository)

    assert result == repository.resolve()
    assert result.is_dir()


def test_validate_directory_ancestry_rejects_root_symlink(
    tmp_path: Path,
) -> None:
    target = tmp_path / "target"
    target.mkdir()

    link = tmp_path / "repository-link"

    try:
        link.symlink_to(target, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Directory symbolic links are unavailable.")

    with pytest.raises(ValueError, match="symbolic links"):
        validate_directory_ancestry(link)


def test_validate_directory_ancestry_rejects_parent_symlink(
    tmp_path: Path,
) -> None:
    target = tmp_path / "target"
    target.mkdir()

    link = tmp_path / "linked-parent"

    try:
        link.symlink_to(target, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Directory symbolic links are unavailable.")

    repository = link / "repository"
    repository.mkdir()

    with pytest.raises(ValueError, match="symbolic links"):
        validate_directory_ancestry(repository)


def test_validate_directory_ancestry_rejects_missing_directory(
    tmp_path: Path,
) -> None:
    with pytest.raises(OSError):
        validate_directory_ancestry(tmp_path / "missing")


def test_validate_directory_ancestry_rejects_file(
    tmp_path: Path,
) -> None:
    file_path = tmp_path / "example.py"
    file_path.write_text("print('safe')", encoding="utf-8")

    with pytest.raises(ValueError, match="must be a directory"):
        validate_directory_ancestry(file_path)


def test_validate_regular_file_path_accepts_regular_file(
    tmp_path: Path,
) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()

    source = repository / "src"
    source.mkdir()

    file_path = source / "example.py"
    file_path.write_text("print('safe')", encoding="utf-8")

    result = validate_regular_file_path(
        repository.resolve(),
        Path("src/example.py"),
    )

    assert result == file_path.resolve()
    assert result.is_file()


def test_validate_regular_file_path_rejects_file_symlink(
    tmp_path: Path,
) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()

    outside_file = tmp_path / "outside.py"
    outside_file.write_text("print('outside')", encoding="utf-8")

    link = repository / "linked.py"

    try:
        link.symlink_to(outside_file)
    except (OSError, NotImplementedError):
        pytest.skip("File symbolic links are unavailable.")

    with pytest.raises(ValueError, match="Symbolic links"):
        validate_regular_file_path(
            repository.resolve(),
            Path("linked.py"),
        )


def test_validate_regular_file_path_rejects_directory_as_file(
    tmp_path: Path,
) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()

    directory = repository / "source"
    directory.mkdir()

    with pytest.raises(ValueError, match="regular file"):
        validate_regular_file_path(
            repository.resolve(),
            Path("source"),
        )


def test_validate_regular_file_path_rejects_missing_file(
    tmp_path: Path,
) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()

    with pytest.raises(OSError):
        validate_regular_file_path(
            repository.resolve(),
            Path("missing.py"),
        )


def test_validate_regular_file_path_rejects_reparse_point(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()

    file_path = repository / "example.py"
    file_path.write_text("print('safe')", encoding="utf-8")

    original_lstat = Path.lstat

    def fake_lstat(path: Path):
        result = original_lstat(path)

        if path == file_path:
            return SimpleNamespace(
                st_mode=result.st_mode,
                st_file_attributes=0x400,
            )

        return result

    monkeypatch.setattr(Path, "lstat", fake_lstat)

    with pytest.raises(ValueError, match="reparse points"):
        validate_regular_file_path(
            repository.resolve(),
            Path("example.py"),
        )


def test_validate_directory_ancestry_rejects_reparse_point(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()

    original_lstat = Path.lstat

    def fake_lstat(path: Path):
        result = original_lstat(path)

        if path == repository:
            return SimpleNamespace(
                st_mode=result.st_mode,
                st_file_attributes=0x400,
            )

        return result

    monkeypatch.setattr(Path, "lstat", fake_lstat)

    with pytest.raises(ValueError, match="reparse points"):
        validate_directory_ancestry(repository)


def test_validate_regular_file_path_rejects_traversal(
    tmp_path: Path,
) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()

    with pytest.raises(ValueError, match="traversal"):
        validate_regular_file_path(
            repository,
            Path("../outside.py"),
        )


def test_validate_regular_file_path_rejects_absolute_path(
    tmp_path: Path,
) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()

    outside_file = tmp_path / "outside.py"
    outside_file.write_text("print('outside')", encoding="utf-8")

    with pytest.raises(ValueError, match="must be relative"):
        validate_regular_file_path(
            repository,
            outside_file.resolve(),
        )


def test_validate_regular_file_path_rejects_colon(
    tmp_path: Path,
) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()

    with pytest.raises(ValueError, match="drive or colon"):
        validate_regular_file_path(
            repository,
            Path("source:stream.py"),
        )


def test_validate_regular_file_path_rejects_invalid_argument_types(
    tmp_path: Path,
) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()

    with pytest.raises(TypeError, match="root must be a Path"):
        validate_regular_file_path(
            str(repository),  # type: ignore[arg-type]
            Path("example.py"),
        )

    with pytest.raises(TypeError, match="relative_path must be a Path"):
        validate_regular_file_path(
            repository,
            "example.py",  # type: ignore[arg-type]
        )
