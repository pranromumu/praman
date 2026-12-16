
"""Shared interfaces for PRAMAN audit storage implementations."""

from typing import Protocol, runtime_checkable

from framework.approval.models import ApprovalRecord
from framework.approval.policies import ApprovalPolicy
from framework.audit.journal import AuditEntry
from framework.audit.models import AuditEvent
from framework.execution.models import ApprovalConsumption


@runtime_checkable
class AuditJournalProtocol(Protocol):
    """Minimal append-only audit journal interface."""

    def append(self, event: AuditEvent) -> AuditEntry:
        """Append an audit event and return its verified journal entry."""
        ...


@runtime_checkable
class ApprovalAuditJournalProtocol(AuditJournalProtocol, Protocol):
    """Journal interface supporting atomic approval persistence."""

    def store_approval(
        self,
        record: ApprovalRecord,
        event: AuditEvent,
    ) -> AuditEntry:
        """Atomically store an approval record and its audit event."""
        ...

    def get_approval_record(
        self,
        record_id: str,
    ) -> ApprovalRecord | None:
        """Retrieve and verify a previously stored approval record."""
        ...


@runtime_checkable
class ExecutionAuthorizationJournalProtocol(
    ApprovalAuditJournalProtocol,
    Protocol,
):
    """Journal interface supporting one-time execution authorization."""

    def consume_approval(
        self,
        approval_record_id: str,
        manifest_fingerprint: str,
        repository_fingerprint: str,
        repository_revision: str,
        policy: ApprovalPolicy,
    ) -> ApprovalConsumption:
        """Atomically authorize and record one-time approval consumption."""
        ...


@runtime_checkable
class ExecutionLifecycleJournalProtocol(AuditJournalProtocol, Protocol):
    """Journal interface supporting validated execution lifecycle events."""

    def record_execution_event(
        self,
        event: AuditEvent,
    ) -> AuditEntry:
        """Atomically validate and record an execution lifecycle event."""
        ...