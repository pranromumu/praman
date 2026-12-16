
import os
from types import SimpleNamespace
from pathlib import Path

import pytest

from framework.repository.inspection import inspect_repository_file
from framework.repository.models import RepositoryInspection
from framework.repository import inspection


def _create_repository(tmp_path: Path) -> Path:
    root = tmp_path / "repository"
    root.mkdir()
    return root


def test_inspect_repository_file_returns_expected_result(tmp_path):
    root = _create_repository(tmp_path)
    source = root / "example.py"
    source.write_bytes(b"first line\nsecond line\n")

    result = inspect_repository_file(root, "example.py")

    assert isinstance(result, RepositoryInspection)
    assert result.relative_path == "example.py"
    assert result.content == "first line\nsecond line\n"
    assert result.line_count == 2
    assert result.size_bytes == len(b"first line\nsecond line\n")


def test_inspect_repository_file_accepts_path_arguments(tmp_path):
    root = _create_repository(tmp_path)
    source = root / "example.py"
    source.write_bytes(b"print('hello')\n")

    result = inspect_repository_file(root, Path("example.py"))

    assert result.relative_path == "example.py"
    assert result.content == "print('hello')\n"


def test_inspect_repository_file_supports_nested_paths(tmp_path):
    root = _create_repository(tmp_path)
    nested = root / "framework" / "repository"
    nested.mkdir(parents=True)
    (nested / "inspection.py").write_text(
        "def inspect():\n    return True\n",
        encoding="utf-8",
    )

    result = inspect_repository_file(
        root,
        "framework/repository/inspection.py",
    )

    assert result.relative_path == "framework/repository/inspection.py"
    assert result.line_count == 2


def test_inspect_empty_file(tmp_path):
    root = _create_repository(tmp_path)
    (root / "empty.py").write_bytes(b"")

    result = inspect_repository_file(root, "empty.py")

    assert result.content == ""
    assert result.line_count == 0
    assert result.size_bytes == 0


@pytest.mark.parametrize(
    "root_directory",
    [
        None,
        123,
        [],
    ],
)
def test_rejects_invalid_root_type(tmp_path, root_directory):
    with pytest.raises(ValueError, match="root"):
        inspect_repository_file(root_directory, "example.py")


@pytest.mark.parametrize(
    "root_directory",
    [
        "",
        "   ",
        "\x00",
    ],
)
def test_rejects_empty_or_null_root(root_directory):
    with pytest.raises(ValueError):
        inspect_repository_file(root_directory, "example.py")


@pytest.mark.parametrize(
    "relative_path",
    [
        None,
        123,
        [],
    ],
)
def test_rejects_invalid_relative_path_type(tmp_path, relative_path):
    root = _create_repository(tmp_path)

    with pytest.raises(ValueError, match="path"):
        inspect_repository_file(root, relative_path)


@pytest.mark.parametrize(
    "relative_path",
    [
        "",
        "   ",
        "\x00example.py",
    ],
)
def test_rejects_empty_or_null_relative_path(tmp_path, relative_path):
    root = _create_repository(tmp_path)

    with pytest.raises(ValueError):
        inspect_repository_file(root, relative_path)


@pytest.mark.parametrize(
    "relative_path",
    [
        "../outside.py",
        "framework/../../outside.py",
        "nested/../example.py",
    ],
)
def test_rejects_path_traversal(tmp_path, relative_path):
    root = _create_repository(tmp_path)

    with pytest.raises(ValueError, match="traversal"):
        inspect_repository_file(root, relative_path)


@pytest.mark.parametrize(
    "relative_path",
    [
        "C:/outside/example.py",
        "folder/file:stream.py",
    ],
)
def test_rejects_drive_and_colon_paths(tmp_path, relative_path):
    root = _create_repository(tmp_path)

    with pytest.raises(ValueError):
        inspect_repository_file(root, relative_path)


def test_rejects_absolute_path(tmp_path):
    root = _create_repository(tmp_path)
    outside = tmp_path / "outside.py"
    outside.write_text("outside\n", encoding="utf-8")

    with pytest.raises(ValueError, match="relative"):
        inspect_repository_file(root, outside)


@pytest.mark.parametrize(
    "relative_path",
    [
        ".env",
        ".env.local",
        "qa-engine.local-test.yaml",
        "id_rsa",
        "credentials.json",
        "secrets.yaml",
        "private.pem",
        "private.key",
    ],
)
def test_rejects_protected_files(tmp_path, relative_path):
    root = _create_repository(tmp_path)

    with pytest.raises(ValueError):
        inspect_repository_file(root, relative_path)


@pytest.mark.parametrize(
    "relative_path",
    [
        ".git/config",
        ".venv/pyvenv.cfg",
        "node_modules/package.json",
        ".aws/credentials",
        "artifacts/report.json",
        "build/output.py",
    ],
)
def test_rejects_protected_directories(tmp_path, relative_path):
    root = _create_repository(tmp_path)

    with pytest.raises(ValueError, match="protected directory"):
        inspect_repository_file(root, relative_path)


@pytest.mark.parametrize(
    "relative_path",
    [
        "image.png",
        "archive.zip",
        "program.exe",
        "unknown.xyz",
    ],
)
def test_rejects_unsupported_file_types(tmp_path, relative_path):
    root = _create_repository(tmp_path)

    with pytest.raises(ValueError, match="supported"):
        inspect_repository_file(root, relative_path)


def test_rejects_missing_file(tmp_path):
    root = _create_repository(tmp_path)

    with pytest.raises(FileNotFoundError):
        inspect_repository_file(root, "missing.py")


def test_rejects_root_that_is_a_file(tmp_path):
    root_file = tmp_path / "not-a-directory.py"
    root_file.write_text("content", encoding="utf-8")

    with pytest.raises(ValueError, match="directory"):
        inspect_repository_file(root_file, "example.py")


def test_rejects_root_symbolic_link(tmp_path):
    actual_root = _create_repository(tmp_path)
    linked_root = tmp_path / "linked-repository"

    try:
        linked_root.symlink_to(actual_root, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Symbolic-link creation is unavailable.")

    with pytest.raises(ValueError, match="symbolic link"):
        inspect_repository_file(linked_root, "example.py")


def test_rejects_file_symbolic_link(tmp_path):
    root = _create_repository(tmp_path)
    outside = tmp_path / "outside.py"
    outside.write_text("outside\n", encoding="utf-8")
    linked_file = root / "linked.py"

    try:
        linked_file.symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("Symbolic-link creation is unavailable.")

    with pytest.raises(ValueError, match="Symbolic links"):
        inspect_repository_file(root, "linked.py")


def test_rejects_directory_symbolic_link(tmp_path):
    root = _create_repository(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "example.py").write_text("outside\n", encoding="utf-8")

    linked_directory = root / "linked"

    try:
        linked_directory.symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Symbolic-link creation is unavailable.")

    with pytest.raises(ValueError, match="Symbolic links"):
        inspect_repository_file(root, "linked/example.py")


def test_rejects_file_outside_repository(tmp_path):
    root = _create_repository(tmp_path)
    outside = tmp_path / "outside.py"
    outside.write_text("outside\n", encoding="utf-8")

    with pytest.raises(ValueError):
        inspect_repository_file(root, "../outside.py")


def test_rejects_file_exceeding_size_limit(tmp_path, monkeypatch):
    root = _create_repository(tmp_path)
    (root / "large.py").write_bytes(b"x" * 20)

    monkeypatch.setattr(inspection, "MAX_FILE_SIZE_BYTES", 10)

    with pytest.raises(ValueError, match="maximum file size"):
        inspect_repository_file(root, "large.py")



def test_reads_no_more_than_size_limit_plus_one_byte(
    tmp_path,
    monkeypatch,
):
    root = _create_repository(tmp_path)
    (root / "example.py").write_bytes(b"x" * 20)

    monkeypatch.setattr(inspection, "MAX_FILE_SIZE_BYTES", 10)

    original_open = Path.open
    original_fstat = os.fstat
    requested_sizes = []

    class TrackingStream:
        def __init__(self, stream):
            self._stream = stream

        def __enter__(self):
            self._stream.__enter__()
            return self

        def __exit__(self, *args):
            return self._stream.__exit__(*args)

        def fileno(self):
            return self._stream.fileno()

        def read(self, size=-1):
            requested_sizes.append(size)
            return self._stream.read(size)

    def tracked_open(path, *args, **kwargs):
        stream = original_open(path, *args, **kwargs)

        if path.name == "example.py":
            return TrackingStream(stream)

        return stream

    def simulated_fstat(file_descriptor):
        actual = original_fstat(file_descriptor)

        return SimpleNamespace(
            st_mode=actual.st_mode,
            st_size=10,
            st_mtime_ns=actual.st_mtime_ns,
            st_ino=actual.st_ino,
        )

    monkeypatch.setattr(Path, "open", tracked_open)
    monkeypatch.setattr(inspection.os, "fstat", simulated_fstat)

    with pytest.raises(ValueError, match="maximum file size"):
        inspect_repository_file(root, "example.py")

    assert requested_sizes == [11]


def test_rejects_invalid_utf8(tmp_path):
    root = _create_repository(tmp_path)
    (root / "invalid.py").write_bytes(b"\xff\xfe\xfa")

    with pytest.raises(UnicodeDecodeError):
        inspect_repository_file(root, "invalid.py")


def test_inspection_does_not_modify_source_file(tmp_path):
    root = _create_repository(tmp_path)
    source = root / "example.py"
    original_content = b"print('unchanged')\n"
    source.write_bytes(original_content)

    original_stat = source.stat()

    inspect_repository_file(root, "example.py")

    assert source.read_bytes() == original_content
    assert source.stat().st_size == original_stat.st_size
    assert source.stat().st_mtime_ns == original_stat.st_mtime_ns


def test_inspection_does_not_execute_source_code(tmp_path):
    root = _create_repository(tmp_path)
    marker = tmp_path / "executed.txt"
    source = root / "example.py"

    source.write_text(
        f"from pathlib import Path\nPath({str(marker)!r}).write_text('executed')\n",
        encoding="utf-8",
    )

    result = inspect_repository_file(root, "example.py")

    assert "write_text" in result.content
    assert not marker.exists()


def test_inspection_preserves_unicode_content(tmp_path):
    root = _create_repository(tmp_path)
    source = root / "example.py"
    source.write_bytes("# café — 日本語\n".encode("utf-8"))

    result = inspect_repository_file(root, "example.py")

    assert result.content == "# café — 日本語\n"
    assert result.line_count == 1
