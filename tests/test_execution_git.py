import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from framework.execution._git import (
    MAX_GIT_COMMAND_OUTPUT_BYTES,
    MAX_GIT_TIMEOUT_SECONDS,
    run_git_command,
)


def test_run_git_command_returns_git_output(tmp_path):
    output = run_git_command(
        tmp_path,
        ("--version",),
    )

    assert isinstance(output, bytes)
    assert output
    assert b"git version" in output.lower()


@pytest.mark.parametrize(
    "timeout_seconds",
    (
        0,
        -1,
        MAX_GIT_TIMEOUT_SECONDS + 1,
        True,
        1.0,
    ),
)
def test_run_git_command_rejects_invalid_timeout(timeout_seconds, tmp_path):
    with pytest.raises(ValueError, match="timeout"):
        run_git_command(
            tmp_path,
            ("--version",),
            timeout_seconds=timeout_seconds,
        )


@pytest.mark.parametrize(
    "max_output_bytes",
    (
        0,
        -1,
        MAX_GIT_COMMAND_OUTPUT_BYTES + 1,
        True,
        1.0,
    ),
)
def test_run_git_command_rejects_invalid_output_limit(
    max_output_bytes,
    tmp_path,
):
    with pytest.raises(ValueError, match="output limit"):
        run_git_command(
            tmp_path,
            ("--version",),
            max_output_bytes=max_output_bytes,
        )


def test_run_git_command_rejects_invalid_directory():
    with pytest.raises(TypeError, match="directory"):
        run_git_command(
            "not-a-path",
            ("--version",),
        )


@pytest.mark.parametrize(
    "arguments",
    (
        ["--version"],
        "--version",
    ),
)
def test_run_git_command_rejects_non_tuple_arguments(
    arguments,
    tmp_path,
):
    with pytest.raises(TypeError, match="tuple"):
        run_git_command(
            tmp_path,
            arguments,
        )


def test_run_git_command_rejects_non_string_arguments(tmp_path):
    with pytest.raises(TypeError, match="string"):
        run_git_command(
            tmp_path,
            ("--version", 123),
        )


def test_run_git_command_terminates_process_on_timeout(
    tmp_path,
    monkeypatch,
):
    class FakeStdout:
        def read1(self, size):
            return b""

        def close(self):
            pass

    class FakeProcess:
        def __init__(self):
            self.stdout = FakeStdout()
            self.returncode = None
            self.killed = False

        def wait(self, timeout=None):
            if timeout is not None:
                raise subprocess.TimeoutExpired(
                    cmd="git",
                    timeout=timeout,
                )

            self.returncode = -9
            return self.returncode

        def kill(self):
            self.killed = True
            self.returncode = -9

        def poll(self):
            return self.returncode

    process = FakeProcess()

    def fake_popen(*args, **kwargs):
        return process

    monkeypatch.setattr(
        subprocess,
        "Popen",
        fake_popen,
    )

    with pytest.raises(RuntimeError, match="timeout"):
        run_git_command(
            tmp_path,
            ("--version",),
            timeout_seconds=1,
        )

    assert process.killed is True
    assert process.returncode == -9


def test_run_git_command_terminates_process_on_output_overflow(
    tmp_path,
    monkeypatch,
):
    real_popen = subprocess.Popen

    code = (
        "import sys, time; "
        "sys.stdout.write('x' * 100000); "
        "sys.stdout.flush(); "
        "time.sleep(30)"
    )

    def fake_popen(command, **kwargs):
        return real_popen(
            [
                sys.executable,
                "-c",
                code,
            ],
            **kwargs,
        )

    monkeypatch.setattr(
        subprocess,
        "Popen",
        fake_popen,
    )

    with pytest.raises(RuntimeError, match="output limit"):
        run_git_command(
            tmp_path,
            ("--version",),
            timeout_seconds=10,
            max_output_bytes=1024,
        )


def test_run_git_command_terminates_process_on_reader_error(
    tmp_path,
    monkeypatch,
):
    class FakeStdout:
        def read1(self, size):
            raise OSError("Simulated output reader failure")

        def close(self):
            pass

    class FakeProcess:
        def __init__(self):
            self.stdout = FakeStdout()
            self.returncode = None
            self.killed = False
            self.terminated = threading.Event()

        def wait(self, timeout=None):
            if not self.terminated.wait(timeout):
                raise subprocess.TimeoutExpired(
                    cmd="git",
                    timeout=timeout,
                )

            return self.returncode

        def kill(self):
            self.killed = True
            self.returncode = -9
            self.terminated.set()

        def poll(self):
            return self.returncode

    process = FakeProcess()

    def fake_popen(*args, **kwargs):
        return process

    monkeypatch.setattr(
        subprocess,
        "Popen",
        fake_popen,
    )

    with pytest.raises(
        RuntimeError,
        match="Git output could not be read",
    ):
        run_git_command(
            tmp_path,
            ("--version",),
            timeout_seconds=2,
        )

    assert process.killed is True
    assert process.returncode == -9
    assert process.terminated.is_set()


def test_run_git_command_sanitizes_git_environment(
    tmp_path,
    monkeypatch,
):
    captured = {}

    class FakeStdout:
        def __init__(self):
            self.data = b"git version test"

        def read1(self, size):
            data = self.data
            self.data = b""
            return data

        def close(self):
            pass

    class FakeProcess:
        def __init__(self):
            self.stdout = FakeStdout()
            self.returncode = 0

        def wait(self, timeout=None):
            return self.returncode

        def poll(self):
            return self.returncode

        def kill(self):
            self.returncode = -9

    process = FakeProcess()

    def fake_popen(command, **kwargs):
        captured["command"] = command
        captured["environment"] = kwargs["env"]
        captured["shell"] = kwargs["shell"]
        return process

    inherited_variables = {
        "GIT_DIR": "malicious-dir",
        "GIT_WORK_TREE": "malicious-worktree",
        "GIT_INDEX_FILE": "malicious-index",
        "GIT_OBJECT_DIRECTORY": "malicious-objects",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES": "malicious-alternates",
        "GIT_COMMON_DIR": "malicious-common",
        "GIT_NAMESPACE": "malicious-namespace",
        "GIT_CONFIG": "malicious-config",
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_PARAMETERS": "malicious-parameters",
        "GIT_CONFIG_SYSTEM": "malicious-system-config",
        "GIT_CONFIG_GLOBAL": "malicious-global-config",
        "GIT_CONFIG_NOSYSTEM": "0",
        "GIT_ATTR_NOSYSTEM": "0",
        "GIT_REPLACE_REF_BASE": "malicious-replace-refs",
        "GIT_ATTR_SOURCE": "malicious-attr-source",
        "GIT_TRACE": "1",
        "GIT_TRACE2_EVENT": "malicious-trace-file",
    }

    for name, value in inherited_variables.items():
        monkeypatch.setenv(name, value)

    monkeypatch.setattr(
        subprocess,
        "Popen",
        fake_popen,
    )

    output = run_git_command(
        tmp_path,
        ("--version",),
    )

    environment = captured["environment"]
    command = captured["command"]

    assert output == b"git version test"
    assert captured["shell"] is False

    for name in inherited_variables:
        assert name not in environment or name in {
            "GIT_CONFIG_NOSYSTEM",
            "GIT_CONFIG_GLOBAL",
            "GIT_ATTR_NOSYSTEM",
        }

    assert environment["GIT_CONFIG_NOSYSTEM"] == "1"
    assert environment["GIT_CONFIG_GLOBAL"] == os.devnull
    assert environment["GIT_ATTR_NOSYSTEM"] == "1"
    assert environment["GIT_NO_REPLACE_OBJECTS"] == "1"
    assert environment["GIT_OPTIONAL_LOCKS"] == "0"

    assert "core.fsmonitor=false" in command
    assert "core.untrackedCache=false" in command
