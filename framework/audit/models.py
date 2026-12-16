
"""Immutable audit event contracts for PRAMAN.

Audit events contain bounded metadata and references to approval,
repository, and execution records.

They must not contain source code, credentials, browser storage states,
raw AI plans, arbitrary commands, or unrestricted test output.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID
import re


AUDIT_SCHEMA_VERSION = "1.0"

AUDIT_EVENT_TYPES = frozenset(
    {
        "approval.requested",
        "approval.approved",
        "approval.rejected",
        "execution.authorization_granted",
        "execution.authorization_denied",
        "execution.started",
        "execution.completed",
        "execution.failed",
        "policy.violation",
    }
)

AUDIT_OUTCOMES = frozenset(
    {
        "requested",
        "approved",
        "rejected",
        "authorized",
        "denied",
        "started",
        "succeeded",
        "failed",
    }
)

MAX_IDENTIFIER_LENGTH = 256
MAX_REASON_LENGTH = 1000
MAX_POLICY_VERSION_LENGTH = 64

FINGERPRINT_PATTERN = re.compile(r"^[a-f0-9]{64}$")
REVISION_PATTERN = re.compile(r"^(?:[a-f0-9]{40}|[a-f0-9]{64})$")


def _validate_optional_string(
    value: object,
    field_name: str,
    maximum_length: int,
) -> None:
    if value is None:
        return

    if type(value) is not str:
        raise TypeError(f"{field_name} must be a string or None.")

    if not value or not value.strip():
        raise ValueError(f"{field_name} cannot be empty.")

    if len(value) > maximum_length:
        raise ValueError(f"{field_name} exceeds the maximum length.")

    if value != value.strip():
        raise ValueError(f"{field_name} cannot contain surrounding whitespace.")


def _validate_optional_uuid(value: object, field_name: str) -> None:
    if value is None:
        return

    if type(value) is not str:
        raise TypeError(f"{field_name} must be a UUID string or None.")

    try:
        parsed = UUID(value)
    except ValueError as exc:
        raise ValueError(f"{field_name} must be a valid UUID.") from exc

    if str(parsed) != value:
        raise ValueError(f"{field_name} must use canonical UUID format.")


def _validate_utc_datetime(value: object, field_name: str) -> None:
    if type(value) is not datetime:
        raise TypeError(f"{field_name} must be a datetime.")

    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware.")

    if value.utcoffset().total_seconds() != 0:
        raise ValueError(f"{field_name} must use UTC.")


@dataclass(frozen=True)
class AuditEvent:
    """A validated, immutable audit event.

    This model validates structure, not the authenticity of the actor
    or the truth of the event. Trusted application components must
    control event creation and journal access.
    """

    event_id: str
    event_type: str
    occurred_at: datetime

    actor_subject: str | None = None
    identity_provider: str | None = None

    approval_request_id: str | None = None
    approval_record_id: str | None = None
    execution_id: str | None = None

    outcome: str | None = None
    reason: str | None = None

    policy_version: str | None = None
    repository_revision: str | None = None
    manifest_fingerprint: str | None = None

    def __post_init__(self) -> None:
        _validate_optional_uuid(self.event_id, "event_id")

        if type(self.event_id) is not str:
            raise TypeError("event_id must be a UUID string.")

        if type(self.event_type) is not str:
            raise TypeError("event_type must be a string.")

        if self.event_type not in AUDIT_EVENT_TYPES:
            raise ValueError("Unsupported audit event type.")

        _validate_utc_datetime(self.occurred_at, "occurred_at")

        _validate_optional_string(
            self.actor_subject,
            "actor_subject",
            MAX_IDENTIFIER_LENGTH,
        )
        _validate_optional_string(
            self.identity_provider,
            "identity_provider",
            MAX_IDENTIFIER_LENGTH,
        )

        if (self.actor_subject is None) != (self.identity_provider is None):
            raise ValueError(
                "actor_subject and identity_provider must be supplied together."
            )

        _validate_optional_uuid(
            self.approval_request_id,
            "approval_request_id",
        )
        _validate_optional_uuid(
            self.approval_record_id,
            "approval_record_id",
        )
        _validate_optional_uuid(
            self.execution_id,
            "execution_id",
        )

        if self.outcome is not None:
            if type(self.outcome) is not str:
                raise TypeError("outcome must be a string or None.")

            if self.outcome not in AUDIT_OUTCOMES:
                raise ValueError("Unsupported audit outcome.")

        _validate_optional_string(
            self.reason,
            "reason",
            MAX_REASON_LENGTH,
        )
        _validate_optional_string(
            self.policy_version,
            "policy_version",
            MAX_POLICY_VERSION_LENGTH,
        )

        if self.repository_revision is not None:
            if type(self.repository_revision) is not str:
                raise TypeError(
                    "repository_revision must be a string or None."
                )

            if not REVISION_PATTERN.fullmatch(self.repository_revision):
                raise ValueError("Invalid repository revision format.")

        if self.manifest_fingerprint is not None:
            if type(self.manifest_fingerprint) is not str:
                raise TypeError(
                    "manifest_fingerprint must be a string or None."
                )

            if not FINGERPRINT_PATTERN.fullmatch(
                self.manifest_fingerprint
            ):
                raise ValueError("Invalid manifest fingerprint format.")
