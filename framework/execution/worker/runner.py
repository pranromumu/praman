
"""Orchestration boundary for PRAMAN's controlled execution worker.

The runner validates requests and backend responses. It does not establish
process isolation, authorize approvals, or write lifecycle audit events.
"""

from framework.execution.worker.models import (
    WorkerExecutionRequest,
    WorkerExecutionResult,
)
from framework.execution.worker.protocols import (
    ExecutionBackendProtocol,
)


class WorkerRunner:
    """Validate and dispatch one authorized worker execution."""

    def __init__(
        self,
        backend: ExecutionBackendProtocol,
    ) -> None:
        if not isinstance(backend, ExecutionBackendProtocol):
            raise TypeError(
                "backend must implement ExecutionBackendProtocol."
            )

        self._backend = backend

    def run(
        self,
        request: WorkerExecutionRequest,
    ) -> WorkerExecutionResult:
        """Dispatch a validated request and verify the backend result."""

        if type(request) is not WorkerExecutionRequest:
            raise TypeError(
                "request must be an exact WorkerExecutionRequest."
            )

        # Reconstruct the request to repeat validation of nested contracts.
        validated_request = WorkerExecutionRequest(
            authorization=request.authorization,
            source_snapshot=request.source_snapshot,
            environment_profile=request.environment_profile,
        )

        profile = validated_request.environment_profile

        # The declared backend identity must match the approved profile.
        # This is an identity consistency check, not proof of isolation.
        if self._backend.backend_name != profile.isolation_backend:
            raise PermissionError(
                "Execution backend does not match the approved profile."
            )

        if (
            self._backend.backend_version
            != profile.isolation_backend_version
        ):
            raise PermissionError(
                "Execution backend version does not match the approved profile."
            )

        result = self._backend.execute(validated_request)

        if type(result) is not WorkerExecutionResult:
            raise TypeError(
                "Backend must return an exact WorkerExecutionResult."
            )

        # Reconstruct the result to repeat validation, including validation
        # of its status, timestamps, counters, exit code, and error code.
        validated_result = WorkerExecutionResult(
            execution_id=result.execution_id,
            status=result.status,
            started_at=result.started_at,
            finished_at=result.finished_at,
            duration_ms=result.duration_ms,
            exit_code=result.exit_code,
            passed_count=result.passed_count,
            failed_count=result.failed_count,
            skipped_count=result.skipped_count,
            error_code=result.error_code,
        )

        expected_execution_id = (
            validated_request.authorization.consumption.execution_id
        )

        if validated_result.execution_id != expected_execution_id:
            raise PermissionError(
                "Backend result does not match the authorized execution."
            )

        return validated_result
