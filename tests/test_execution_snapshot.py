import hashlib
import subprocess
from pathlib import Path


import pytest

from framework.execution.repository import (
    RepositorySnapshot,
    RepositoryVerifier,
)
from framework.execution.snapshot import (
    ExecutionSourceSnapshotBuilder,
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


def create_builder(tmp_path: Path) -> ExecutionSourceSnapshotBuilder:
    destination_parent = tmp_path / "snapshots"
    destination_parent.mkdir()

    return ExecutionSourceSnapshotBuilder(
        destination_parent=destination_parent,
    )


def verify_repository(root: Path):
    return RepositoryVerifier().verify(
        root,
        test_paths=("tests/test_example.py",),
    )


def test_build_materializes_approved_repository(tmp_path):
    root = create_repository(tmp_path)
    approved = verify_repository(root)

    result = create_builder(tmp_path).build(approved)

    snapshot_directory = Path(result.snapshot_directory)

    assert snapshot_directory.is_dir()
    assert (
        snapshot_directory / "README.md"
    ).read_text(encoding="utf-8") == "# Approved repository version\n"

    assert (
        snapshot_directory / "tests" / "test_example.py"
    ).read_text(encoding="utf-8") == (
        "def test_example():\n    assert True\n"
    )

    assert result.repository_fingerprint == approved.fingerprint
    assert result.revision == approved.revision
    assert result.tree == approved.tree
    assert result.file_count == 2
    assert result.total_size_bytes > 0
    assert len(result.fingerprint) == 64


def test_build_uses_approved_commit_after_working_file_changes(tmp_path):
    root = create_repository(tmp_path)
    approved = verify_repository(root)

    (root / "README.md").write_text(
        "Unapproved working directory modification\n",
        encoding="utf-8",
    )

    result = create_builder(tmp_path).build(approved)

    materialized_readme = (
        Path(result.snapshot_directory) / "README.md"
    )

    assert materialized_readme.read_text(encoding="utf-8") == (
        "# Approved repository version\n"
    )


def test_build_uses_approved_commit_after_head_advances(tmp_path):
    root = create_repository(tmp_path)
    approved = verify_repository(root)

    (root / "README.md").write_text(
        "# Newer repository version\n",
        encoding="utf-8",
    )

    run_git(root, "add", "README.md")
    run_git(root, "commit", "-m", "Newer commit")

    assert run_git(root, "rev-parse", "HEAD") != approved.revision

    result = create_builder(tmp_path).build(approved)

    materialized_readme = (
        Path(result.snapshot_directory) / "README.md"
    )

    assert materialized_readme.read_text(encoding="utf-8") == (
        "# Approved repository version\n"
    )

    assert result.revision == approved.revision


def test_build_rejects_invalid_repository_snapshot_type(tmp_path):
    builder = create_builder(tmp_path)

    with pytest.raises(TypeError, match="exact RepositorySnapshot"):
        builder.build(object())

@pytest.mark.parametrize(
    ("field", "message"),
    [
        ("revision", "revision must be a full Git commit hash"),
        ("tree", "tree must be a full Git tree hash"),
    ],
)
def test_build_revalidates_repository_snapshot_after_frozen_model_bypass(
    tmp_path,
    field,
    message,
):
    root = create_repository(tmp_path)
    approved = verify_repository(root)
    builder = create_builder(tmp_path)

    object.__setattr__(approved, field, "invalid")

    with pytest.raises(ValueError, match=message):
        builder.build(approved)


def test_build_uses_validated_copy_if_original_snapshot_changes_after_validation(
    tmp_path,
    monkeypatch,
):
    root = create_repository(tmp_path)
    approved = verify_repository(root)
    builder = create_builder(tmp_path)

    expected_fingerprint = approved.fingerprint
    expected_revision = approved.revision
    expected_tree = approved.tree

    original_list_tree = builder._list_tree

    def mutate_original_snapshot(repository_root, revision):
        # This runs after repository identity validation has completed.
        object.__setattr__(approved, "fingerprint", "0" * 64)
        object.__setattr__(approved, "revision", "f" * 40)
        object.__setattr__(approved, "tree", "e" * 40)

        return original_list_tree(repository_root, revision)

    monkeypatch.setattr(
        builder,
        "_list_tree",
        mutate_original_snapshot,
    )

    result = builder.build(approved)

    assert approved.fingerprint == "0" * 64
    assert approved.revision == "f" * 40
    assert approved.tree == "e" * 40

    assert result.repository_fingerprint == expected_fingerprint
    assert result.revision == expected_revision
    assert result.tree == expected_tree

    assert result.manifest.repository_fingerprint == expected_fingerprint
    assert result.manifest.revision == expected_revision
    assert result.manifest.tree == expected_tree


@pytest.mark.parametrize(
    "raw_path",
    [
        b"",
        b"/absolute.py",
        b"../outside.py",
        b"tests/../../outside.py",
        b"tests\\outside.py",
        b"tests/file:stream.py",
        b"tests/.git/config",
        b"tests/CON.txt",
        b"tests/trailing.",
        b"tests/trailing ",
        b"tests/\xff.py",
        b"tests/invalid*.py",
        b"tests/invalid?.py",
        b'tests/invalid".py',
        b"tests/invalid<.py",
        b"tests/invalid>.py",
        b"tests/invalid|.py",
        b"tests/control\x01.py",
        "tests/caf\u0065\u0301.py".encode("utf-8"),
    ],
)
def test_decode_git_path_rejects_unsafe_paths(tmp_path, raw_path):
    builder = create_builder(tmp_path)

    with pytest.raises(ValueError):
        builder._decode_git_path(raw_path)


def test_tree_validation_rejects_case_collisions(tmp_path):
    builder = create_builder(tmp_path)

    with pytest.raises(ValueError, match="conflicting or case-colliding"):
        builder._validate_tree_paths(
            [
                ("README.md", "a" * 40),
                ("readme.md", "b" * 40),
            ]
        )


def test_tree_validation_rejects_file_directory_conflict(tmp_path):
    builder = create_builder(tmp_path)

    with pytest.raises(ValueError, match="conflicting or case-colliding"):
        builder._validate_tree_paths(
            [
                ("package", "a" * 40),
                ("package/module.py", "b" * 40),
            ]
        )


def test_build_rejects_repository_with_submodule_entry(tmp_path):
    root = create_repository(tmp_path)
    approved_commit = run_git(root, "rev-parse", "HEAD")

    run_git(
        root,
        "update-index",
        "--add",
        "--cacheinfo",
        f"160000,{approved_commit},vendor/submodule",
    )
    run_git(root, "commit", "-m", "Add submodule entry")

    revision = run_git(root, "rev-parse", "HEAD")
    tree = run_git(root, "rev-parse", "HEAD^{tree}")

    common_directory = Path(
        run_git(root, "rev-parse", "--git-common-dir")
    )

    if not common_directory.is_absolute():
        common_directory = root / common_directory

    common_directory = common_directory.resolve(strict=True)

    fingerprint = RepositoryVerifier._calculate_fingerprint(
        str(common_directory),
        revision,
        tree,
    )

    approved = RepositorySnapshot(
        repository_root=str(root.resolve()),
        git_common_directory=str(common_directory),
        revision=revision,
        tree=tree,
        fingerprint=fingerprint,
    )

    with pytest.raises(ValueError, match="symlink, submodule"):
        create_builder(tmp_path).build(approved)



def test_build_cleans_partial_snapshot_after_blob_failure(
    tmp_path,
    monkeypatch,
):
    root = create_repository(tmp_path)
    approved = verify_repository(root)
    builder = create_builder(tmp_path)

    original_run_git = builder._run_git
    blob_reads = 0

    def fail_second_blob_read(
        repository_root,
        arguments,
        *,
        max_output_bytes,
    ):
        nonlocal blob_reads

        if arguments[0] == "cat-file":
            blob_reads += 1

            if blob_reads == 2:
                raise RuntimeError("Simulated second Git blob read failure.")

        return original_run_git(
            repository_root,
            arguments,
            max_output_bytes=max_output_bytes,
        )

    monkeypatch.setattr(builder, "_run_git", fail_second_blob_read)

    with pytest.raises(
        RuntimeError,
        match="Simulated second Git blob read failure",
    ):
        builder.build(approved)

    destination_parent = tmp_path / "snapshots"

    assert blob_reads == 2
    assert list(destination_parent.iterdir()) == []


def test_build_manifest_matches_materialized_snapshot_files(tmp_path):
    root = create_repository(tmp_path)
    approved = verify_repository(root)

    result = create_builder(tmp_path).build(approved)

    manifest = result.manifest
    snapshot_directory = Path(result.snapshot_directory)

    assert manifest.repository_fingerprint == approved.fingerprint
    assert manifest.revision == approved.revision
    assert manifest.tree == approved.tree

    assert result.fingerprint == manifest.fingerprint
    assert result.file_count == len(manifest.files)
    assert result.total_size_bytes == manifest.total_size_bytes

    assert len(manifest.files) == 2

    calculated_total_size = 0

    for entry in manifest.files:
        materialized_file = snapshot_directory.joinpath(
            *entry.relative_path.split("/")
        )

        assert materialized_file.is_file()

        content = materialized_file.read_bytes()

        assert len(content) == entry.size_bytes
        assert hashlib.sha256(content).hexdigest() == (
            entry.content_sha256
        )

        assert entry.git_mode in {"100644", "100755"}

        calculated_total_size += len(content)

    assert calculated_total_size == manifest.total_size_bytes


def test_build_manifest_preserves_git_executable_mode(tmp_path):
    root = create_repository(tmp_path)

    tools_directory = root / "tools"
    tools_directory.mkdir()

    executable_file = tools_directory / "run.py"
    executable_file.write_text(
        "print('PRAMAN executable snapshot test')\n",
        encoding="utf-8",
    )

    executable_file.chmod(0o755)

    run_git(root, "add", "tools/run.py")
    run_git(root, "update-index", "--chmod=+x", "tools/run.py")
    run_git(root, "commit", "-m", "Add executable test file")

    approved = verify_repository(root)
    result = create_builder(tmp_path).build(approved)

    manifest_entries = {
        entry.relative_path: entry
        for entry in result.manifest.files
    }

    assert "tools/run.py" in manifest_entries
    assert manifest_entries["tools/run.py"].git_mode == "100755"

def test_build_rejects_git_tracked_symlink_entry(tmp_path):
    root = create_repository(tmp_path)

    # Reuse a real Git blob as the symlink's stored target.
    blob_object = run_git(root, "rev-parse", "HEAD:README.md")

    run_git(
        root,
        "update-index",
        "--add",
        "--cacheinfo",
        f"120000,{blob_object},tests/linked.py",
    )
    run_git(root, "commit", "-m", "Add tracked symlink entry")

    revision = run_git(root, "rev-parse", "HEAD")
    tree = run_git(root, "rev-parse", "HEAD^{tree}")

    common_directory = Path(
        run_git(root, "rev-parse", "--git-common-dir")
    )

    if not common_directory.is_absolute():
        common_directory = root / common_directory

    common_directory = common_directory.resolve(strict=True)

    fingerprint = RepositoryVerifier._calculate_fingerprint(
        str(common_directory),
        revision,
        tree,
    )

    approved = RepositorySnapshot(
        repository_root=str(root.resolve()),
        git_common_directory=str(common_directory),
        revision=revision,
        tree=tree,
        fingerprint=fingerprint,
    )

    with pytest.raises(ValueError, match="symlink, submodule"):
        create_builder(tmp_path).build(approved)

    # Rejection must happen before a snapshot directory is created.
    assert list((tmp_path / "snapshots").iterdir()) == []

def test_build_rejects_blob_with_invalid_git_object_digest(
    tmp_path,
    monkeypatch,
):
    root = create_repository(tmp_path)
    approved = verify_repository(root)
    builder = create_builder(tmp_path)

    original_run_git = builder._run_git

    def return_corrupted_blob(
        repository_root,
        arguments,
        *,
        max_output_bytes,
    ):
        if arguments[0] == "cat-file":
            return b"corrupted blob content"

        return original_run_git(
            repository_root,
            arguments,
            max_output_bytes=max_output_bytes,
        )

    monkeypatch.setattr(builder, "_run_git", return_corrupted_blob)

    with pytest.raises(ValueError, match="object-integrity"):
        builder.build(approved)

    # The failed build must not leave a partial snapshot behind.
    assert list((tmp_path / "snapshots").iterdir()) == []

def test_build_cleans_partial_snapshot_after_file_write_failure(
    tmp_path,
    monkeypatch,
):
    root = create_repository(tmp_path)
    approved = verify_repository(root)
    builder = create_builder(tmp_path)

    original_open = Path.open
    snapshot_writes = 0

    def fail_second_snapshot_write(path, mode="r", *args, **kwargs):
        nonlocal snapshot_writes

        if mode == "xb" and path.is_relative_to(tmp_path / "snapshots"):
            snapshot_writes += 1

            if snapshot_writes == 2:
                raise OSError("Simulated snapshot file write failure.")

        return original_open(path, mode, *args, **kwargs)

    monkeypatch.setattr(Path, "open", fail_second_snapshot_write)

    with pytest.raises(OSError, match="snapshot file write failure"):
        builder.build(approved)

    # The first file was written, but the failed build must clean it up.
    assert snapshot_writes == 2
    assert list((tmp_path / "snapshots").iterdir()) == []
