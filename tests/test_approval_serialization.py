
"""Tests for canonical PRAMAN approval record serialization."""

import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from framework.approval.models import (
    ApprovalDecision,
    ApprovalRecord,
    ApprovalRequest,
)
from framework.approval.serialization import (
    APPROVAL_RECORD_SCHEMA_VERSION,
    deserialize_approval_record,
    fingerprint_approval_record,
    serialize_approval_record,
)


NOW = datetime(2026, 12, 5, 10, 0, tzinfo=timezone.utc)


def make_record():
    request = ApprovalRequest(
        request_id=str(uuid4()),
        request_fingerprint="a" * 64,
        plan_fingerprint="b" * 64,
        repository_fingerprint="c" * 64,
        repository_revision="d" * 40,
        execution_manifest_fingerprint="e" * 64,
        policy_version="1.0",
        created_at=NOW - timedelta(minutes=2),
        expires_at=NOW + timedelta(minutes=13),
    )

    decision = ApprovalDecision(
        decision="approved",
        decided_at=NOW,
        reason="Reviewed and approved.",
    )

    return ApprovalRecord(
        record_id=str(uuid4()),
        approval_request=request,
        decision=decision,
        approver_subject="human-reviewer-001",
        identity_provider="test-provider",
    )


def test_approval_record_round_trip():
    original = make_record()

    serialized = serialize_approval_record(original)
    restored = deserialize_approval_record(serialized)

    assert restored == original


def test_serialization_is_deterministic():
    record = make_record()

    first = serialize_approval_record(record)
    second = serialize_approval_record(record)

    assert first == second


def test_serialized_record_uses_expected_schema_version():
    record = make_record()

    payload = json.loads(serialize_approval_record(record))

    assert payload["schema_version"] == APPROVAL_RECORD_SCHEMA_VERSION
    assert payload["schema_version"] == "1.0"


def test_fingerprint_is_stable_and_sha256_sized():
    record = make_record()

    first = fingerprint_approval_record(record)
    second = fingerprint_approval_record(record)

    assert first == second
    assert len(first) == 64
    assert all(character in "0123456789abcdef" for character in first)


def test_fingerprint_changes_when_record_content_changes():
    record = make_record()

    changed = ApprovalRecord(
        record_id=record.record_id,
        approval_request=record.approval_request,
        decision=ApprovalDecision(
            decision="approved",
            decided_at=record.decision.decided_at,
            reason="Different approval reason.",
        ),
        approver_subject=record.approver_subject,
        identity_provider=record.identity_provider,
    )

    assert fingerprint_approval_record(changed) != (
        fingerprint_approval_record(record)
    )


def test_deserialization_rejects_non_bytes():
    with pytest.raises(TypeError, match="bytes"):
        deserialize_approval_record("{}")


def test_deserialization_rejects_invalid_utf8():
    with pytest.raises(ValueError, match="Invalid approval record JSON"):
        deserialize_approval_record(b"\xff")


def test_deserialization_rejects_duplicate_json_keys():
    serialized = serialize_approval_record(make_record())

    duplicated = serialized.replace(
        b'"record_id":',
        b'"record_id":"00000000-0000-0000-0000-000000000000",'
        b'"record_id":',
        1,
    )

    with pytest.raises(ValueError, match="Duplicate JSON object key"):
        deserialize_approval_record(duplicated)


def test_deserialization_rejects_missing_top_level_fields():
    payload = json.loads(serialize_approval_record(make_record()))
    del payload["approver_subject"]

    serialized = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")

    with pytest.raises(ValueError, match="missing or unknown fields"):
        deserialize_approval_record(serialized)


def test_deserialization_rejects_unknown_top_level_fields():
    payload = json.loads(serialize_approval_record(make_record()))
    payload["unexpected"] = "value"

    serialized = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")

    with pytest.raises(ValueError, match="missing or unknown fields"):
        deserialize_approval_record(serialized)


def test_deserialization_rejects_unknown_request_fields():
    payload = json.loads(serialize_approval_record(make_record()))
    payload["approval_request"]["unexpected"] = "value"

    serialized = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")

    with pytest.raises(ValueError, match="Approval request JSON"):
        deserialize_approval_record(serialized)


def test_deserialization_rejects_unknown_decision_fields():
    payload = json.loads(serialize_approval_record(make_record()))
    payload["decision"]["unexpected"] = "value"

    serialized = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")

    with pytest.raises(ValueError, match="Approval decision JSON"):
        deserialize_approval_record(serialized)


def test_deserialization_rejects_unsupported_schema_version():
    payload = json.loads(serialize_approval_record(make_record()))
    payload["schema_version"] = "99.0"

    serialized = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")

    with pytest.raises(ValueError, match="Unsupported approval record"):
        deserialize_approval_record(serialized)


def test_deserialization_rejects_noncanonical_json():
    serialized = serialize_approval_record(make_record())
    noncanonical = b" " + serialized

    with pytest.raises(ValueError, match="not canonical"):
        deserialize_approval_record(noncanonical)


def test_deserialization_rejects_malformed_timestamp():
    payload = json.loads(serialize_approval_record(make_record()))
    payload["approval_request"]["created_at"] = "2026-12-05T10:00:00Z"

    serialized = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")

    with pytest.raises(ValueError, match="canonical UTC timestamp"):
        deserialize_approval_record(serialized)


def test_deserialization_rejects_impossible_timestamp():
    payload = json.loads(serialize_approval_record(make_record()))
    payload["decision"]["decided_at"] = "2026-99-99T10:00:00.000000Z"

    serialized = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")

    with pytest.raises(ValueError, match="is invalid"):
        deserialize_approval_record(serialized)


def test_modified_record_changes_fingerprint():
    original = make_record()
    serialized = serialize_approval_record(original)

    modified_bytes = serialized.replace(
        b"human-reviewer-001",
        b"human-reviewer-002",
    )

    restored = deserialize_approval_record(modified_bytes)

    assert restored.approver_subject == "human-reviewer-002"
    assert fingerprint_approval_record(restored) != (
        fingerprint_approval_record(original)
    )


def test_serialization_rejects_mutated_approval_request():
    record = make_record()
    object.__setattr__(
        record.approval_request,
        "request_fingerprint",
        "invalid",
    )

    with pytest.raises(ValueError):
        serialize_approval_record(record)


def test_serialization_rejects_mutated_approval_decision():
    record = make_record()
    object.__setattr__(record.decision, "decision", "pending")

    with pytest.raises(ValueError):
        serialize_approval_record(record)


def test_serialization_rejects_mutated_nested_record():
    record = make_record()
    object.__setattr__(record, "approver_subject", "")

    with pytest.raises(ValueError):
        serialize_approval_record(record)


def test_serialization_rejects_mutated_nested_model_type():
    record = make_record()
    object.__setattr__(record, "approval_request", object())

    with pytest.raises(TypeError):
        serialize_approval_record(record)
