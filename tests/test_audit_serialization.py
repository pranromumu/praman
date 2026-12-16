
"""Tests for PRAMAN canonical audit serialization and hashing."""

import json
from datetime import datetime, timezone
from uuid import uuid4

import pytest

from framework.audit.models import AuditEvent
from framework.audit.serialization import (
    ZERO_HASH,
    audit_event_payload,
    calculate_event_hash,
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


def test_event_payload_contains_schema_version():
    payload = audit_event_payload(make_event())

    assert payload["schema_version"] == "1.0"


def test_event_payload_contains_all_declared_fields():
    payload = audit_event_payload(make_event())

    expected = {
        "schema_version",
        "event_id",
        "event_type",
        "occurred_at",
        "actor_subject",
        "identity_provider",
        "approval_request_id",
        "approval_record_id",
        "execution_id",
        "outcome",
        "reason",
        "policy_version",
        "repository_revision",
        "manifest_fingerprint",
    }

    assert set(payload) == expected


def test_event_payload_uses_utc_z_timestamp():
    payload = audit_event_payload(make_event())

    assert payload["occurred_at"] == "2026-12-05T07:00:00.000000Z"


def test_event_payload_preserves_optional_none_values():
    payload = audit_event_payload(
        make_event(
            actor_subject=None,
            identity_provider=None,
            execution_id=None,
        )
    )

    assert payload["actor_subject"] is None
    assert payload["identity_provider"] is None
    assert payload["execution_id"] is None


def test_serialization_is_deterministic():
    event = make_event()

    assert serialize_audit_event(event) == serialize_audit_event(event)


def test_identical_events_have_identical_serialization():
    event_id = str(uuid4())
    request_id = str(uuid4())
    record_id = str(uuid4())

    first = make_event(
        event_id=event_id,
        approval_request_id=request_id,
        approval_record_id=record_id,
    )
    second = make_event(
        event_id=event_id,
        approval_request_id=request_id,
        approval_record_id=record_id,
    )

    assert serialize_audit_event(first) == serialize_audit_event(second)


def test_serialization_is_valid_utf8_json():
    event = make_event(reason="Human approval received.")

    serialized = serialize_audit_event(event)
    decoded = json.loads(serialized.decode("utf-8"))

    assert decoded["reason"] == "Human approval received."


def test_serialization_uses_compact_json():
    serialized = serialize_audit_event(make_event())

    assert b": " not in serialized
    assert b", " not in serialized


def test_serialization_rejects_wrong_event_type():
    with pytest.raises(TypeError, match="AuditEvent"):
        serialize_audit_event(object())


def test_payload_rejects_wrong_event_type():
    with pytest.raises(TypeError, match="AuditEvent"):
        audit_event_payload(object())


def test_canonical_json_rejects_non_dictionary():
    with pytest.raises(TypeError, match="dictionary"):
        canonical_json_bytes([])


def test_canonical_json_sorts_dictionary_keys():
    first = canonical_json_bytes({"b": 2, "a": 1})
    second = canonical_json_bytes({"a": 1, "b": 2})

    assert first == second


def test_canonical_json_rejects_nan():
    with pytest.raises(ValueError, match="canonically serialized"):
        canonical_json_bytes({"value": float("nan")})


def test_initial_hash_uses_zero_hash():
    assert ZERO_HASH == "0" * 64


def test_event_hash_is_deterministic():
    event = make_event()

    first = calculate_event_hash(1, ZERO_HASH, event)
    second = calculate_event_hash(1, ZERO_HASH, event)

    assert first == second
    assert len(first) == 64


def test_event_hash_changes_when_sequence_changes():
    event = make_event()

    first = calculate_event_hash(1, ZERO_HASH, event)
    second = calculate_event_hash(2, ZERO_HASH, event)

    assert first != second


def test_event_hash_changes_when_previous_hash_changes():
    event = make_event()

    first = calculate_event_hash(2, ZERO_HASH, event)
    second = calculate_event_hash(2, "a" * 64, event)

    assert first != second


def test_event_hash_changes_when_event_changes():
    event = make_event()

    changed_event = make_event(
        event_id=event.event_id,
        event_type=event.event_type,
        occurred_at=event.occurred_at,
        actor_subject=event.actor_subject,
        identity_provider=event.identity_provider,
        approval_request_id=event.approval_request_id,
        approval_record_id=event.approval_record_id,
        outcome="rejected",
        policy_version=event.policy_version,
        repository_revision=event.repository_revision,
        manifest_fingerprint=event.manifest_fingerprint,
    )

    first = calculate_event_hash(1, ZERO_HASH, event)
    second = calculate_event_hash(1, ZERO_HASH, changed_event)

    assert first != second


def test_event_hash_rejects_zero_sequence():
    with pytest.raises(ValueError, match="positive integer"):
        calculate_event_hash(0, ZERO_HASH, make_event())


def test_event_hash_rejects_negative_sequence():
    with pytest.raises(ValueError, match="positive integer"):
        calculate_event_hash(-1, ZERO_HASH, make_event())


def test_event_hash_rejects_boolean_sequence():
    with pytest.raises(ValueError, match="positive integer"):
        calculate_event_hash(True, ZERO_HASH, make_event())


def test_event_hash_rejects_invalid_previous_hash():
    with pytest.raises(ValueError, match="SHA-256"):
        calculate_event_hash(1, "invalid", make_event())


def test_event_hash_rejects_uppercase_previous_hash():
    with pytest.raises(ValueError, match="SHA-256"):
        calculate_event_hash(1, "A" * 64, make_event())


def test_event_hash_rejects_non_string_previous_hash():
    with pytest.raises(TypeError, match="previous_hash"):
        calculate_event_hash(1, 123, make_event())


def test_event_hash_rejects_wrong_event_type():
    with pytest.raises(TypeError, match="AuditEvent"):
        calculate_event_hash(1, ZERO_HASH, object())


@pytest.mark.parametrize(
    ("field_name", "invalid_value"),
    [
        ("event_type", "unknown.event"),
        ("outcome", "unknown"),
        ("event_id", "not-a-uuid"),
        ("actor_subject", ""),
        ("repository_revision", "invalid"),
        ("manifest_fingerprint", "invalid"),
    ],
)
def test_serialization_rejects_mutated_invalid_event_fields(
    field_name,
    invalid_value,
):
    event = make_event()

    object.__setattr__(event, field_name, invalid_value)

    with pytest.raises((TypeError, ValueError)):
        serialize_audit_event(event)


@pytest.mark.parametrize(
    ("field_name", "invalid_value"),
    [
        ("event_type", "unknown.event"),
        ("outcome", "unknown"),
        ("event_id", "not-a-uuid"),
        ("actor_subject", ""),
        ("repository_revision", "invalid"),
        ("manifest_fingerprint", "invalid"),
    ],
)
def test_event_hash_rejects_mutated_invalid_event_fields(
    field_name,
    invalid_value,
):
    event = make_event()

    object.__setattr__(event, field_name, invalid_value)

    with pytest.raises((TypeError, ValueError)):
        calculate_event_hash(1, ZERO_HASH, event)

def test_audit_event_round_trip():
    original = make_event()

    serialized = serialize_audit_event(original)
    restored = deserialize_audit_event(serialized)

    assert restored == original
    assert serialize_audit_event(restored) == serialized

def test_deserialization_rejects_non_bytes():
    with pytest.raises(TypeError, match="bytes"):
        deserialize_audit_event("{}")


def test_deserialization_rejects_invalid_utf8():
    with pytest.raises(ValueError, match="Invalid audit event JSON"):
        deserialize_audit_event(b"\xff")


def test_deserialization_rejects_duplicate_json_keys():
    serialized = serialize_audit_event(make_event())

    duplicated = serialized.replace(
        b'"event_id":',
        b'"event_id":"00000000-0000-0000-0000-000000000000",'
        b'"event_id":',
        1,
    )

    with pytest.raises(ValueError, match="Duplicate JSON object key"):
        deserialize_audit_event(duplicated)

def test_deserialization_rejects_missing_fields():
    payload = json.loads(serialize_audit_event(make_event()))
    del payload["actor_subject"]

    serialized = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")

    with pytest.raises(ValueError, match="missing or unknown fields"):
        deserialize_audit_event(serialized)


def test_deserialization_rejects_unknown_fields():
    payload = json.loads(serialize_audit_event(make_event()))
    payload["unexpected"] = "value"

    serialized = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")

    with pytest.raises(ValueError, match="missing or unknown fields"):
        deserialize_audit_event(serialized)


def test_deserialization_rejects_unsupported_schema_version():
    payload = json.loads(serialize_audit_event(make_event()))
    payload["schema_version"] = "99.0"

    serialized = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")

    with pytest.raises(ValueError, match="Unsupported audit event schema"):
        deserialize_audit_event(serialized)

def test_deserialization_rejects_noncanonical_timestamp():
    payload = json.loads(serialize_audit_event(make_event()))
    payload["occurred_at"] = "2026-12-05T07:00:00Z"

    serialized = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")

    with pytest.raises(ValueError, match="canonical UTC"):
        deserialize_audit_event(serialized)


def test_deserialization_rejects_impossible_timestamp():
    payload = json.loads(serialize_audit_event(make_event()))
    payload["occurred_at"] = "2026-99-99T07:00:00.000000Z"

    serialized = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")

    with pytest.raises(ValueError, match="Invalid audit event timestamp"):
        deserialize_audit_event(serialized)


def test_deserialization_rejects_noncanonical_json():
    serialized = serialize_audit_event(make_event())
    noncanonical = b" " + serialized

    with pytest.raises(ValueError, match="not canonical"):
        deserialize_audit_event(noncanonical)