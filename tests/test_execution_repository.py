import os
import subprocess
import sys
from io import BytesIO

from pathlib import Path

import pytest

from framework.execution.repository import (
    MAX_TEST_FILE_SIZE_BYTES,
    RepositorySnapshot,
    RepositoryVerifier,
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
        "# Temporary repository\n",
        encoding="utf-8",
    )

    run_git(root, "add", ".")
    run_git(root, "commit", "-m", "Initial test commit")

    return root


def test_verify_returns_repository_snapshot(tmp_path):
    root = create_repository(tmp_path)

    snapshot = RepositoryVerifier().verify(
        root,
        test_paths=("tests/test_example.py",),
    )

    assert isinstance(snapshot, RepositorySnapshot)
    assert Path(snapshot.repository_root) == root.resolve()
    assert len(snapshot.revision) in {40, 64}
    assert len(snapshot.tree) in {40, 64}
    assert len(snapshot.fingerprint) == 64


def test_verify_is_deterministic_for_unchanged_repository(tmp_path):
    root = create_repository(tmp_path)
    verifier = RepositoryVerifier()

    first = verifier.verify(
        root,
        test_paths=("tests/test_example.py",),
    )
    second = verifier.verify(
        root,
        test_paths=("tests/test_example.py",),
    )

    assert first == second


def test_verify_accepts_nested_repository_directory(tmp_path):
    root = create_repository(tmp_path)
    nested = root / "tests"

    snapshot = RepositoryVerifier().verify(
        nested,
        test_paths=("tests/test_example.py",),
    )

    assert Path(snapshot.repository_root) == root.resolve()

def test_verify_rejects_repository_with_symlinked_parent(tmp_path):
    actual_parent = tmp_path / "actual-parent"
    actual_parent.mkdir()

    root = create_repository(actual_parent)

    redirected_parent = tmp_path / "redirected-parent"

    try:
        redirected_parent.symlink_to(
            actual_parent,
            target_is_directory=True,
        )
    except (OSError, NotImplementedError):
        pytest.skip("Directory symbolic links are unavailable.")

    with pytest.raises(PermissionError):
        RepositoryVerifier().verify(
            redirected_parent / "repository",
            test_paths=("tests/test_example.py",),
        )


@pytest.mark.parametrize(
    "change",
    [
        "modified",
        "staged",
        "deleted",
        "untracked",
    ],
)
def test_verify_rejects_dirty_working_tree(tmp_path, change):
    root = create_repository(tmp_path)
    source = root / "tests" / "test_example.py"

    if change == "modified":
        source.write_text("# modified\n", encoding="utf-8")

    elif change == "staged":
        source.write_text("# staged\n", encoding="utf-8")
        run_git(root, "add", "tests/test_example.py")

    elif change == "deleted":
        source.unlink()

    elif change == "untracked":
        (root / "tests" / "extra.py").write_text(
            "# untracked\n",
            encoding="utf-8",
        )

    with pytest.raises(PermissionError, match="not clean"):
        RepositoryVerifier().verify(
            root,
            test_paths=("tests/test_example.py",),
        )


@pytest.mark.parametrize(
    "test_paths",
    [
        (),
        ("tests/missing.py",),
        ("README.md",),
        ("tests/test_example.py", "tests/missing.py"),
    ],
)

def test_verify_rejects_invalid_or_untracked_test_selection(
    tmp_path,
    test_paths,
):
    root = create_repository(tmp_path)

    with pytest.raises((ValueError, PermissionError)):
        RepositoryVerifier().verify(
            root,
            test_paths=test_paths,
        )


@pytest.mark.parametrize(
    "test_paths",
    [
        ["tests/test_example.py"],
        ("tests/../README.md",),
        ("tests\\test_example.py",),
        ("tests/test_example.py", "tests/test_example.py"),
        ("tests/z.py", "tests/a.py"),
        ("tests/test_example.txt",),
    ],
)
def test_verify_rejects_invalid_test_path_contract(
    tmp_path,
    test_paths,
):
    root = create_repository(tmp_path)

    with pytest.raises((TypeError, ValueError)):
        RepositoryVerifier().verify(
            root,
            test_paths=test_paths,
        )


def test_reverify_accepts_unchanged_snapshot(tmp_path):
    root = create_repository(tmp_path)
    verifier = RepositoryVerifier()

    snapshot = verifier.verify(
        root,
        test_paths=("tests/test_example.py",),
    )

    assert verifier.reverify(
        snapshot,
        test_paths=("tests/test_example.py",),
    ) == snapshot


def test_reverify_rejects_changed_commit(tmp_path):
    root = create_repository(tmp_path)
    verifier = RepositoryVerifier()

    snapshot = verifier.verify(
        root,
        test_paths=("tests/test_example.py",),
    )

    (root / "README.md").write_text(
        "# Changed repository\n",
        encoding="utf-8",
    )
    run_git(root, "add", "README.md")
    run_git(root, "commit", "-m", "Second commit")

    with pytest.raises(PermissionError, match="changed"):
        verifier.reverify(
            snapshot,
            test_paths=("tests/test_example.py",),
        )


def test_reverify_rejects_changed_working_tree(tmp_path):
    root = create_repository(tmp_path)
    verifier = RepositoryVerifier()

    snapshot = verifier.verify(
        root,
        test_paths=("tests/test_example.py",),
    )

    (root / "README.md").write_text(
        "# Local modification\n",
        encoding="utf-8",
    )

    with pytest.raises(PermissionError, match="not clean"):
        verifier.reverify(
            snapshot,
            test_paths=("tests/test_example.py",),
        )


@pytest.mark.parametrize(
    "directory",
    [
        None,
        123,
        "",
        "   ",
        "\x00",
    ],
)
def test_verify_rejects_invalid_directory(tmp_path, directory):
    with pytest.raises((TypeError, ValueError)):
        RepositoryVerifier().verify(
            directory,
            test_paths=("tests/test_example.py",),
        )


def test_verify_rejects_non_repository_directory(tmp_path):
    root = tmp_path / "not-a-repository"
    root.mkdir()

    with pytest.raises(RuntimeError, match="Git repository verification"):
        RepositoryVerifier().verify(
            root,
            test_paths=("tests/test_example.py",),
        )


def test_verify_rejects_file_as_directory(tmp_path):
    file_path = tmp_path / "file.txt"
    file_path.write_text("not a directory", encoding="utf-8")

    with pytest.raises(ValueError, match="directory"):
        RepositoryVerifier().verify(
            file_path,
            test_paths=("tests/test_example.py",),
        )


def test_verifier_rejects_invalid_timeout():
    with pytest.raises(ValueError):
        RepositoryVerifier(timeout_seconds=0)

    with pytest.raises(ValueError):
        RepositoryVerifier(timeout_seconds=True)


def test_verifier_rejects_invalid_path_limit():
    with pytest.raises(ValueError):
        RepositoryVerifier(max_test_paths=0)

    with pytest.raises(ValueError):
        RepositoryVerifier(max_test_paths=True)


def test_reverify_rejects_wrong_snapshot_type(tmp_path):
    root = create_repository(tmp_path)

    with pytest.raises(TypeError, match="snapshot"):
        RepositoryVerifier().reverify(
            object(),
            test_paths=("tests/test_example.py",),
        )


def test_verify_rejects_repository_without_commit(tmp_path):
    root = tmp_path / "empty-repository"
    root.mkdir()

    run_git(root, "init")

    with pytest.raises(RuntimeError):
        RepositoryVerifier().verify(
            root,
            test_paths=("tests/test_example.py",),
        )


def test_verify_rejects_git_tracked_symlink(tmp_path):
    root = create_repository(tmp_path)

    target = root / "tests" / "test_example.py"
    link = root / "tests" / "test_link.py"

    try:
        link.symlink_to(target.name)
    except (OSError, NotImplementedError):
        pytest.skip("Symbolic link creation is unavailable.")

    run_git(root, "add", "tests/test_link.py")
    run_git(root, "commit", "-m", "Add symbolic link")

    with pytest.raises(PermissionError, match="regular tracked Git file"):
        RepositoryVerifier().verify(
            root,
            test_paths=("tests/test_link.py",),
        )


def test_verify_rejects_git_timeout(tmp_path, monkeypatch):
    root = create_repository(tmp_path)

    class TimedOutProcess:
        def __init__(self):
            self.stdout = BytesIO()
            self.returncode = None

        def wait(self, timeout=None):
            if timeout is not None:
                raise subprocess.TimeoutExpired(
                    cmd="git",
                    timeout=timeout,
                )

            self.returncode = -9
            return self.returncode

        def kill(self):
            self.returncode = -9

        def poll(self):
            return self.returncode

    process = TimedOutProcess()

    monkeypatch.setattr(
        "framework.execution.repository.subprocess.Popen",
        lambda *args, **kwargs: process,
    )

    with pytest.raises(RuntimeError, match="timeout"):
        RepositoryVerifier().verify(
            root,
            test_paths=("tests/test_example.py",),
        )


def test_run_git_terminates_real_process_on_output_overflow(
    tmp_path,
    monkeypatch,
):
    real_popen = subprocess.Popen

    code = (
        "import sys, time; "
        "sys.stdout.write('x' * 11); "
        "sys.stdout.flush(); "
        "time.sleep(30)"
    )

    def python_process(*args, **kwargs):
        return real_popen(
            [sys.executable, "-c", code],
            **kwargs,
        )

    monkeypatch.setattr(
        "framework.execution.repository.subprocess.Popen",
        python_process,
    )

    with pytest.raises(RuntimeError, match="output limit"):
        RepositoryVerifier(timeout_seconds=10)._run_git(
            tmp_path,
            ("ignored",),
            max_output_bytes=10,
        )

@pytest.mark.parametrize(
    "field,value",
    [
        ("repository_root", ""),
        ("git_common_directory", ""),
        ("revision", "invalid"),
        ("tree", "invalid"),
        ("fingerprint", "invalid"),
    ],
)
def test_repository_snapshot_rejects_invalid_fields(field, value):
    values = {
        "repository_root": "C:/repository",
        "git_common_directory": "C:/repository/.git",
        "revision": "a" * 40,
        "tree": "b" * 40,
        "fingerprint": "c" * 64,
    }
    values[field] = value

    with pytest.raises((TypeError, ValueError)):
        RepositorySnapshot(**values)


def test_repository_snapshot_rejects_non_string_fields():
    values = {
        "repository_root": "C:/repository",
        "git_common_directory": "C:/repository/.git",
        "revision": "a" * 40,
        "tree": "b" * 40,
        "fingerprint": "c" * 64,
    }
    values["revision"] = 123

    with pytest.raises(TypeError):
        RepositorySnapshot(**values)


def test_verify_rejects_test_path_limit_exceeded(tmp_path):
    root = create_repository(tmp_path)

    verifier = RepositoryVerifier(max_test_paths=1)

    with pytest.raises(ValueError, match="count"):
        verifier.verify(
            root,
            test_paths=(
                "tests/a.py",
                "tests/b.py",
            ),
        )


def test_verify_ignores_inherited_git_repository_environment(
    tmp_path,
    monkeypatch,
):
    root = create_repository(tmp_path)
    unrelated_repository = tmp_path / "unrelated.git"

    run_git(tmp_path, "init", "--bare", str(unrelated_repository))

    monkeypatch.setenv("GIT_DIR", str(unrelated_repository))
    monkeypatch.setenv("GIT_WORK_TREE", str(unrelated_repository))
    monkeypatch.setenv(
        "GIT_INDEX_FILE",
        str(tmp_path / "external-index"),
    )
    monkeypatch.setenv(
        "GIT_OBJECT_DIRECTORY",
        str(unrelated_repository / "objects"),
    )

    snapshot = RepositoryVerifier().verify(
        root,
        test_paths=("tests/test_example.py",),
    )

    assert Path(snapshot.repository_root) == root.resolve()


def test_verify_rejects_missing_working_tree_test_file(tmp_path):
    root = create_repository(tmp_path)

    run_git(
        root,
        "update-index",
        "--skip-worktree",
        "tests/test_example.py",
    )

    test_file = root / "tests" / "test_example.py"
    test_file.unlink()

    with pytest.raises(PermissionError, match="unavailable"):
        RepositoryVerifier().verify(
            root,
            test_paths=("tests/test_example.py",),
        )

def test_git_commands_disable_filesystem_monitor(
    tmp_path,
    monkeypatch,
):
    root = create_repository(tmp_path)

    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "core.fsmonitor")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "malicious-command")

    snapshot = RepositoryVerifier().verify(
        root,
        test_paths=("tests/test_example.py",),
    )

    assert Path(snapshot.repository_root) == root.resolve()

def test_git_commands_isolate_global_and_system_configuration(
    tmp_path,
    monkeypatch,
):
    root = create_repository(tmp_path)

    trace_variables = (
        "GIT_TRACE",
        "GIT_TRACE_SETUP",
        "GIT_TRACE_PACKET",
        "GIT_TRACE_PACK_ACCESS",
        "GIT_TRACE_PERFORMANCE",
        "GIT_TRACE_CURL",
        "GIT_TRACE_CURL_NO_DATA",
        "GIT_TRACE2",
        "GIT_TRACE2_EVENT",
        "GIT_TRACE2_PERF",
        "GIT_REPLACE_REF_BASE",
        "GIT_ATTR_SOURCE",
    )

    for variable in trace_variables:
        monkeypatch.setenv(
            variable,
            str(tmp_path / f"{variable.lower()}.log"),
        )

    monkeypatch.setenv(
        "GIT_CONFIG_GLOBAL",
        str(tmp_path / "malicious-global-config"),
    )
    monkeypatch.setenv(
        "GIT_CONFIG_SYSTEM",
        str(tmp_path / "malicious-system-config"),
    )
    monkeypatch.delenv("GIT_CONFIG_NOSYSTEM", raising=False)
    monkeypatch.delenv("GIT_ATTR_NOSYSTEM", raising=False)

    original_popen = subprocess.Popen
    captured_environments = []

    def recording_popen(*args, **kwargs):
        captured_environments.append(kwargs["env"].copy())
        return original_popen(*args, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", recording_popen)

    snapshot = RepositoryVerifier().verify(
        root,
        test_paths=("tests/test_example.py",),
    )

    assert Path(snapshot.repository_root) == root.resolve()
    assert captured_environments

    for environment in captured_environments:
        assert environment["GIT_CONFIG_NOSYSTEM"] == "1"
        assert environment["GIT_CONFIG_GLOBAL"] == os.devnull
        assert environment["GIT_ATTR_NOSYSTEM"] == "1"
        assert "GIT_CONFIG_SYSTEM" not in environment

        for variable in trace_variables:
            assert variable not in environment

def test_git_commands_override_repository_filesystem_monitor(
    tmp_path,
):
    root = create_repository(tmp_path)

    run_git(
        root,
        "config",
        "core.fsmonitor",
        "malicious-command",
    )

    snapshot = RepositoryVerifier().verify(
        root,
        test_paths=("tests/test_example.py",),
    )

    assert Path(snapshot.repository_root) == root.resolve()

def test_verify_rejects_assume_unchanged_test_file(
    tmp_path,
):
    root = create_repository(tmp_path)

    test_file = root / "tests" / "test_example.py"

    run_git(
        root,
        "update-index",
        "--assume-unchanged",
        "tests/test_example.py",
    )

    test_file.write_text(
        test_file.read_text(encoding="utf-8")
        + "\n# Modified after Git index flag was set.\n",
        encoding="utf-8",
    )

    with pytest.raises(PermissionError, match="index"):
        RepositoryVerifier().verify(
            root,
            test_paths=("tests/test_example.py",),
        )

def test_verify_rejects_assume_unchanged_even_without_file_changes(
    tmp_path,
):
    root = create_repository(tmp_path)

    run_git(
        root,
        "update-index",
        "--assume-unchanged",
        "tests/test_example.py",
    )

    with pytest.raises(PermissionError, match="index flags"):
        RepositoryVerifier().verify(
            root,
            test_paths=("tests/test_example.py",),
        )

def test_verify_rejects_skip_worktree_even_without_file_changes(
    tmp_path,
):
    root = create_repository(tmp_path)

    run_git(
        root,
        "update-index",
        "--skip-worktree",
        "tests/test_example.py",
    )

    with pytest.raises(PermissionError, match="index flags"):
        RepositoryVerifier().verify(
            root,
            test_paths=("tests/test_example.py",),
        )

def test_validate_working_tree_content_accepts_approved_blob(
    tmp_path,
):
    root = create_repository(tmp_path)
    object_hash = run_git(
        root,
        "rev-parse",
        "HEAD:tests/test_example.py",
    )

    RepositoryVerifier()._validate_working_tree_content(
        root,
        "tests/test_example.py",
        object_hash,
    )


def test_validate_working_tree_content_accepts_windows_line_endings(
    tmp_path,
):
    root = create_repository(tmp_path)
    object_hash = run_git(
        root,
        "rev-parse",
        "HEAD:tests/test_example.py",
    )

    test_file = root / "tests" / "test_example.py"
    test_file.write_bytes(
        b"def test_example():\r\n    assert True\r\n"
    )

    RepositoryVerifier()._validate_working_tree_content(
        root,
        "tests/test_example.py",
        object_hash,
    )

def test_validate_working_tree_content_rejects_modified_file(
    tmp_path,
):
    root = create_repository(tmp_path)
    object_hash = run_git(
        root,
        "rev-parse",
        "HEAD:tests/test_example.py",
    )

    run_git(
        root,
        "update-index",
        "--assume-unchanged",
        "tests/test_example.py",
    )

    test_file = root / "tests" / "test_example.py"
    test_file.write_text(
        "def test_example():\n    assert False\n",
        encoding="utf-8",
    )

    with pytest.raises(PermissionError, match="approved Git blob"):
        RepositoryVerifier()._validate_working_tree_content(
            root,
            "tests/test_example.py",
            object_hash,
        )


@pytest.mark.parametrize(
    "attribute",
    [
        "filter=custom-filter",
        "working-tree-encoding=UTF-16",
        "ident",
    ],
)
def test_validate_working_tree_content_rejects_unsupported_attributes(
    tmp_path,
    attribute,
):
    root = create_repository(tmp_path)

    (root / ".gitattributes").write_text(
        f"tests/test_example.py {attribute}\n",
        encoding="utf-8",
    )

    run_git(root, "add", ".gitattributes")
    run_git(root, "commit", "-m", "Add unsupported test attributes")

    object_hash = run_git(
        root,
        "rev-parse",
        "HEAD:tests/test_example.py",
    )

    with pytest.raises(
        PermissionError,
        match="unsupported Git content attributes",
    ):
        RepositoryVerifier()._validate_working_tree_content(
            root,
            "tests/test_example.py",
            object_hash,
        )

def test_validate_working_tree_content_accepts_file_at_size_limit(
    tmp_path,
):
    root = create_repository(tmp_path)
    test_file = root / "tests" / "test_example.py"

    content = b"x" * MAX_TEST_FILE_SIZE_BYTES
    test_file.write_bytes(content)

    object_hash = run_git(
        root,
        "hash-object",
        "-w",
        "tests/test_example.py",
    )

    RepositoryVerifier()._validate_working_tree_content(
        root,
        "tests/test_example.py",
        object_hash,
    )


def test_validate_working_tree_content_rejects_file_over_size_limit(
    tmp_path,
):
    root = create_repository(tmp_path)
    test_file = root / "tests" / "test_example.py"

    content = b"x" * (MAX_TEST_FILE_SIZE_BYTES + 1)
    test_file.write_bytes(content)

    object_hash = run_git(
        root,
        "hash-object",
        "-w",
        "tests/test_example.py",
    )

    with pytest.raises(PermissionError, match="size limit"):
        RepositoryVerifier()._validate_working_tree_content(
            root,
            "tests/test_example.py",
            object_hash,
        )