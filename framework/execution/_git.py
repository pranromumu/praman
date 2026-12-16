
"""Controlled Git subprocess execution for PRAMAN.

This module provides bounded output, process timeouts, environment
sanitization, and reliable subprocess cleanup.

It does not perform repository verification or execute project code.
"""

import os
import subprocess
import threading
from pathlib import Path


DEFAULT_GIT_TIMEOUT_SECONDS = 10
MAX_GIT_TIMEOUT_SECONDS = 120
MAX_GIT_COMMAND_OUTPUT_BYTES = 2 * 1024 * 1024


def run_git_command(
    directory: Path,
    arguments: tuple[str, ...],
    *,
    timeout_seconds: int = DEFAULT_GIT_TIMEOUT_SECONDS,
    max_output_bytes: int = MAX_GIT_COMMAND_OUTPUT_BYTES,
) -> bytes:
    """Run Git with bounded output and a controlled environment."""

    if (
        type(timeout_seconds) is not int
        or not 1 <= timeout_seconds <= MAX_GIT_TIMEOUT_SECONDS
    ):
        raise ValueError("Git timeout is outside the permitted range.")

    if (
        type(max_output_bytes) is not int
        or not 1 <= max_output_bytes <= MAX_GIT_COMMAND_OUTPUT_BYTES
    ):
        raise ValueError("Git output limit is outside the permitted range.")

    if not isinstance(directory, Path):
        raise TypeError("directory must be a Path.")

    if type(arguments) is not tuple:
        raise TypeError("arguments must be a tuple.")

    if any(type(argument) is not str for argument in arguments):
        raise TypeError("Every Git argument must be a string.")

    environment = os.environ.copy()

    # Prevent inherited Git tracing from writing diagnostics outside
    # the runner's bounded stdout capture.
    for variable in tuple(environment):
        if variable.startswith("GIT_TRACE"):
            environment.pop(variable, None)

    for variable in (
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_INDEX_FILE",
        "GIT_OBJECT_DIRECTORY",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_COMMON_DIR",
        "GIT_NAMESPACE",
        "GIT_CONFIG",
        "GIT_CONFIG_COUNT",
        "GIT_CONFIG_PARAMETERS",
        "GIT_CONFIG_SYSTEM",
        "GIT_CONFIG_GLOBAL",
        "GIT_CONFIG_NOSYSTEM",
        "GIT_ATTR_NOSYSTEM",
        "GIT_REPLACE_REF_BASE",
        "GIT_ATTR_SOURCE",
    ):
        environment.pop(variable, None)

    # Do not inherit global or system Git configuration.
    environment["GIT_CONFIG_NOSYSTEM"] = "1"
    environment["GIT_CONFIG_GLOBAL"] = os.devnull
    environment["GIT_ATTR_NOSYSTEM"] = "1"

    environment["GIT_NO_REPLACE_OBJECTS"] = "1"
    environment["GIT_OPTIONAL_LOCKS"] = "0"

    command = [
        "git",
        "-c",
        "core.fsmonitor=false",
        "-c",
        "core.untrackedCache=false",
        "-c",
        "core.autocrlf=true",
        "-C",
        str(directory),
        *arguments,
    ]

    try:
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            shell=False,
            env=environment,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("Git executable is unavailable.") from exc
    except OSError as exc:
        raise RuntimeError("Git operation could not be started.") from exc

    output = bytearray()
    overflow = threading.Event()
    reader_error: list[OSError] = []

    def read_stdout() -> None:
        try:
            assert process.stdout is not None

            while True:
                chunk = process.stdout.read1(64 * 1024)

                if not chunk:
                    break

                remaining = max_output_bytes - len(output)

                if len(chunk) > remaining:
                    if remaining > 0:
                        output.extend(chunk[:remaining])

                    overflow.set()

                    try:
                        process.kill()
                    except OSError:
                        pass

                    return

                output.extend(chunk)

        except OSError as exc:
            reader_error.append(exc)

            try:
                process.kill()
            except OSError:
                pass

    reader = threading.Thread(
        target=read_stdout,
        name="praman-git-output-reader",
        daemon=True,
    )
    reader.start()

    timed_out = False

    try:
        try:
            process.wait(timeout=timeout_seconds)
        except subprocess.TimeoutExpired:
            timed_out = True
            process.kill()
            process.wait()

    finally:
        if process.poll() is None:
            process.kill()
            process.wait()

        reader.join()

        if process.stdout is not None:
            process.stdout.close()

    if timed_out:
        raise RuntimeError("Git operation exceeded its timeout.")

    if overflow.is_set():
        raise RuntimeError("Git operation exceeded its output limit.")

    if reader_error:
        raise RuntimeError("Git output could not be read.") from reader_error[0]

    if process.returncode != 0:
        raise RuntimeError("Git repository verification failed.")

    return bytes(output)
