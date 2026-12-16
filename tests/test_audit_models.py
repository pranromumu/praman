
"""Tests for PRAMAN immutable audit event contracts."""

from dataclasses import FrozenInstanceError
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from framework.audit.models import AuditEvent


NOW = datetime(2026, 12, 5, 7, 0, tzinfo=timezone.utc)


def make_event(**overrides):
    values = {
        "event_id": str(uuid4()),
        "event_type": "approval.approved",
        "occurred_at": NOW,
        "actor_subject": "user-123",
        "identity_provider": "test-provider",
        "approval_request_id": str(uuid4()),
        "approval_record_id": str(uuid4()),
        "outcome": "approved",
        "policy_version": "1.0",
        "repository_revision": "a" * 40,
        "manifest_fingerprint": "b" * 64,
    }
    values.update(overrides)
    return AuditEvent(**values)


def test_event_accepts_valid_approval_event():
    event = make_event()

    assert event.event_type == "approval.approved"
    assert event.outcome == "approved"
    assert event.actor_subject == "user-123"
    assert event.identity_provider == "test-provider"


def test_event_accepts_all_supported_event_types():
    event_types = (
        "approval.requested",
        "approval.approved",
        "approval.rejected",
        "execution.authorization_denied",
        "execution.started",
        "execution.completed",
        "execution.failed",
        "policy.violation",
    )

    for event_type in event_types:
        event = make_event(event_type=event_type)
        assert event.event_type == event_type


def test_event_is_immutable():
    event = make_event()

    with pytest.raises(FrozenInstanceError):
        event.outcome = "rejected"


def test_event_rejects_invalid_event_id():
    with pytest.raises(ValueError, match="UUID"):
        make_event(event_id="not-a-uuid")


def test_event_rejects_non_string_event_id():
    with pytest.raises(TypeError, match="UUID string"):
        make_event(event_id=123)


def test_event_rejects_noncanonical_uuid():
    with pytest.raises(ValueError, match="canonical UUID"):
        make_event(event_id=str(uuid4()).upper())


def test_event_rejects_unsupported_event_type():
    with pytest.raises(ValueError, match="Unsupported audit event"):
        make_event(event_type="approval.unknown")


def test_event_rejects_non_string_event_type():
    with pytest.raises(TypeError, match="event_type"):
        make_event(event_type=123)


def test_event_rejects_naive_timestamp():
    with pytest.raises(ValueError, match="timezone-aware"):
        make_event(occurred_at=datetime(2026, 12, 5, 7, 0))


def test_event_rejects_non_utc_timestamp():
    non_utc = datetime(
        2026,
        12,
        5,
        15,
        0,
        tzinfo=timezone(timedelta(hours=8)),
    )

    with pytest.raises(ValueError, match="must use UTC"):
        make_event(occurred_at=non_utc)


def test_event_rejects_non_datetime_timestamp():
    with pytest.raises(TypeError, match="datetime"):
        make_event(occurred_at="2026-12-05T07:00:00Z")


def test_event_rejects_actor_without_identity_provider():
    with pytest.raises(ValueError, match="must be supplied together"):
        make_event(identity_provider=None)


def test_event_rejects_identity_provider_without_actor():
    with pytest.raises(ValueError, match="must be supplied together"):
        make_event(actor_subject=None)


def test_event_rejects_empty_actor():
    with pytest.raises(ValueError, match="cannot be empty"):
        make_event(actor_subject=" ")


def test_event_rejects_oversized_actor():
    with pytest.raises(ValueError, match="maximum length"):
        make_event(actor_subject="a" * 257)


def test_event_rejects_invalid_approval_request_reference():
    with pytest.raises(ValueError, match="approval_request_id"):
        make_event(approval_request_id="invalid")


def test_event_rejects_invalid_approval_record_reference():
    with pytest.raises(ValueError, match="approval_record_id"):
        make_event(approval_record_id="invalid")


def test_event_rejects_invalid_execution_reference():
    with pytest.raises(ValueError, match="execution_id"):
        make_event(execution_id="invalid")


def test_event_rejects_unsupported_outcome():
    with pytest.raises(ValueError, match="Unsupported audit outcome"):
        make_event(outcome="unknown")


def test_event_rejects_non_string_outcome():
    with pytest.raises(TypeError, match="outcome"):
        make_event(outcome=123)


def test_event_rejects_oversized_reason():
    with pytest.raises(ValueError, match="maximum length"):
        make_event(reason="x" * 1001)


def test_event_rejects_empty_reason():
    with pytest.raises(ValueError, match="cannot be empty"):
        make_event(reason=" ")


def test_event_rejects_oversized_policy_version():
    with pytest.raises(ValueError, match="maximum length"):
        make_event(policy_version="v" * 65)


def test_event_rejects_invalid_repository_revision():
    with pytest.raises(ValueError, match="repository revision"):
        make_event(repository_revision="not-a-revision")


def test_event_accepts_sha256_length_repository_revision():
    event = make_event(repository_revision="a" * 64)

    assert event.repository_revision == "a" * 64


def test_event_rejects_invalid_manifest_fingerprint():
    with pytest.raises(ValueError, match="manifest fingerprint"):
        make_event(manifest_fingerprint="invalid")


def test_event_rejects_non_string_manifest_fingerprint():
    with pytest.raises(TypeError, match="manifest_fingerprint"):
        make_event(manifest_fingerprint=123)


def test_event_accepts_optional_metadata():
    event = make_event(
        actor_subject=None,
        identity_provider=None,
        approval_request_id=None,
        approval_record_id=None,
        execution_id=None,
        outcome=None,
        reason=None,
        policy_version=None,
        repository_revision=None,
        manifest_fingerprint=None,
    )

    assert event.actor_subject is None
    assert event.execution_id is None
    assert event.outcome is None


def test_event_rejects_non_string_reason():
    with pytest.raises(TypeError, match="reason"):
        make_event(reason=123)
