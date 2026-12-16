
from __future__ import annotations

import os
import shutil
import selectors
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from framework.execution.worker.host_inspector import (
    HostRuntimeInspectionError,
    LinuxHostGVisorRuntimeInspector,
)


def make_inspector(**kwargs):
    return LinuxHostGVisorRuntimeInspector(**kwargs)


class TestInspectorConfiguration:
    @pytest.mark.parametrize(
        "timeout_seconds",
        [0, -1, 30.1, float("inf"), float("nan")],
    )
    def test_rejects_invalid_timeout_values(self, timeout_seconds):
        with pytest.raises(ValueError):
            make_inspector(timeout_seconds=timeout_seconds)

    @pytest.mark.parametrize(
        "timeout_seconds",
        ["5", None, True, object()],
    )
    def test_rejects_non_numeric_timeout_values(self, timeout_seconds):
        with pytest.raises(TypeError):
            make_inspector(timeout_seconds=timeout_seconds)

    @pytest.mark.parametrize(
        "max_output_bytes",
        [127, 16385, 0, -1],
    )
    def test_rejects_invalid_output_limits(self, max_output_bytes):
        with pytest.raises(ValueError):
            make_inspector(max_output_bytes=max_output_bytes)

    @pytest.mark.parametrize(
        "max_output_bytes",
        [True, 128.0, "4096", None],
    )
    def test_rejects_non_integer_output_limits(self, max_output_bytes):
        with pytest.raises(TypeError):
            make_inspector(max_output_bytes=max_output_bytes)

    def test_accepts_boundary_configuration(self):
        inspector = make_inspector(
            timeout_seconds=30,
            max_output_bytes=16384,
        )

        assert inspector._timeout_seconds == 30.0
        assert inspector._max_output_bytes == 16384


class TestRuntimePathValidation:
    @pytest.mark.parametrize(
        "runtime_path",
        [
            "",
            "usr/bin/runsc",
            "//usr/bin/runsc",
            "/usr//bin/runsc",
            "/usr/./bin/runsc",
            "/usr/../bin/runsc",
            "/usr/bin/",
            "/usr/bin/runsc/",
            "/usr/bin/runsc\x00",
            "/usr\\bin\\runsc",
            "/usr/bin/run sc",
            "/usr/bin/runsc;command",
            "/" + ("a" * 4097),
            None,
            123,
            True,
        ],
    )
    def test_rejects_invalid_runtime_paths(self, runtime_path):
        with pytest.raises(HostRuntimeInspectionError):
            LinuxHostGVisorRuntimeInspector._validate_runtime_path(
                runtime_path
            )

    @pytest.mark.parametrize(
        "runtime_path",
        [
            "/usr/bin/runsc",
            "/usr/local/bin/runsc",
            "/opt/gvisor/runsc-1.2.3",
        ],
    )
    def test_accepts_valid_absolute_runtime_paths(self, runtime_path):
        LinuxHostGVisorRuntimeInspector._validate_runtime_path(
            runtime_path
        )


class TestDaemonIdentityValidation:
    @pytest.mark.parametrize(
        "daemon_id",
        [
            "",
            " ",
            "-invalid",
            "invalid/id",
            "invalid id",
            "x" * 129,
            None,
            123,
            True,
        ],
    )
    def test_rejects_invalid_daemon_identity(
        self,
        monkeypatch,
        daemon_id,
    ):
        monkeypatch.setattr(
            "framework.execution.worker.host_inspector.sys.platform",
            "linux",
        )

        with pytest.raises(
            HostRuntimeInspectionError,
            match="Docker daemon identity is invalid",
        ):
            make_inspector().inspect(
                daemon_id,
                "/usr/bin/runsc",
            )


class TestPlatformRestrictions:
    def test_rejects_non_linux_platform(self, monkeypatch):
        monkeypatch.setattr(
            "framework.execution.worker.host_inspector.sys.platform",
            "win32",
        )

        with pytest.raises(
            HostRuntimeInspectionError,
            match="requires Linux",
        ):
            make_inspector().inspect(
                "docker-daemon-123",
                "/usr/bin/runsc",
            )


class TestDirectorySecurity:
    @staticmethod
    def directory_metadata(*, mode=0o755, uid=1000):
        return SimpleNamespace(
            st_mode=stat.S_IFDIR | mode,
            st_uid=uid,
        )

    def test_accepts_trusted_directory(self, monkeypatch):
        monkeypatch.setattr(
            "framework.execution.worker.host_inspector.os.geteuid",
            lambda: 1000,
            raising=False,
        )

        LinuxHostGVisorRuntimeInspector._validate_directory(
            self.directory_metadata()
        )

    @pytest.mark.parametrize(
        "mode",
        [
            0o777,
            0o775,
            0o757,
            0o755 | 0o020,
        ],
    )
    def test_rejects_group_or_world_writable_directory(
        self,
        monkeypatch,
        mode,
    ):
        monkeypatch.setattr(
            "framework.execution.worker.host_inspector.os.geteuid",
            lambda: 1000,
            raising=False,
        )

        with pytest.raises(
            HostRuntimeInspectionError,
            match="unsafe writable directory",
        ):
            LinuxHostGVisorRuntimeInspector._validate_directory(
                self.directory_metadata(mode=mode)
            )

    def test_rejects_non_directory_component(self, monkeypatch):
        monkeypatch.setattr(
            "framework.execution.worker.host_inspector.os.geteuid",
            lambda: 1000,
            raising=False,
        )

        metadata = SimpleNamespace(
            st_mode=stat.S_IFREG | 0o755,
            st_uid=1000,
        )

        with pytest.raises(
            HostRuntimeInspectionError,
            match="non-directory",
        ):
            LinuxHostGVisorRuntimeInspector._validate_directory(
                metadata
            )

    def test_rejects_untrusted_directory_owner(self, monkeypatch):
        monkeypatch.setattr(
            "framework.execution.worker.host_inspector.os.geteuid",
            lambda: 1000,
            raising=False,
        )

        with pytest.raises(
            HostRuntimeInspectionError,
            match="untrusted directory owner",
        ):
            LinuxHostGVisorRuntimeInspector._validate_directory(
                self.directory_metadata(uid=2000)
            )

@pytest.fixture
def compiled_runsc_helper():
    """Build a small ELF executable in a trusted home directory."""

    if sys.platform != "linux":
        pytest.skip("ELF execution tests require Linux.")

    compiler = shutil.which("cc")

    if compiler is None:
        pytest.skip("A C compiler is not available.")

    home = Path.home()
    directory = Path(
        tempfile.mkdtemp(
            prefix="praman-host-inspector-",
            dir=home,
        )
    )

    try:
        source = directory / "runsc_helper.c"
        executable = directory / "runsc-helper"

        source.write_text(
            """
#include <stdio.h>

int main(void) {
    puts("runsc version test-1.2.3");
    return 0;
}
""",
            encoding="utf-8",
        )

        result = subprocess.run(
            [
                compiler,
                str(source),
                "-o",
                str(executable),
            ],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )

        if result.returncode != 0:
            pytest.skip(
                "The available C compiler could not build "
                "the test executable."
            )

        executable.chmod(0o555)

        yield executable

    finally:
        shutil.rmtree(directory, ignore_errors=True)

@pytest.fixture
def compiled_runsc_descendant_helper():
    """Build an ELF helper whose child keeps stdout open after parent exit."""

    if sys.platform != "linux":
        pytest.skip("Process-group tests require Linux.")

    compiler = shutil.which("cc")

    if compiler is None:
        pytest.skip("A C compiler is not available.")

    directory = Path(
        tempfile.mkdtemp(
            prefix="praman-host-inspector-child-",
            dir=Path.home(),
        )
    )

    try:
        source = directory / "runsc_descendant_helper.c"
        executable = directory / "runsc-descendant-helper"
        marker = directory / "child-survived.marker"

        source.write_text(
            f"""
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

int main(void) {{
    pid_t child = fork();

    if (child < 0) {{
        return 1;
    }}

    if (child == 0) {{
        close(STDOUT_FILENO);
        sleep(2);

        FILE *file = fopen("{marker}", "w");

        if (file != NULL) {{
            fputs("survived", file);
            fclose(file);
        }}

        _exit(0);
    }}

    puts("runsc version test-1.2.3");
    return 0;
}}
""",
            encoding="utf-8",
        )

        result = subprocess.run(
            [
                compiler,
                str(source),
                "-o",
                str(executable),
            ],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )

        if result.returncode != 0:
            pytest.skip(
                "The available C compiler could not build "
                "the descendant test executable."
            )

        executable.chmod(0o555)

        yield executable

    finally:
        shutil.rmtree(directory, ignore_errors=True)


@pytest.mark.skipif(
    sys.platform != "linux",
    reason="Linux filesystem operations are required.",
)
class TestLinuxExecutableInspection:
    def test_opens_and_validates_real_elf_executable(
        self,
        compiled_runsc_helper,
    ):
        executable_fd = (
            LinuxHostGVisorRuntimeInspector
            ._open_verified_executable(
                str(compiled_runsc_helper)
            )
        )

        try:
            metadata = os.fstat(executable_fd)

            assert stat.S_ISREG(metadata.st_mode)
            assert metadata.st_mode & 0o111
            assert os.pread(executable_fd, 4, 0) == b"\x7fELF"

        finally:
            os.close(executable_fd)

    def test_executes_the_opened_executable_descriptor(
        self,
        compiled_runsc_helper,
    ):
        inspector = make_inspector(timeout_seconds=5)

        result = inspector.inspect(
            "docker-daemon-123",
            str(compiled_runsc_helper),
        )

        assert result.docker_daemon_id == "docker-daemon-123"
        assert result.runtime_path == str(compiled_runsc_helper)
        assert result.gvisor_version == "test-1.2.3"

    def test_terminates_descendant_after_parent_exits(
        self,
        compiled_runsc_descendant_helper,
    ):
        inspector = make_inspector(timeout_seconds=5)

        result = inspector.inspect(
            "docker-daemon-123",
            str(compiled_runsc_descendant_helper),
        )

        assert result.gvisor_version == "test-1.2.3"

        marker = (
            compiled_runsc_descendant_helper.parent
            / "child-survived.marker"
        )

        time.sleep(2.5)

        assert not marker.exists(), (
            "The descendant survived process-group cleanup."
        )

    def test_terminates_descendant_when_inspection_is_interrupted(
        self,
        compiled_runsc_descendant_helper,
        monkeypatch,
    ):
        inspector = make_inspector(timeout_seconds=5)

        real_selector = selectors.DefaultSelector

        class InterruptingSelector(real_selector):
            def select(self, timeout=None):
                time.sleep(0.1)
                raise KeyboardInterrupt("test interruption")

        monkeypatch.setattr(
            "framework.execution.worker.host_inspector.selectors.DefaultSelector",
            InterruptingSelector,
        )

        with pytest.raises(
            KeyboardInterrupt,
            match="test interruption",
        ):
            inspector.inspect(
                "docker-daemon-123",
                str(compiled_runsc_descendant_helper),
            )

        marker = (
            compiled_runsc_descendant_helper.parent
            / "child-survived.marker"
        )

        time.sleep(2.5)

        assert not marker.exists(), (
            "The descendant survived process-group cleanup after interruption."
        )

    def test_rejects_symlink_executable(
        self,
        compiled_runsc_helper,
    ):
        link_path = compiled_runsc_helper.parent / "runsc-link"
        link_path.symlink_to(compiled_runsc_helper)

        with pytest.raises(
            HostRuntimeInspectionError,
            match="could not be opened safely",
        ):
            LinuxHostGVisorRuntimeInspector._open_verified_executable(
                str(link_path)
            )

    def test_rejects_non_elf_executable(self):
        directory = Path(
            tempfile.mkdtemp(
                prefix="praman-host-inspector-text-",
                dir=Path.home(),
            )
        )

        try:
            executable = directory / "not-elf"
            executable.write_text(
                "not an ELF executable\n",
                encoding="utf-8",
            )
            executable.chmod(0o555)

            with pytest.raises(
                HostRuntimeInspectionError,
                match="not a valid ELF",
            ):
                LinuxHostGVisorRuntimeInspector._open_verified_executable(
                    str(executable)
                )

        finally:
            shutil.rmtree(directory, ignore_errors=True)

    def test_rejects_fifo_without_blocking(self):
        directory = Path(
            tempfile.mkdtemp(
                prefix="praman-host-inspector-fifo-",
                dir=Path.home(),
            )
        )

        try:
            fifo = directory / "runsc-fifo"
            os.mkfifo(fifo, 0o700)

            with pytest.raises(
                HostRuntimeInspectionError,
                match="not a regular file",
            ):
                LinuxHostGVisorRuntimeInspector._open_verified_executable(
                    str(fifo)
                )

        finally:
            shutil.rmtree(directory, ignore_errors=True)

    def test_rejects_group_or_world_writable_executable(
        self,
        compiled_runsc_helper,
    ):
        compiled_runsc_helper.chmod(0o775)

        with pytest.raises(
            HostRuntimeInspectionError,
            match="unsafe write permissions",
        ):
            LinuxHostGVisorRuntimeInspector._open_verified_executable(
                str(compiled_runsc_helper)
            )

    @pytest.mark.parametrize(
        "privilege_bit",
        [stat.S_ISUID, stat.S_ISGID],
        ids=["setuid", "setgid"],
    )
    def test_rejects_privilege_transition_bits(
        self,
        compiled_runsc_helper,
        privilege_bit,
    ):
        compiled_runsc_helper.chmod(0o555 | privilege_bit)

        with pytest.raises(
            HostRuntimeInspectionError,
            match="unsafe privilege bits",
        ):
            LinuxHostGVisorRuntimeInspector._open_verified_executable(
                str(compiled_runsc_helper)
            )

    def test_rejects_owner_writable_executable(
        self,
        compiled_runsc_helper,
    ):
        compiled_runsc_helper.chmod(0o755)

        with pytest.raises(
            HostRuntimeInspectionError,
            match="unsafe write permissions",
        ):
            LinuxHostGVisorRuntimeInspector._open_verified_executable(
                str(compiled_runsc_helper)
            )