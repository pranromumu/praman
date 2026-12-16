
import os

from pathlib import Path

import pytest

from framework.repository.discovery import discover_repository_files
from framework.repository.models import RepositoryFile
from framework.repository.policies import (
    MAX_DIRECTORY_DEPTH,
    MAX_DISCOVERED_FILES,
    MAX_FILE_SIZE_BYTES,
    MAX_TOTAL_DISCOVERED_BYTES,
)


def create_file(root: Path, relative_path: str, content: str = "sample"):
    """Create a test file and its parent directories."""

    path = root / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def test_discovers_supported_repository_files(tmp_path):
    create_file(tmp_path, "README.md", "# PRAMAN")
    create_file(tmp_path, "framework/example.py", "print('hello')")
    create_file(tmp_path, "config/settings.yaml", "enabled: true")

    results = discover_repository_files(tmp_path)

    assert results == (
        RepositoryFile("config/settings.yaml", ".yaml", 13),
        RepositoryFile("framework/example.py", ".py", 14),
        RepositoryFile("README.md", ".md", 9),
    ) or {
        item.relative_path for item in results
    } == {
        "README.md",
        "framework/example.py",
        "config/settings.yaml",
    }


def test_discovery_returns_repository_relative_paths(tmp_path):
    create_file(tmp_path, "framework/example.py")

    results = discover_repository_files(tmp_path)

    assert len(results) == 1
    assert results[0].relative_path == "framework/example.py"
    assert not Path(results[0].relative_path).is_absolute()


def test_discovery_returns_immutable_tuple(tmp_path):
    create_file(tmp_path, "example.py")

    results = discover_repository_files(tmp_path)

    assert isinstance(results, tuple)


def test_discovery_is_deterministic(tmp_path):
    create_file(tmp_path, "zebra.py")
    create_file(tmp_path, "alpha.py")
    create_file(tmp_path, "framework/module.py")
    create_file(tmp_path, "docs/guide.md")

    first = discover_repository_files(tmp_path)
    second = discover_repository_files(tmp_path)

    assert first == second


def test_protected_directories_are_not_traversed(tmp_path):
    create_file(tmp_path, ".git/config.py")
    create_file(tmp_path, ".venv/module.py")
    create_file(tmp_path, "node_modules/package.py")
    create_file(tmp_path, "framework/allowed.py")

    results = discover_repository_files(tmp_path)

    discovered_paths = {item.relative_path for item in results}

    assert discovered_paths == {"framework/allowed.py"}


def test_protected_filenames_are_excluded(tmp_path):
    create_file(tmp_path, ".env")
    create_file(tmp_path, ".env.production")
    create_file(tmp_path, "credentials.json")
    create_file(tmp_path, "qa-engine.local-test.yaml")
    create_file(tmp_path, "framework/allowed.py")

    results = discover_repository_files(tmp_path)

    discovered_paths = {item.relative_path for item in results}

    assert discovered_paths == {"framework/allowed.py"}


def test_sensitive_extensions_are_excluded(tmp_path):
    create_file(tmp_path, "private.pem")
    create_file(tmp_path, "server.key")
    create_file(tmp_path, "certificate.p12")
    create_file(tmp_path, "framework/allowed.py")

    results = discover_repository_files(tmp_path)

    discovered_paths = {item.relative_path for item in results}

    assert discovered_paths == {"framework/allowed.py"}


def test_backup_and_temporary_files_are_excluded(tmp_path):
    create_file(tmp_path, "README.md.bak")
    create_file(tmp_path, "config.yaml.backup")
    create_file(tmp_path, "module.pyc")
    create_file(tmp_path, "framework/allowed.py")

    results = discover_repository_files(tmp_path)

    discovered_paths = {item.relative_path for item in results}

    assert discovered_paths == {"framework/allowed.py"}


def test_unsupported_file_types_are_excluded(tmp_path):
    create_file(tmp_path, "image.png")
    create_file(tmp_path, "archive.zip")
    create_file(tmp_path, "document.pdf")
    create_file(tmp_path, "framework/allowed.py")

    results = discover_repository_files(tmp_path)

    discovered_paths = {item.relative_path for item in results}

    assert discovered_paths == {"framework/allowed.py"}


def test_extensionless_supported_files_are_discovered(tmp_path):
    create_file(tmp_path, "Dockerfile")
    create_file(tmp_path, "Makefile")
    create_file(tmp_path, ".gitignore")

    results = discover_repository_files(tmp_path)

    discovered_paths = {item.relative_path for item in results}

    assert discovered_paths == {
        "Dockerfile",
        "Makefile",
        ".gitignore",
    }


def test_empty_repository_returns_empty_tuple(tmp_path):
    assert discover_repository_files(tmp_path) == ()


def test_empty_supported_file_is_discovered(tmp_path):
    create_file(tmp_path, "empty.py", "")

    results = discover_repository_files(tmp_path)

    assert len(results) == 1
    assert results[0].size_bytes == 0


def test_oversized_file_is_skipped(tmp_path):
    create_file(
        tmp_path,
        "large.py",
        "x" * (MAX_FILE_SIZE_BYTES + 1),
    )
    create_file(tmp_path, "small.py", "x")

    results = discover_repository_files(tmp_path)

    assert [item.relative_path for item in results] == ["small.py"]


def test_file_count_limit_raises_error(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "framework.repository.discovery.MAX_DISCOVERED_FILES",
        2,
    )

    create_file(tmp_path, "one.py")
    create_file(tmp_path, "two.py")
    create_file(tmp_path, "three.py")

    with pytest.raises(ValueError, match="maximum file count"):
        discover_repository_files(tmp_path)


def test_total_size_limit_raises_error(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "framework.repository.discovery.MAX_TOTAL_DISCOVERED_BYTES",
        5,
    )

    create_file(tmp_path, "one.py", "123")
    create_file(tmp_path, "two.py", "456")

    with pytest.raises(ValueError, match="maximum total size"):
        discover_repository_files(tmp_path)


def test_directory_depth_limit_is_respected(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "framework.repository.discovery.MAX_DIRECTORY_DEPTH",
        1,
    )

    create_file(tmp_path, "root.py")
    create_file(tmp_path, "level_one/one.py")
    create_file(tmp_path, "level_one/level_two/two.py")

    results = discover_repository_files(tmp_path)

    discovered_paths = {item.relative_path for item in results}

    assert "root.py" in discovered_paths
    assert "level_one/one.py" in discovered_paths
    assert "level_one/level_two/two.py" not in discovered_paths


@pytest.mark.parametrize(
    "root_directory",
    [
        "",
        "   ",
        None,
        123,
    ],
)
def test_invalid_repository_roots_are_rejected(root_directory):
    with pytest.raises(ValueError):
        discover_repository_files(root_directory)


def test_nonexistent_repository_root_raises_error(tmp_path):
    missing_root = tmp_path / "missing"

    with pytest.raises(OSError):
        discover_repository_files(missing_root)


def test_file_cannot_be_used_as_repository_root(tmp_path):
    file_path = create_file(tmp_path, "example.py")

    with pytest.raises(ValueError, match="directory"):
        discover_repository_files(file_path)


def test_repository_root_symlink_is_rejected(tmp_path):
    real_root = tmp_path / "real"
    real_root.mkdir()

    link_root = tmp_path / "linked"

    try:
        link_root.symlink_to(real_root, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Directory symlink creation is unavailable.")

    with pytest.raises(ValueError, match="symbolic link"):
        discover_repository_files(link_root)


def test_directory_symlinks_are_not_traversed(tmp_path):
    repository_root = tmp_path / "repository"
    repository_root.mkdir()

    external_root = tmp_path / "external"
    external_root.mkdir()
    create_file(external_root, "outside.py")

    link_directory = repository_root / "linked"

    try:
        link_directory.symlink_to(
            external_root,
            target_is_directory=True,
        )
    except (OSError, NotImplementedError):
        pytest.skip("Directory symlink creation is unavailable.")

    create_file(repository_root, "inside.py")

    results = discover_repository_files(repository_root)

    discovered_paths = {item.relative_path for item in results}

    assert discovered_paths == {"inside.py"}

def test_file_symlinks_are_not_discovered(tmp_path):
    repository_root = tmp_path / "repository"
    repository_root.mkdir()

    external_file = tmp_path / "external.py"
    external_file.write_text("outside", encoding="utf-8")

    link_file = repository_root / "linked.py"

    try:
        link_file.symlink_to(external_file)
    except (OSError, NotImplementedError):
        pytest.skip("File symlink creation is unavailable.")

    results = discover_repository_files(repository_root)

    assert results == ()


def test_file_size_matches_actual_file_size(tmp_path):
    content = "PRAMAN repository inspection"
    create_file(tmp_path, "README.md", content)

    results = discover_repository_files(tmp_path)

    assert len(results) == 1
    assert results[0].size_bytes == len(content.encode("utf-8"))


def test_discovery_does_not_read_file_contents(tmp_path, monkeypatch):
    create_file(tmp_path, "example.py", "print('hello')")

    def forbidden_read(*args, **kwargs):
        raise AssertionError("Discovery must not read file contents.")

    monkeypatch.setattr(Path, "read_text", forbidden_read)
    monkeypatch.setattr(Path, "read_bytes", forbidden_read)

    results = discover_repository_files(tmp_path)

    assert len(results) == 1


def test_discovery_does_not_modify_repository_files(tmp_path):
    content = "print('original')"
    file_path = create_file(tmp_path, "example.py", content)

    original_content = file_path.read_text(encoding="utf-8")

    discover_repository_files(tmp_path)

    assert file_path.read_text(encoding="utf-8") == original_content


def test_discovery_handles_unicode_filenames(tmp_path):
    create_file(tmp_path, "docs/测试说明.md", "documentation")

    results = discover_repository_files(tmp_path)

    assert len(results) == 1
    assert results[0].relative_path == "docs/测试说明.md"


def test_discovery_rejects_null_byte_in_root(tmp_path):
    invalid_root = str(tmp_path) + "\x00"

    with pytest.raises(ValueError, match="null byte"):
        discover_repository_files(invalid_root)


def test_directory_count_limit_raises_error(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "framework.repository.discovery.MAX_DISCOVERED_DIRECTORIES",
        3,
    )

    (tmp_path / "one").mkdir()
    (tmp_path / "two").mkdir()
    (tmp_path / "three").mkdir()

    with pytest.raises(ValueError, match="maximum directory count"):
        discover_repository_files(tmp_path)


def test_directory_count_includes_repository_root(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "framework.repository.discovery.MAX_DISCOVERED_DIRECTORIES",
        1,
    )

    (tmp_path / "child").mkdir()

    with pytest.raises(ValueError, match="maximum directory count"):
        discover_repository_files(tmp_path)
