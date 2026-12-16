import os
import subprocess
from pathlib import Path

import stat
from types import SimpleNamespace

import pytest

from framework.execution.repository import RepositoryVerifier
from framework.execution.snapshot import ExecutionSourceSnapshotBuilder
from framework.execution.snapshot_verifier import (
    SnapshotDirectoryVerifier,
    SnapshotVerificationError,
)


def run_git(directory: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(directory), *arguments],
        capture_output=True,
        check=True,
        text=True,
        timeout=10,
        shell=False,
    )
    return result.stdout.strip()


def create_repository(tmp_path: Path) -> Path:
    root = tmp_path / "repository"
    root.mkdir()

    run_git(root, "init")
    run_git(root, "config", "user.name", "PRAMAN Tests")
    run_git(root, "config", "user.email", "tests@example.invalid")

    tests_directory = root / "tests"
    tests_directory.mkdir()

    (tests_directory / "test_example.py").write_text(
        "def test_example():\n    assert True\n",
        encoding="utf-8",
    )

    (root / "README.md").write_text(
        "# Approved repository version\n",
        encoding="utf-8",
    )

    run_git(root, "add", ".")
    run_git(root, "commit", "-m", "Initial test commit")

    return root


def build_snapshot(tmp_path: Path):
    root = create_repository(tmp_path)

    approved = RepositoryVerifier().verify(
        root,
        test_paths=("tests/test_example.py",),
    )

    destination_parent = tmp_path / "snapshots"
    destination_parent.mkdir()

    builder = ExecutionSourceSnapshotBuilder(
        destination_parent=destination_parent,
    )

    return builder.build(approved)


def test_verify_accepts_unchanged_snapshot(tmp_path):
    snapshot = build_snapshot(tmp_path)

    result = SnapshotDirectoryVerifier().verify(snapshot)

    assert result.snapshot_fingerprint == snapshot.fingerprint
    assert result.verified_file_count == snapshot.file_count
    assert result.total_size_bytes == snapshot.total_size_bytes


def test_verify_rejects_modified_file_content(tmp_path):
    snapshot = build_snapshot(tmp_path)

    readme = Path(snapshot.snapshot_directory) / "README.md"
    readme.write_text(
        "# Modified after snapshot creation\n",
        encoding="utf-8",
    )

    with pytest.raises(SnapshotVerificationError):
        SnapshotDirectoryVerifier().verify(snapshot)

def test_verify_rejects_file_growth_during_read(
    tmp_path,
    monkeypatch,
):
    snapshot = build_snapshot(tmp_path)

    readme = Path(snapshot.snapshot_directory) / "README.md"

    original_read = os.read
    read_calls = 0

    def mocked_read(descriptor, size):
        nonlocal read_calls

        result = original_read(descriptor, size)
        read_calls += 1

        if read_calls == 1:
            with readme.open("ab") as file:
                file.write(b"unexpected appended content")

        return result

    monkeypatch.setattr(os, "read", mocked_read)

    with pytest.raises(
        SnapshotVerificationError,
        match="grew during verification",
    ):
        SnapshotDirectoryVerifier().verify(snapshot)


def test_verify_rejects_missing_file(tmp_path):
    snapshot = build_snapshot(tmp_path)

    readme = Path(snapshot.snapshot_directory) / "README.md"
    readme.unlink()

    with pytest.raises(SnapshotVerificationError):
        SnapshotDirectoryVerifier().verify(snapshot)


def test_verify_rejects_unexpected_file(tmp_path):
    snapshot = build_snapshot(tmp_path)

    unexpected_file = (
        Path(snapshot.snapshot_directory) / "unexpected.py"
    )
    unexpected_file.write_text(
        "print('unapproved code')\n",
        encoding="utf-8",
    )

    with pytest.raises(SnapshotVerificationError):
        SnapshotDirectoryVerifier().verify(snapshot)


def test_verify_rejects_symbolic_link(tmp_path):
    snapshot = build_snapshot(tmp_path)

    external_file = tmp_path / "external.py"
    external_file.write_text(
        "print('outside snapshot')\n",
        encoding="utf-8",
    )

    linked_file = (
        Path(snapshot.snapshot_directory) / "linked.py"
    )

    try:
        os.symlink(external_file, linked_file)
    except (OSError, NotImplementedError):
        pytest.skip("Symbolic links are unavailable on this system.")

    with pytest.raises(SnapshotVerificationError):
        SnapshotDirectoryVerifier().verify(snapshot)

def test_verify_rejects_symbolic_link_in_snapshot_ancestor(tmp_path):
    snapshot = build_snapshot(tmp_path)

    snapshot_directory = Path(snapshot.snapshot_directory)
    original_parent = snapshot_directory.parent
    replacement_parent = tmp_path / "replacement"

    replacement_parent.mkdir()

    try:
        original_parent.rename(tmp_path / "original_snapshots")
        os.symlink(
            replacement_parent,
            original_parent,
            target_is_directory=True,
        )
    except (OSError, NotImplementedError):
        pytest.skip("Directory symbolic links are unavailable.")

    with pytest.raises(SnapshotVerificationError):
        SnapshotDirectoryVerifier().verify(snapshot)

def test_verify_rejects_symbolic_link_ancestor_deterministically(
    tmp_path,
    monkeypatch,
):
    snapshot = build_snapshot(tmp_path)
    snapshot_directory = Path(snapshot.snapshot_directory)
    symbolic_ancestor = snapshot_directory.parent

    original_lstat = Path.lstat

    def mocked_lstat(path):
        if path == symbolic_ancestor:
            return SimpleNamespace(
                st_mode=stat.S_IFLNK | 0o777,
                st_file_attributes=0,
            )

        return original_lstat(path)

    monkeypatch.setattr(Path, "lstat", mocked_lstat)

    with pytest.raises(
        SnapshotVerificationError,
        match="ancestors must be real directories",
    ):
        SnapshotDirectoryVerifier().verify(snapshot)


def test_verify_rejects_unexpected_empty_directory(tmp_path):
    snapshot = build_snapshot(tmp_path)

    unexpected_directory = (
        Path(snapshot.snapshot_directory) / "unapproved"
    )
    unexpected_directory.mkdir()

    with pytest.raises(SnapshotVerificationError):
        SnapshotDirectoryVerifier().verify(snapshot)

@pytest.mark.skipif(os.name != "posix", reason="POSIX permissions required")
def test_verify_rejects_unexpected_file_permissions(tmp_path):
    snapshot = build_snapshot(tmp_path)

    readme = Path(snapshot.snapshot_directory) / "README.md"
    os.chmod(readme, 0o600)

    with pytest.raises(SnapshotVerificationError):
        SnapshotDirectoryVerifier().verify(snapshot)

@pytest.mark.skipif(os.name != "posix", reason="POSIX permissions required")
def test_verify_rejects_permissions_changed_after_open(
    tmp_path,
    monkeypatch,
):
    from types import SimpleNamespace

    snapshot = build_snapshot(tmp_path)
    readme = Path(snapshot.snapshot_directory) / "README.md"

    original_fstat = os.fstat
    original_metadata = readme.stat()
    matching_calls = 0

    def mocked_fstat(descriptor):
        nonlocal matching_calls

        metadata = original_fstat(descriptor)

        if (
            metadata.st_dev == original_metadata.st_dev
            and metadata.st_ino == original_metadata.st_ino
        ):
            matching_calls += 1

            if matching_calls == 2:
                return SimpleNamespace(
                    st_mode=stat.S_IFREG | 0o600,
                    st_size=metadata.st_size,
                    st_dev=metadata.st_dev,
                    st_ino=metadata.st_ino,
                    st_mtime_ns=metadata.st_mtime_ns,
                    st_ctime_ns=metadata.st_ctime_ns,
                )

        return metadata

    monkeypatch.setattr(os, "fstat", mocked_fstat)

    with pytest.raises(
        SnapshotVerificationError,
        match="changed during verification",
    ):
        SnapshotDirectoryVerifier().verify(snapshot)

def test_verify_rejects_unexpected_nested_directory(tmp_path):
    snapshot = build_snapshot(tmp_path)

    unexpected_directory = (
        Path(snapshot.snapshot_directory)
        / "tests"
        / "unapproved"
    )
    unexpected_directory.mkdir()

    with pytest.raises(SnapshotVerificationError):
        SnapshotDirectoryVerifier().verify(snapshot)

def test_verify_rejects_snapshot_path_with_parent_component(tmp_path):
    snapshot = build_snapshot(tmp_path)
    original_directory = snapshot.snapshot_directory

    object.__setattr__(
        snapshot,
        "snapshot_directory",
        str(Path(original_directory).parent / ".." / Path(original_directory).name),
    )

    with pytest.raises(
        SnapshotVerificationError,
        match="Snapshot metadata or manifest is invalid",
    ):
        SnapshotDirectoryVerifier().verify(snapshot)

def test_verify_rejects_unexpected_nested_file(tmp_path):
    snapshot = build_snapshot(tmp_path)

    unexpected_file = (
        Path(snapshot.snapshot_directory)
        / "tests"
        / "unapproved.py"
    )
    unexpected_file.write_text(
        "print('unapproved code')\n",
        encoding="utf-8",
    )

    with pytest.raises(SnapshotVerificationError):
        SnapshotDirectoryVerifier().verify(snapshot)

def test_manifest_serialization_rejects_frozen_model_bypass(tmp_path):
    snapshot = build_snapshot(tmp_path)

    file_entry = snapshot.manifest.files[0]
    object.__setattr__(file_entry, "git_mode", "100777")

    with pytest.raises(ValueError):
        snapshot.manifest.to_canonical_bytes()


def test_verify_rejects_invalid_manifest_after_frozen_model_bypass(
    tmp_path,
):
    snapshot = build_snapshot(tmp_path)

    file_entry = snapshot.manifest.files[0]
    object.__setattr__(file_entry, "git_mode", "100777")

    with pytest.raises(SnapshotVerificationError):
        SnapshotDirectoryVerifier().verify(snapshot)