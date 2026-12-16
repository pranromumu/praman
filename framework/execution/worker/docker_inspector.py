
"""Docker SDK adapter for trusted Docker/gVisor runtime inspection.

The Docker SDK supplies daemon identity, API version, and registered
runtime configuration. A separate trusted host inspector verifies the
configured gVisor executable on the same daemon host.

This module does not launch containers or execute host commands.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Protocol, runtime_checkable

from framework.execution.worker.runtime import (
    DockerGVisorRuntimeEvidence,
)
from framework.execution.worker.docker_client import LocalDockerClient


_DAEMON_ID_PATTERN = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$"
)
_API_VERSION_PATTERN = re.compile(
    r"^[0-9]{1,3}\.[0-9]{1,3}$"
)
_MAX_REGISTERED_RUNTIMES = 64
_REQUIRED_RUNTIME_NAME = "runsc"


@dataclass(frozen=True, slots=True)
class HostGVisorRuntimeEvidence:
    """Host-side gVisor evidence bound to a daemon and executable path."""

    docker_daemon_id: str
    runtime_path: str
    gvisor_version: str

    def __post_init__(self) -> None:
        if type(self.docker_daemon_id) is not str:
            raise TypeError("docker_daemon_id must be a string.")

        if not _DAEMON_ID_PATTERN.fullmatch(self.docker_daemon_id):
            raise ValueError("docker_daemon_id is invalid.")

        # Reuse the canonical path validation in the public evidence DTO.
        # A temporary valid DTO avoids maintaining two path validators.
        DockerGVisorRuntimeEvidence(
            docker_daemon_id=self.docker_daemon_id,
            docker_api_version="1.0",
            registered_runtimes=("runsc",),
            runtime_path=self.runtime_path,
            gvisor_version=self.gvisor_version,
        )


@runtime_checkable
class HostGVisorRuntimeInspectorProtocol(Protocol):
    """Trusted host-side source of gVisor installation evidence.

    Implementations inspect the exact executable path configured by
    Docker. The supplied daemon ID is an association value; it does
    not independently authenticate the Docker daemon or prove that
    the inspected host is the daemon's host.

    Deployments must ensure that the Docker client and host inspector
    operate within the same trusted local host boundary. Implementations
    must not claim independent daemon or host authentication unless
    they establish it through an additional trusted mechanism.
    """

    def inspect(
        self,
        docker_daemon_id: str,
        runtime_path: str,
    ) -> HostGVisorRuntimeEvidence:
        """Return evidence for the identified daemon and runtime path."""
        ...


class DockerSDKRuntimeInspector:
    """Compose Docker Engine API evidence with trusted host evidence.

    A LocalDockerClient restricts production wiring to the standard
    local Linux Docker Unix socket. This is an application-level
    safeguard, not an unforgeable security capability.
    """

    def __init__(
        self,
        docker_client: LocalDockerClient,
        host_inspector: HostGVisorRuntimeInspectorProtocol,
    ) -> None:
        if type(docker_client) is not LocalDockerClient:
            raise TypeError(
                "docker_client must be a LocalDockerClient."
            )

        if docker_client.endpoint != "unix:///var/run/docker.sock":
            raise ValueError(
                "Docker inspector requires the local Unix socket."
            )

        if not callable(getattr(host_inspector, "inspect", None)):
            raise TypeError(
                "host_inspector must provide a callable inspect method."
            )

        self._docker_client = docker_client
        self._host_inspector = host_inspector

    def inspect(self) -> DockerGVisorRuntimeEvidence:
        """Collect and validate evidence from the same daemon host."""

        try:
            daemon_info = self._docker_client.info()
            version_info = self._docker_client.version()
        except Exception as exc:
            raise RuntimeError(
                "Docker daemon inspection failed."
            ) from exc

        if type(daemon_info) is not dict:
            raise RuntimeError("Docker daemon returned invalid info.")

        if type(version_info) is not dict:
            raise RuntimeError("Docker daemon returned invalid version info.")

        daemon_id = daemon_info.get("ID")
        api_version = version_info.get("ApiVersion")
        runtimes = daemon_info.get("Runtimes")

        if type(daemon_id) is not str:
            raise RuntimeError("Docker daemon identity is unavailable.")

        if not _DAEMON_ID_PATTERN.fullmatch(daemon_id):
            raise RuntimeError("Docker daemon identity is invalid.")

        if type(api_version) is not str:
            raise RuntimeError("Docker API version is unavailable.")

        if not _API_VERSION_PATTERN.fullmatch(api_version):
            raise RuntimeError("Docker API version is invalid.")

        if type(runtimes) is not dict:
            raise RuntimeError("Docker runtime information is unavailable.")

        if not 1 <= len(runtimes) <= _MAX_REGISTERED_RUNTIMES:
            raise RuntimeError("Docker runtime information is invalid.")

        runtime_names = tuple(runtimes.keys())

        if _REQUIRED_RUNTIME_NAME not in runtimes:
            raise RuntimeError(
                "Docker runsc runtime is not registered."
            )

        runsc_config = runtimes[_REQUIRED_RUNTIME_NAME]

        if type(runsc_config) is not dict:
            raise RuntimeError("Docker runsc runtime configuration is invalid.")

        runtime_path = runsc_config.get("path")

        if type(runtime_path) is not str:
            raise RuntimeError("Docker runsc executable path is unavailable.")

        runtime_args = runsc_config.get("runtimeArgs", [])

        if type(runtime_args) is not list:
            raise RuntimeError("Docker runsc runtime arguments are invalid.")

        if runtime_args:
            raise RuntimeError(
                "Docker runsc runtime arguments are not permitted."
            )

        # Validate the configured path before passing it to the host
        # inspector. The final evidence DTO performs canonical validation.
        try:
            DockerGVisorRuntimeEvidence(
                docker_daemon_id=daemon_id,
                docker_api_version=api_version,
                registered_runtimes=runtime_names,
                runtime_path=runtime_path,
                gvisor_version="unavailable",
            )
        except (TypeError, ValueError) as exc:
            raise RuntimeError(
                "Docker runsc executable path is invalid."
            ) from exc

        try:
            host_evidence = self._host_inspector.inspect(
                daemon_id,
                runtime_path,
            )
        except Exception as exc:
            raise RuntimeError(
                "Trusted host runtime inspection failed."
            ) from exc

        if type(host_evidence) is not HostGVisorRuntimeEvidence:
            raise RuntimeError(
                "Trusted host inspector returned invalid evidence."
            )

        # Reconstruct to defend against deliberate frozen-object mutation.
        try:
            host_evidence = HostGVisorRuntimeEvidence(
                docker_daemon_id=host_evidence.docker_daemon_id,
                runtime_path=host_evidence.runtime_path,
                gvisor_version=host_evidence.gvisor_version,
            )
        except (TypeError, ValueError, AttributeError) as exc:
            raise RuntimeError(
                "Trusted host inspector returned invalid evidence."
            ) from exc

        if host_evidence.docker_daemon_id != daemon_id:
            raise RuntimeError(
                "Docker and host runtime evidence identify different daemons."
            )

        if host_evidence.runtime_path != runtime_path:
            raise RuntimeError(
                "Docker and host runtime evidence identify different paths."
            )

        return DockerGVisorRuntimeEvidence(
            docker_daemon_id=daemon_id,
            docker_api_version=api_version,
            registered_runtimes=runtime_names,
            runtime_path=runtime_path,
            gvisor_version=host_evidence.gvisor_version,
        )