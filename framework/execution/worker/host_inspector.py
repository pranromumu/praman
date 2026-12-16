
"""Trusted Linux host-side gVisor executable inspection.

This module inspects the exact runsc executable path supplied by the
Docker adapter. It opens the executable without following symlinks,
validates the opened file, and executes that same file descriptor.

This verifies executable identity and reported version within the
trusted local Linux host. It does not authenticate a remote Docker
daemon, verify gVisor sidecar binaries, or prove container isolation.
"""

from __future__ import annotations

import os
import re
import selectors
import signal
import stat
import subprocess
import sys
import time

from framework.execution.worker.docker_inspector import (
    HostGVisorRuntimeEvidence,
)


_DAEMON_ID_PATTERN = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$"
)

_VERSION_LINE_PATTERN = re.compile(
    r"^runsc version "
    r"([A-Za-z0-9][A-Za-z0-9._+-]{0,63})$"
)

_PATH_COMPONENT_PATTERN = re.compile(
    r"^[A-Za-z0-9._+-]+$"
)

_DEFAULT_TIMEOUT_SECONDS = 5.0
_MAX_TIMEOUT_SECONDS = 30.0
_DEFAULT_MAX_OUTPUT_BYTES = 4096
_MAX_OUTPUT_BYTES = 16384

_PROC_FD_DIRECTORY = "/proc/self/fd"


class HostRuntimeInspectionError(RuntimeError):
    """Raised when trusted host runtime inspection fails."""


class LinuxHostGVisorRuntimeInspector:
    """Inspect a runsc executable on the local Linux Docker host."""

    def __init__(
        self,
        *,
        timeout_seconds: float = _DEFAULT_TIMEOUT_SECONDS,
        max_output_bytes: int = _DEFAULT_MAX_OUTPUT_BYTES,
    ) -> None:
        if type(timeout_seconds) not in (int, float):
            raise TypeError("timeout_seconds must be numeric.")

        if not 0 < timeout_seconds <= _MAX_TIMEOUT_SECONDS:
            raise ValueError(
                "timeout_seconds is outside the permitted range."
            )

        if type(max_output_bytes) is not int:
            raise TypeError("max_output_bytes must be an integer.")

        if not 128 <= max_output_bytes <= _MAX_OUTPUT_BYTES:
            raise ValueError(
                "max_output_bytes is outside the permitted range."
            )

        self._timeout_seconds = float(timeout_seconds)
        self._max_output_bytes = max_output_bytes

    def inspect(
        self,
        docker_daemon_id: str,
        runtime_path: str,
    ) -> HostGVisorRuntimeEvidence:
        """Inspect the exact configured runsc executable."""

        if sys.platform != "linux":
            raise HostRuntimeInspectionError(
                "Host runtime inspection requires Linux."
            )

        if type(docker_daemon_id) is not str:
            raise HostRuntimeInspectionError(
                "Docker daemon identity is invalid."
            )

        if not _DAEMON_ID_PATTERN.fullmatch(docker_daemon_id):
            raise HostRuntimeInspectionError(
                "Docker daemon identity is invalid."
            )

        self._validate_runtime_path(runtime_path)

        executable_fd = None

        try:
            executable_fd = self._open_verified_executable(runtime_path)
            version = self._read_version(executable_fd)

            return HostGVisorRuntimeEvidence(
                docker_daemon_id=docker_daemon_id,
                runtime_path=runtime_path,
                gvisor_version=version,
            )

        except HostRuntimeInspectionError:
            raise

        except Exception:
            raise HostRuntimeInspectionError(
                "Trusted host runtime inspection failed."
            ) from None

        finally:
            if executable_fd is not None:
                try:
                    os.close(executable_fd)
                except OSError:
                    pass

    @staticmethod
    def _validate_runtime_path(runtime_path: str) -> None:
        if type(runtime_path) is not str:
            raise HostRuntimeInspectionError(
                "Runtime executable path is invalid."
            )

        if (
            not runtime_path
            or len(runtime_path) > 4096
            or not runtime_path.startswith("/")
            or runtime_path.startswith("//")
            or "\x00" in runtime_path
            or "\\" in runtime_path
        ):
            raise HostRuntimeInspectionError(
                "Runtime executable path is invalid."
            )

        components = runtime_path.split("/")[1:]

        if not components or any(
            component in ("", ".", "..")
            or not _PATH_COMPONENT_PATTERN.fullmatch(component)
            for component in components
        ):
            raise HostRuntimeInspectionError(
                "Runtime executable path is invalid."
            )

    @staticmethod
    def _validate_directory(metadata: os.stat_result) -> None:
        if not stat.S_ISDIR(metadata.st_mode):
            raise HostRuntimeInspectionError(
                "Runtime path contains a non-directory component."
            )

        if metadata.st_uid not in (0, os.geteuid()):
            raise HostRuntimeInspectionError(
                "Runtime path contains an untrusted directory owner."
            )

        if metadata.st_mode & 0o022:
            raise HostRuntimeInspectionError(
                "Runtime path contains an unsafe writable directory."
            )

    @staticmethod
    def _open_verified_executable(runtime_path: str) -> int:
        """Open the path without following symlinks or blocking on FIFOs."""

        directory_flags = (
            os.O_RDONLY
            | os.O_DIRECTORY
            | os.O_NOFOLLOW
            | os.O_CLOEXEC
        )

        file_flags = (
            os.O_RDONLY
            | os.O_NONBLOCK
            | os.O_NOFOLLOW
            | os.O_CLOEXEC
        )

        components = runtime_path.split("/")[1:]
        directory_fd = None

        try:
            directory_fd = os.open("/", directory_flags)

            LinuxHostGVisorRuntimeInspector._validate_directory(
                os.fstat(directory_fd)
            )

            for component in components[:-1]:
                next_fd = os.open(
                    component,
                    directory_flags,
                    dir_fd=directory_fd,
                )

                try:
                    LinuxHostGVisorRuntimeInspector._validate_directory(
                        os.fstat(next_fd)
                    )
                except Exception:
                    os.close(next_fd)
                    raise

                os.close(directory_fd)
                directory_fd = next_fd

            executable_fd = os.open(
                components[-1],
                file_flags,
                dir_fd=directory_fd,
            )

        except HostRuntimeInspectionError:
            raise

        except OSError:
            raise HostRuntimeInspectionError(
                "Runtime executable could not be opened safely."
            ) from None

        finally:
            if directory_fd is not None:
                os.close(directory_fd)

        try:
            metadata = os.fstat(executable_fd)

            if not stat.S_ISREG(metadata.st_mode):
                raise HostRuntimeInspectionError(
                    "Runtime executable is not a regular file."
                )

            if metadata.st_nlink < 1:
                raise HostRuntimeInspectionError(
                    "Runtime executable has an invalid link count."
                )

            if not metadata.st_mode & 0o111:
                raise HostRuntimeInspectionError(
                    "Runtime executable is not executable."
                )

            if metadata.st_mode & 0o222:
                raise HostRuntimeInspectionError(
                    "Runtime executable has unsafe write permissions."
                )

            if metadata.st_mode & (stat.S_ISUID | stat.S_ISGID):
                raise HostRuntimeInspectionError(
                    "Runtime executable has unsafe privilege bits."
                )

            if metadata.st_uid not in (0, os.geteuid()):
                raise HostRuntimeInspectionError(
                    "Runtime executable has an untrusted owner."
                )

            if os.pread(executable_fd, 4, 0) != b"\x7fELF":
                raise HostRuntimeInspectionError(
                    "Runtime executable is not a valid ELF binary."
                )

            return executable_fd

        except Exception:
            os.close(executable_fd)
            raise

    def _read_version(self, executable_fd: int) -> str:
        """Execute the opened executable with bounded output and time."""

        proc_fd_path = f"{_PROC_FD_DIRECTORY}/{executable_fd}"

        if not os.path.isdir(_PROC_FD_DIRECTORY):
            raise HostRuntimeInspectionError(
                "Linux process file descriptors are unavailable."
            )

        process = None
        selector = selectors.DefaultSelector()
        output = bytearray()

        try:
            process = subprocess.Popen(
                [proc_fd_path, "--version"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                cwd="/",
                env={
                    "LANG": "C",
                    "LC_ALL": "C",
                    "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
                },
                close_fds=True,
                pass_fds=(executable_fd,),
                start_new_session=True,
                bufsize=0,
            )

            if process.stdout is None:
                raise HostRuntimeInspectionError(
                    "Runtime version output is unavailable."
                )

            selector.register(
                process.stdout,
                selectors.EVENT_READ,
            )

            deadline = time.monotonic() + self._timeout_seconds

            while selector.get_map():
                remaining = deadline - time.monotonic()

                if remaining <= 0:
                    self._terminate_process(process)
                    raise HostRuntimeInspectionError(
                        "Runtime version inspection timed out."
                    )

                events = selector.select(min(remaining, 0.1))

                if not events:
                    if process.poll() is not None:
                        # A descendant may still hold the pipe open.
                        self._terminate_process(process)
                        continue

                    continue

                for key, _ in events:
                    chunk = os.read(
                        key.fd,
                        min(
                            1024,
                            self._max_output_bytes + 1 - len(output),
                        ),
                    )

                    if not chunk:
                        selector.unregister(key.fileobj)
                        continue

                    output.extend(chunk)

                    if len(output) > self._max_output_bytes:
                        self._terminate_process(process)
                        raise HostRuntimeInspectionError(
                            "Runtime version output exceeded its limit."
                        )

            remaining = deadline - time.monotonic()

            if remaining <= 0:
                self._terminate_process(process)
                raise HostRuntimeInspectionError(
                    "Runtime version inspection timed out."
                )

            try:
                return_code = process.wait(timeout=remaining)
            except subprocess.TimeoutExpired:
                self._terminate_process(process)
                raise HostRuntimeInspectionError(
                    "Runtime version inspection timed out."
                ) from None
            # Clean up any remaining members of the inspection process group,
            # even when the main executable has exited successfully.
            self._terminate_process(process)

            if return_code != 0:
                raise HostRuntimeInspectionError(
                    "Runtime version command failed."
                )

            try:
                decoded = output.decode("utf-8", errors="strict")
            except UnicodeDecodeError:
                raise HostRuntimeInspectionError(
                    "Runtime version output is invalid."
                ) from None

            lines = decoded.splitlines()

            if not lines:
                raise HostRuntimeInspectionError(
                    "Runtime version output is empty."
                )

            match = _VERSION_LINE_PATTERN.fullmatch(lines[0])

            if match is None:
                raise HostRuntimeInspectionError(
                    "Runtime version output is invalid."
                )

            return match.group(1)

        except BaseException as exc:
            if process is not None:
                self._terminate_process(process)

            if isinstance(exc, HostRuntimeInspectionError):
                raise

            if isinstance(exc, Exception):
                raise HostRuntimeInspectionError(
                    "Runtime version inspection failed."
                ) from None

            raise

        finally:
            selector.close()

            if process is not None and process.stdout is not None:
                process.stdout.close()

    @staticmethod
    def _terminate_process(process: subprocess.Popen) -> None:
        """Terminate the inspection process group and reap its parent."""

        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except OSError:
            if process.poll() is None:
                try:
                    process.kill()
                except OSError:
                    pass

        if process.poll() is None:
            try:
                process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                pass
