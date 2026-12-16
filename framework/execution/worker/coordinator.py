
"""Host-side orchestration for authorized worker execution.

The coordinator verifies persisted approval evidence, records execution
lifecycle events, and dispatches an already-authorized worker request.

It does not grant authorization, consume approvals, or provide process
isolation. The worker backend remains responsible for enforcing the
execution environment and resource restrictions.
"""

from datetime import datetime, timezone
from typing import Callable
from uuid import uuid4

from framework.approval.models import (
    ApprovalRecord,
    validated_approval_record,
)
from framework.approval.policies import ApprovalPolicy
from framework.audit.models import AuditEvent
from framework.audit.protocols import (
    ApprovalAuditJournalProtocol,
    ExecutionLifecycleJournalProtocol,
)
from framework.execution.authorization import ExecutionAuthorization
from framework.execution.worker.models import (
    WorkerExecutionRequest,
    WorkerExecutionResult,
    WorkerExecutionStatus,
)
from framework.execution.worker.runner import WorkerRunner


Clock = Callable[[], datetime]


def _validate_utc_datetime(value: object, name: str) -> None:
    if not isinstance(value, datetime):
        raise TypeError(f"{name} must be a datetime.")

    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware.")

    if value.utcoffset() != timezone.utc.utcoffset(value):
        raise ValueError(f"{name} must use UTC.")


class WorkerExecutionCoordinator:
    """Coordinate one authorized worker execution and its audit lifecycle."""

    def __init__(
        self,
        *,
        approval_journal: ApprovalAuditJournalProtocol,
        lifecycle_journal: ExecutionLifecycleJournalProtocol,
        approval_policy: ApprovalPolicy,
        runner: WorkerRunner,
        clock: Clock | None = None,
    ) -> None:
        if not isinstance(approval_policy, ApprovalPolicy):
            raise TypeError("approval_policy must be an ApprovalPolicy.")

        if type(runner) is not WorkerRunner:
            raise TypeError("runner must be an exact WorkerRunner.")

        if approval_journal is not lifecycle_journal:
            raise ValueError(
                "Approval and lifecycle operations must use the same "
                "trusted journal instance."
            )

        if not callable(
            getattr(approval_journal, "get_approval_record", None)
        ):
            raise TypeError(
                "Journal must provide get_approval_record()."
            )

        if not callable(
            getattr(lifecycle_journal, "record_execution_event", None)
        ):
            raise TypeError(
                "Journal must provide record_execution_event()."
            )

        if clock is not None and not callable(clock):
            raise TypeError("clock must be callable.")

        self._journal = approval_journal

        self._approval_policy = ApprovalPolicy(
            version=approval_policy.version,
            max_request_lifetime_seconds=(
                approval_policy.max_request_lifetime_seconds
            ),
            allowed_identity_providers=(
                approval_policy.allowed_identity_providers
            ),
            require_rejection_reason=(
                approval_policy.require_rejection_reason
            ),
        )

        self._runner = runner
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def _now(self) -> datetime:
        value = self._clock()
        _validate_utc_datetime(value, "clock result")
        return value

    @staticmethod
    def _validate_inputs(
        authorization: ExecutionAuthorization,
        request: WorkerExecutionRequest,
    ) -> None:
        if type(authorization) is not ExecutionAuthorization:
            raise TypeError(
                "authorization must be an exact ExecutionAuthorization."
            )

        if type(request) is not WorkerExecutionRequest:
            raise TypeError(
                "request must be an exact WorkerExecutionRequest."
            )

        if (
            request.authorization.manifest != authorization.manifest
            or request.authorization.repository_snapshot
            != authorization.repository_snapshot
            or request.authorization.consumption
            != authorization.consumption
        ):
            raise PermissionError(
                "Worker request does not match the supplied authorization."
            )

    def _load_approved_record(
        self,
        authorization: ExecutionAuthorization,
        now: datetime,
    ) -> ApprovalRecord:
        consumption = authorization.consumption

        record = self._journal.get_approval_record(
            consumption.approval_record_id
        )

        if record is None:
            raise PermissionError(
                "Persisted approval record was not found."
            )

        record = validated_approval_record(record)

        if record.record_id != consumption.approval_record_id:
            raise PermissionError(
                "Persisted approval record identifier does not match."
            )

        # Validate the historical decision without reapplying expiration
        # after authorization has already been granted and consumed.
        self._approval_policy.validate_record(record, now)

        approval_request = record.approval_request

        if record.decision.decision != "approved":
            raise PermissionError(
                "Persisted approval is not an approved decision."
            )

        if (
            not self._approval_policy.allowed_identity_providers
            or record.identity_provider
            not in self._approval_policy.allowed_identity_providers
        ):
            raise PermissionError(
                "Approver identity provider is not allowlisted."
            )

        expected_values = {
            "manifest_fingerprint": consumption.manifest_fingerprint,
            "repository_fingerprint": consumption.repository_fingerprint,
            "repository_revision": consumption.repository_revision,
            "policy_version": authorization.manifest.policy_version,
        }

        actual_values = {
            "manifest_fingerprint": (
                approval_request.execution_manifest_fingerprint
            ),
            "repository_fingerprint": approval_request.repository_fingerprint,
            "repository_revision": approval_request.repository_revision,
            "policy_version": approval_request.policy_version,
        }

        for field_name, expected_value in expected_values.items():
            if actual_values[field_name] != expected_value:
                raise PermissionError(
                    f"Persisted approval {field_name} does not match."
                )

        if not approval_request.request_id:
            raise PermissionError(
                "Persisted approval request identifier is invalid."
            )

        return record

    @staticmethod
    def _build_event(
        *,
        event_type: str,
        outcome: str,
        authorization: ExecutionAuthorization,
        record: ApprovalRecord,
        occurred_at: datetime,
        minimum_timestamp: datetime,
        reason: str | None = None,
    ) -> AuditEvent:
        _validate_utc_datetime(occurred_at, "occurred_at")

        if occurred_at < authorization.consumption.consumed_at:
            raise ValueError(
                "Lifecycle timestamp precedes authorization consumption."
            )

        if occurred_at < minimum_timestamp:
            raise ValueError(
                "Lifecycle timestamp precedes the previous event."
            )

        consumption = authorization.consumption
        approval_request = record.approval_request

        return AuditEvent(
            event_id=str(uuid4()),
            event_type=event_type,
            occurred_at=occurred_at,
            actor_subject=record.approver_subject,
            identity_provider=record.identity_provider,
            approval_request_id=approval_request.request_id,
            approval_record_id=record.record_id,
            execution_id=consumption.execution_id,
            outcome=outcome,
            reason=reason,
            policy_version=approval_request.policy_version,
            repository_revision=consumption.repository_revision,
            manifest_fingerprint=consumption.manifest_fingerprint,
        )

    def _record_failure(
        self,
        authorization: ExecutionAuthorization,
        record: ApprovalRecord,
        started_at: datetime,
    ) -> None:
        failure_event = self._build_event(
            event_type="execution.failed",
            outcome="failed",
            authorization=authorization,
            record=record,
            occurred_at=self._now(),
            minimum_timestamp=started_at,
            reason="Worker execution did not return a valid result.",
        )

        self._journal.record_execution_event(failure_event)

    def run(
        self,
        authorization: ExecutionAuthorization,
        request: WorkerExecutionRequest,
    ) -> WorkerExecutionResult:
        """Execute one previously authorized request and audit its lifecycle."""

        self._validate_inputs(authorization, request)

        validation_time = self._now()
        record = self._load_approved_record(
            authorization,
            validation_time,
        )

        started_at = self._now()

        if started_at < validation_time:
            raise ValueError(
                "Coordinator clock moved backwards before execution."
            )

        started_event = self._build_event(
            event_type="execution.started",
            outcome="started",
            authorization=authorization,
            record=record,
            occurred_at=started_at,
            minimum_timestamp=authorization.consumption.consumed_at,
        )

        # Never dispatch if the start event cannot be persisted.
        self._journal.record_execution_event(started_event)

        try:
            result = self._runner.run(request)

            if type(result) is not WorkerExecutionResult:
                raise TypeError(
                    "Worker runner returned an invalid result."
                )

            if result.status is WorkerExecutionStatus.PASSED:
                terminal_type = "execution.completed"
                terminal_outcome = "succeeded"
                terminal_reason = None
            else:
                terminal_type = "execution.failed"
                terminal_outcome = "failed"
                terminal_reason = (
                    "Worker execution finished without a passing result."
                )

        except Exception as worker_error:
            try:
                self._record_failure(
                    authorization,
                    record,
                    started_at,
                )
            except Exception as audit_error:
                raise RuntimeError(
                    "Worker execution failed and its failure event "
                    "could not be persisted."
                ) from audit_error

            raise worker_error

        # Deliberately outside the worker exception handler.
        # A terminal audit failure must never trigger another terminal event.
        terminal_event = self._build_event(
            event_type=terminal_type,
            outcome=terminal_outcome,
            authorization=authorization,
            record=record,
            occurred_at=self._now(),
            minimum_timestamp=started_at,
            reason=terminal_reason,
        )

        self._journal.record_execution_event(terminal_event)

        return result
