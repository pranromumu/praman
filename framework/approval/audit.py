
"""Audit integration for PRAMAN human approval decisions.

Approval records and their corresponding audit events are stored
atomically by a journal that supports approval persistence.

This integration does not authenticate identities itself, authorize
execution, or provide one-time approval consumption.
"""

from uuid import uuid4

from framework.approval.engine import ApprovalEngine
from framework.approval.models import (
    ApprovalRecord,
    ApprovalRequest,
    validated_approval_record,
)
from framework.audit.models import AuditEvent
from framework.audit.protocols import ApprovalAuditJournalProtocol


class AuditedApprovalEngine:
    """Approval engine wrapper that atomically records decisions."""

    def __init__(
        self,
        approval_engine: ApprovalEngine,
        audit_journal: ApprovalAuditJournalProtocol,
    ) -> None:
        if type(approval_engine) is not ApprovalEngine:
            raise TypeError(
                "approval_engine must be an exact ApprovalEngine."
            )

        if not isinstance(audit_journal, ApprovalAuditJournalProtocol):
            raise TypeError(
                "audit_journal must implement ApprovalAuditJournalProtocol."
            )

        self._approval_engine = approval_engine
        self._audit_journal = audit_journal

    def submit_decision(
        self,
        request: ApprovalRequest,
        decision: str,
        reason: str = "",
    ) -> ApprovalRecord:
        """Authenticate, validate, atomically audit, and return a decision.

        The approval record is returned only after both the record and
        its corresponding audit event have been stored successfully.
        """
        record = self._approval_engine.submit_decision(
            request=request,
            decision=decision,
            reason=reason,
        )

        record = validated_approval_record(record)

        approval_request = record.approval_request
        approval_decision = record.decision

        if approval_decision.decision == "approved":
            event_type = "approval.approved"
            outcome = "approved"
        else:
            event_type = "approval.rejected"
            outcome = "rejected"

        event = AuditEvent(
            event_id=str(uuid4()),
            event_type=event_type,
            occurred_at=approval_decision.decided_at,
            actor_subject=record.approver_subject,
            identity_provider=record.identity_provider,
            approval_request_id=approval_request.request_id,
            approval_record_id=record.record_id,
            outcome=outcome,
            reason=approval_decision.reason or None,
            policy_version=approval_request.policy_version,
            repository_revision=approval_request.repository_revision,
            manifest_fingerprint=(
                approval_request.execution_manifest_fingerprint
            ),
        )

        self._audit_journal.store_approval(record, event)

        return record
