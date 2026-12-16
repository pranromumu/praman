
"""Tests for strict PRAMAN audit event deserialization."""

import json
from datetime import datetime, timezone
from uuid import uuid4

import pytest

from framework.audit.models import AuditEvent
from framework.audit.serialization import (
    audit_event_payload,
    canonical_json_bytes,
    deserialize_audit_event,
    serialize_audit_event,
)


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


def test_deserialization_round_trip():
    event = make_event(reason="Human approval received.")

    restored = deserialize_audit_event(
        serialize_audit_event(event)
    )

    assert restored == event
    assert type(restored) is AuditEvent


def test_deserialization_round_trip_with_optional_fields_empty():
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

    restored = deserialize_audit_event(
        serialize_audit_event(event)
    )

    assert restored == event


def test_deserialization_preserves_canonical_serialization():
    event = make_event()

    serialized = serialize_audit_event(event)
    restored = deserialize_audit_event(serialized)

    assert serialize_audit_event(restored) == serialized


def test_deserialization_rejects_non_bytes():
    with pytest.raises(TypeError, match="bytes"):
        deserialize_audit_event("not bytes")


def test_deserialization_rejects_invalid_utf8():
    with pytest.raises(ValueError, match="Invalid audit event JSON"):
        deserialize_audit_event(b"\xff\xfe")


def test_deserialization_rejects_malformed_json():
    with pytest.raises(ValueError, match="Invalid audit event JSON"):
        deserialize_audit_event(b'{"event_id":')


def test_deserialization_rejects_non_object_json():
    with pytest.raises(ValueError, match="object"):
        deserialize_audit_event(b"[]")


def test_deserialization_rejects_duplicate_keys():
    with pytest.raises(ValueError, match="Duplicate"):
        deserialize_audit_event(
            b'{"event_id":"first","event_id":"second"}'
        )


def test_deserialization_rejects_missing_fields():
    payload = audit_event_payload(make_event())
    del payload["reason"]

    with pytest.raises(ValueError, match="missing or unknown"):
        deserialize_audit_event(canonical_json_bytes(payload))


def test_deserialization_rejects_unknown_fields():
    payload = audit_event_payload(make_event())
    payload["unexpected"] = "value"

    with pytest.raises(ValueError, match="missing or unknown"):
        deserialize_audit_event(canonical_json_bytes(payload))


def test_deserialization_rejects_unsupported_schema_version():
    payload = audit_event_payload(make_event())
    payload["schema_version"] = "2.0"

    with pytest.raises(ValueError, match="schema version"):
        deserialize_audit_event(canonical_json_bytes(payload))


def test_deserialization_rejects_noncanonical_whitespace():
    serialized = serialize_audit_event(make_event())
    decoded = json.loads(serialized.decode("utf-8"))

    noncanonical = json.dumps(decoded, indent=2).encode("utf-8")

    with pytest.raises(ValueError, match="not canonical"):
        deserialize_audit_event(noncanonical)


def test_deserialization_rejects_noncanonical_key_order():
    payload = audit_event_payload(make_event())

    noncanonical = json.dumps(
        payload,
        sort_keys=False,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")

    with pytest.raises(ValueError, match="not canonical"):
        deserialize_audit_event(noncanonical)


@pytest.mark.parametrize(
    "timestamp",
    [
        "2026-12-05T07:00:00Z",
        "2026-12-05T07:00:00.000000+00:00",
        "2026-12-05T09:00:00.000000+02:00",
        "not-a-timestamp",
        "",
    ],
)
def test_deserialization_rejects_noncanonical_timestamp(timestamp):
    payload = audit_event_payload(make_event())
    payload["occurred_at"] = timestamp

    with pytest.raises(ValueError, match="timestamp"):
        deserialize_audit_event(canonical_json_bytes(payload))


def test_deserialization_rejects_impossible_timestamp():
    payload = audit_event_payload(make_event())
    payload["occurred_at"] = "2026-99-99T99:99:99.000000Z"

    with pytest.raises(ValueError, match="timestamp"):
        deserialize_audit_event(canonical_json_bytes(payload))


def test_deserialization_rejects_invalid_event_type():
    payload = audit_event_payload(make_event())
    payload["event_type"] = "execution.arbitrary"

    with pytest.raises(ValueError, match="event type"):
        deserialize_audit_event(canonical_json_bytes(payload))


def test_deserialization_rejects_invalid_outcome():
    payload = audit_event_payload(make_event())
    payload["outcome"] = "maybe"

    with pytest.raises(ValueError, match="outcome"):
        deserialize_audit_event(canonical_json_bytes(payload))


def test_deserialization_rejects_unpaired_actor_identity():
    payload = audit_event_payload(make_event())
    payload["identity_provider"] = None

    with pytest.raises(ValueError, match="supplied together"):
        deserialize_audit_event(canonical_json_bytes(payload))


def test_deserialization_rejects_invalid_repository_revision():
    payload = audit_event_payload(make_event())
    payload["repository_revision"] = "invalid"

    with pytest.raises(ValueError, match="revision"):
        deserialize_audit_event(canonical_json_bytes(payload))


def test_deserialization_rejects_invalid_manifest_fingerprint():
    payload = audit_event_payload(make_event())
    payload["manifest_fingerprint"] = "invalid"

    with pytest.raises(ValueError, match="fingerprint"):
        deserialize_audit_event(canonical_json_bytes(payload))


def test_deserialization_rejects_non_string_event_id():
    payload = audit_event_payload(make_event())
    payload["event_id"] = 123

    with pytest.raises(TypeError, match="event_id"):
        deserialize_audit_event(canonical_json_bytes(payload))


def test_deserialization_rejects_non_string_optional_field():
    payload = audit_event_payload(make_event())
    payload["reason"] = 123

    with pytest.raises(TypeError, match="reason"):
        deserialize_audit_event(canonical_json_bytes(payload))


def test_deserialization_rejects_nonstandard_json_constant():
    serialized = serialize_audit_event(make_event())

    corrupted = serialized.replace(
        b'"reason":null',
        b'"reason":NaN',
    )

    with pytest.raises(ValueError, match="Invalid audit event JSON"):
        deserialize_audit_event(corrupted)
