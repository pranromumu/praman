
"""Backend contracts for PRAMAN's controlled execution worker.

These protocols define the boundary between worker orchestration and
trusted isolation backends. They do not implement isolation themselves.
"""

from typing import Protocol, runtime_checkable

from framework.execution.worker.models import (
    WorkerExecutionRequest,
    WorkerExecutionResult,
)


@runtime_checkable
class ExecutionBackendProtocol(Protocol):
    """Contract implemented by a trusted execution isolation backend.

    A conforming backend must independently verify the source snapshot,
    enforce the approved environment profile, and execute only the
    operation represented by the validated worker request.

    Implementations must not accept arbitrary shell commands, caller-
    supplied environment overrides, or unapproved test paths.

    The backend is responsible for enforcing isolation and resource
    limits. Merely implementing this protocol does not establish that
    those security properties are genuine.
    """

    @property
    def backend_name(self) -> str:
        """Return the stable identifier of the backend."""

    @property
    def backend_version(self) -> str:
        """Return the backend runtime or implementation version."""

    def execute(
        self,
        request: WorkerExecutionRequest,
    ) -> WorkerExecutionResult:
        """Execute one authorized request inside the isolation boundary.

        The implementation must:

        - Validate the exact request type.
        - Verify the snapshot immediately before use.
        - Verify that the actual isolation configuration satisfies the
          approved environment profile.
        - Enforce CPU, memory, process, scratch, output, and time limits.
        - Enforce the approved network and filesystem restrictions.
        - Return bounded execution metadata.
        - Fail closed when security requirements cannot be established.

        This method must not treat the authorization DTO as independent
        proof of approval. Trusted host orchestration establishes that
        authorization before dispatch.
        """
        ...
