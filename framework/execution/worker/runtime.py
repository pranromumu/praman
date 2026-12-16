
"""Trusted Docker/gVisor runtime verification contracts.

This module verifies runtime evidence supplied by a trusted host-side
inspector. It does not connect to Docker, execute host commands, launch
containers, or establish container isolation.

The inspector is part of PRAMAN's trusted computing base. It must obtain
Docker and gVisor evidence from the same Docker daemon host through a
trusted management channel. A caller-provided version string alone is
not proof of runtime identity.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Protocol, runtime_checkable

from framework.execution.environment import (
    ExecutionEnvironmentProfile,
    fingerprint_execution_environment,
)


_DOCKER_DAEMON_ID_PATTERN = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$"
)
_DOCKER_API_VERSION_PATTERN = re.compile(
    r"^[0-9]{1,3}\.[0-9]{1,3}$"
)
_RUNTIME_NAME_PATTERN = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$"
)
_RUNTIME_VERSION_PATTERN = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$"
)

_REQUIRED_RUNTIME_NAME = "runsc"
_MAX_REGISTERED_RUNTIMES = 64
_MAX_RUNTIME_PATH_LENGTH = 4096


def _validate_runtime_path(value: object) -> None:
    """Validate a conservative absolute Linux executable path."""

    if type(value) is not str:
        raise TypeError("runtime_path must be a string.")

    if not value or len(value) > _MAX_RUNTIME_PATH_LENGTH:
        raise ValueError("runtime_path has an invalid length.")

    if not value.startswith("/") or value.startswith("//"):
        raise ValueError("runtime_path must be an absolute Linux path.")

    if "\x00" in value or "\\" in value:
        raise ValueError("runtime_path contains invalid characters.")

    components = value.split("/")[1:]

    if not components or any(
        component in ("", ".", "..") for component in components
    ):
        raise ValueError("runtime_path contains invalid path components.")

    if any(
        not re.fullmatch(r"[A-Za-z0-9._+-]+", component)
        for component in components
    ):
        raise ValueError("runtime_path contains unsupported characters.")


class RuntimeVerificationError(RuntimeError):
    """Base error for failed or untrustworthy runtime verification."""


class DockerRuntimeUnavailableError(RuntimeVerificationError):
    """Raised when Docker runtime inspection cannot be completed."""


class GVisorRuntimeUnavailableError(RuntimeVerificationError):
    """Raised when the required gVisor runtime is not registered."""


class GVisorVersionMismatchError(RuntimeVerificationError):
    """Raised when the detected gVisor version is not approved."""


@dataclass(frozen=True, slots=True)
class DockerGVisorRuntimeEvidence:
    """Validated evidence collected from one Docker daemon host.

    runtime_path is the exact executable path configured for the Docker
    runsc runtime. The trusted inspector must establish that the reported
    gVisor version belongs to this installation on the same daemon host.

    This DTO validates structure, not authenticity.
    """

    docker_daemon_id: str
    docker_api_version: str
    registered_runtimes: tuple[str, ...]
    runtime_path: str
    gvisor_version: str

    def __post_init__(self) -> None:
        if type(self.docker_daemon_id) is not str:
            raise TypeError("docker_daemon_id must be a string.")

        if not _DOCKER_DAEMON_ID_PATTERN.fullmatch(
            self.docker_daemon_id
        ):
            raise ValueError("docker_daemon_id is invalid.")

        if type(self.docker_api_version) is not str:
            raise TypeError("docker_api_version must be a string.")

        if not _DOCKER_API_VERSION_PATTERN.fullmatch(
            self.docker_api_version
        ):
            raise ValueError("docker_api_version is invalid.")

        if type(self.registered_runtimes) is not tuple:
            raise TypeError("registered_runtimes must be a tuple.")

        if not 1 <= len(self.registered_runtimes) <= (
            _MAX_REGISTERED_RUNTIMES
        ):
            raise ValueError("registered_runtimes has an invalid size.")

        for runtime_name in self.registered_runtimes:
            if type(runtime_name) is not str:
                raise TypeError(
                    "Every registered runtime name must be a string."
                )

            if not _RUNTIME_NAME_PATTERN.fullmatch(runtime_name):
                raise ValueError(
                    "A registered runtime name is invalid."
                )

        if len(set(self.registered_runtimes)) != len(
            self.registered_runtimes
        ):
            raise ValueError(
                "registered_runtimes cannot contain duplicates."
            )

        _validate_runtime_path(self.runtime_path)

        if type(self.gvisor_version) is not str:
            raise TypeError("gvisor_version must be a string.")

        if not _RUNTIME_VERSION_PATTERN.fullmatch(
            self.gvisor_version
        ):
            raise ValueError("gvisor_version is invalid.")


@runtime_checkable
class DockerGVisorRuntimeInspectorProtocol(Protocol):
    """Trusted adapter for inspecting one Docker daemon host.

    Implementations must obtain Docker daemon identity and gVisor
    installation evidence from the same host.

    Implementations must not expose Docker credentials, raw command
    output, or arbitrary daemon error messages through this contract.
    """

    def inspect(self) -> DockerGVisorRuntimeEvidence:
        """Return validated evidence for the Docker/gVisor host."""
        ...


@dataclass(frozen=True, slots=True)
class RuntimeVerificationResult:
    """Validated result of Docker/gVisor runtime verification."""

    docker_daemon_id: str
    docker_api_version: str
    runtime_name: str
    runtime_version: str

    def __post_init__(self) -> None:
        if type(self.docker_daemon_id) is not str:
            raise TypeError("docker_daemon_id must be a string.")

        if not _DOCKER_DAEMON_ID_PATTERN.fullmatch(
            self.docker_daemon_id
        ):
            raise ValueError("docker_daemon_id is invalid.")

        if type(self.docker_api_version) is not str:
            raise TypeError("docker_api_version must be a string.")

        if not _DOCKER_API_VERSION_PATTERN.fullmatch(
            self.docker_api_version
        ):
            raise ValueError("docker_api_version is invalid.")

        if type(self.runtime_name) is not str:
            raise TypeError("runtime_name must be a string.")

        if self.runtime_name != _REQUIRED_RUNTIME_NAME:
            raise ValueError("runtime_name must be runsc.")

        if type(self.runtime_version) is not str:
            raise TypeError("runtime_version must be a string.")

        if not _RUNTIME_VERSION_PATTERN.fullmatch(
            self.runtime_version
        ):
            raise ValueError("runtime_version is invalid.")


class DockerGVisorRuntimeVerifier:
    """Compare trusted runtime evidence with an approved environment."""

    def __init__(
        self,
        inspector: DockerGVisorRuntimeInspectorProtocol,
    ) -> None:
        inspect_method = getattr(inspector, "inspect", None)

        if not callable(inspect_method):
            raise TypeError(
                "inspector must provide a callable inspect method."
            )

        self._inspector = inspector

    def verify(
        self,
        profile: ExecutionEnvironmentProfile,
    ) -> RuntimeVerificationResult:
        """Verify Docker/gVisor evidence against an approved profile.

        This confirms runtime registration, executable-path structure,
        and version identity only. It does not prove that a future
        container actually uses gVisor. The concrete execution backend
        must verify that independently.
        """

        if type(profile) is not ExecutionEnvironmentProfile:
            raise TypeError(
                "profile must be an exact ExecutionEnvironmentProfile."
            )

        # Re-run profile validation, including validation of frozen
        # dataclass fields that might have been modified improperly.
        fingerprint_execution_environment(profile)

        if profile.isolation_backend != "gvisor":
            raise RuntimeVerificationError(
                "This verifier supports only the gvisor backend."
            )

        try:
            evidence = self._inspector.inspect()
        except Exception as exc:
            # Do not expose raw host, Docker, or subprocess error text.
            raise DockerRuntimeUnavailableError(
                "Docker/gVisor runtime inspection failed."
            ) from exc

        if type(evidence) is not DockerGVisorRuntimeEvidence:
            raise RuntimeVerificationError(
                "Runtime inspector returned invalid evidence."
            )

        # Frozen dataclasses can be modified through object.__setattr__.
        # Reconstruct the evidence to revalidate every field.
        try:
            evidence = DockerGVisorRuntimeEvidence(
                docker_daemon_id=evidence.docker_daemon_id,
                docker_api_version=evidence.docker_api_version,
                registered_runtimes=evidence.registered_runtimes,
                runtime_path=evidence.runtime_path,
                gvisor_version=evidence.gvisor_version,
            )
        except (TypeError, ValueError, AttributeError) as exc:
            raise RuntimeVerificationError(
                "Runtime inspector returned invalid evidence."
            ) from exc

        if _REQUIRED_RUNTIME_NAME not in evidence.registered_runtimes:
            raise GVisorRuntimeUnavailableError(
                "The required runsc runtime is not registered with Docker."
            )

        if evidence.gvisor_version != profile.isolation_backend_version:
            raise GVisorVersionMismatchError(
                "The installed gVisor version does not match "
                "the approved environment profile."
            )

        return RuntimeVerificationResult(
            docker_daemon_id=evidence.docker_daemon_id,
            docker_api_version=evidence.docker_api_version,
            runtime_name=_REQUIRED_RUNTIME_NAME,
            runtime_version=evidence.gvisor_version,
        )