
"""Validation helpers for atomic approval audit persistence."""

from framework.approval.models import (
    ApprovalRecord,
    validated_approval_record,
)
from framework.audit.models import AuditEvent


def validate_approval_event(
    record: ApprovalRecord,
    event: AuditEvent,
) -> None:
    """Require an audit event to describe its exact approval record."""
    if type(record) is not ApprovalRecord:
        raise TypeError("record must be an exact ApprovalRecord.")

    record = validated_approval_record(record)

    if type(event) is not AuditEvent:
        raise TypeError("event must be an exact AuditEvent.")

    request = record.approval_request
    decision = record.decision

    if decision.decision == "approved":
        expected_type = "approval.approved"
        expected_outcome = "approved"
    else:
        expected_type = "approval.rejected"
        expected_outcome = "rejected"

    expected_values = {
        "event_type": expected_type,
        "outcome": expected_outcome,
        "occurred_at": decision.decided_at,
        "actor_subject": record.approver_subject,
        "identity_provider": record.identity_provider,
        "approval_request_id": request.request_id,
        "approval_record_id": record.record_id,
        "execution_id": None,
        "reason": decision.reason or None,
        "policy_version": request.policy_version,
        "repository_revision": request.repository_revision,
        "manifest_fingerprint": (
            request.execution_manifest_fingerprint
        ),
    }

    for field_name, expected_value in expected_values.items():
        if getattr(event, field_name) != expected_value:
            raise ValueError(
                "Approval audit event does not match its record: "
                f"{field_name}."
            )
