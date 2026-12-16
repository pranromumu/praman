
import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from framework.execution.models import (
    ApprovalConsumption,
    ExecutionManifest,
)
from framework.execution.serialization import (
    EXECUTION_MANIFEST_SCHEMA_VERSION,
    SERIALIZATION_SCHEMA_VERSION,
    deserialize_approval_consumption,
    deserialize_execution_manifest,
    fingerprint_approval_consumption,
    fingerprint_execution_manifest,
    serialize_approval_consumption,
    serialize_execution_manifest,
)


NOW = datetime(2026, 12, 6, 8, 0, tzinfo=timezone.utc)
FINGERPRINT_A = "a" * 64
FINGERPRINT_B = "b" * 64
REVISION = "c" * 40


def make_consumption(**overrides):
    values = {
        "approval_record_id": str(uuid4()),
        "consumption_id": str(uuid4()),
        "execution_id": str(uuid4()),
        "consumed_at": NOW,
        "manifest_fingerprint": FINGERPRINT_A,
        "repository_fingerprint": FINGERPRINT_B,
        "repository_revision": REVISION,
        "audit_event_id": str(uuid4()),
    }
    values.update(overrides)
    return ApprovalConsumption(**values)


def test_serialization_is_deterministic():
    consumption = make_consumption()

    first = serialize_approval_consumption(consumption)
    second = serialize_approval_consumption(consumption)

    assert first == second


def test_serialization_returns_utf8_bytes():
    consumption = make_consumption()

    result = serialize_approval_consumption(consumption)

    assert type(result) is bytes
    assert result.decode("utf-8")


def test_round_trip_preserves_consumption():
    consumption = make_consumption()

    restored = deserialize_approval_consumption(
        serialize_approval_consumption(consumption)
    )

    assert restored == consumption


def test_serialized_payload_contains_schema_version():
    consumption = make_consumption()

    payload = json.loads(serialize_approval_consumption(consumption))

    assert payload["schema_version"] == SERIALIZATION_SCHEMA_VERSION


def test_fingerprint_is_deterministic():
    consumption = make_consumption()

    assert (
        fingerprint_approval_consumption(consumption)
        == fingerprint_approval_consumption(consumption)
    )


def test_fingerprint_is_sha256_hex():
    result = fingerprint_approval_consumption(make_consumption())

    assert len(result) == 64
    assert all(character in "0123456789abcdef" for character in result)


def test_changed_consumption_produces_different_fingerprint():
    consumption = make_consumption()
    changed = make_consumption(
        approval_record_id=consumption.approval_record_id,
        consumption_id=consumption.consumption_id,
        execution_id=consumption.execution_id,
        consumed_at=consumption.consumed_at + timedelta(seconds=1),
        audit_event_id=consumption.audit_event_id,
    )

    assert fingerprint_approval_consumption(consumption) != (
        fingerprint_approval_consumption(changed)
    )


def test_serialization_rejects_wrong_type():
    with pytest.raises(TypeError):
        serialize_approval_consumption(object())


def test_deserialization_rejects_wrong_input_type():
    with pytest.raises(TypeError):
        deserialize_approval_consumption("{}")


@pytest.mark.parametrize(
    "payload",
    [
        b"",
        b"{",
        b"\xff",
        b"[]",
        b"null",
        b'"text"',
    ],
)
def test_deserialization_rejects_invalid_json(payload):
    with pytest.raises((ValueError, TypeError)):
        deserialize_approval_consumption(payload)


def test_deserialization_rejects_duplicate_keys():
    consumption = make_consumption()
    payload = serialize_approval_consumption(consumption).decode("utf-8")
    duplicate_payload = payload.replace(
        '"schema_version":"1.0"',
        '"schema_version":"1.0","schema_version":"1.0"',
    ).encode("utf-8")

    with pytest.raises(ValueError, match="Duplicate"):
        deserialize_approval_consumption(duplicate_payload)


def test_deserialization_rejects_unknown_fields():
    consumption = make_consumption()
    payload = json.loads(serialize_approval_consumption(consumption))
    payload["unexpected"] = "value"

    with pytest.raises(ValueError, match="fields"):
        deserialize_approval_consumption(
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        )


def test_deserialization_rejects_missing_fields():
    consumption = make_consumption()
    payload = json.loads(serialize_approval_consumption(consumption))
    del payload["audit_event_id"]

    with pytest.raises(ValueError, match="fields"):
        deserialize_approval_consumption(
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        )


def test_deserialization_rejects_unsupported_schema_version():
    consumption = make_consumption()
    payload = json.loads(serialize_approval_consumption(consumption))
    payload["schema_version"] = "999.0"

    with pytest.raises(ValueError, match="version"):
        deserialize_approval_consumption(
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        )


def test_deserialization_rejects_noncanonical_json():
    consumption = make_consumption()
    payload = json.dumps(
        json.loads(serialize_approval_consumption(consumption)),
        indent=2,
    ).encode("utf-8")

    with pytest.raises(ValueError, match="canonical"):
        deserialize_approval_consumption(payload)


def test_deserialization_rejects_non_finite_constants():
    consumption = make_consumption()
    payload = serialize_approval_consumption(consumption).decode("utf-8")
    payload = payload.replace(
        '"schema_version":"1.0"',
        '"schema_version":NaN',
    ).encode("utf-8")

    with pytest.raises(ValueError, match="Non-finite"):
        deserialize_approval_consumption(payload)


def test_deserialization_rejects_naive_timestamp():
    consumption = make_consumption()
    payload = json.loads(serialize_approval_consumption(consumption))
    payload["consumed_at"] = "2026-12-06T08:00:00"

    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")

    with pytest.raises(ValueError, match="timezone-aware"):
        deserialize_approval_consumption(encoded)


def test_deserialization_rejects_invalid_timestamp():
    consumption = make_consumption()
    payload = json.loads(serialize_approval_consumption(consumption))
    payload["consumed_at"] = "not-a-timestamp"

    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")

    with pytest.raises(ValueError, match="ISO timestamp"):
        deserialize_approval_consumption(encoded)

def make_manifest(**overrides):
    values = {
        "profile": "pytest",
        "test_paths": (
            "tests/test_approval.py",
            "tests/test_execution.py",
        ),
        "timeout_seconds": 300,
        "repository_fingerprint": FINGERPRINT_B,
        "repository_revision": REVISION,
        "environment_fingerprint": "d" * 64,
        "policy_version": "1.0",
    }
    values.update(overrides)
    return ExecutionManifest(**values)


def test_manifest_serialization_is_deterministic():
    manifest = make_manifest()

    assert serialize_execution_manifest(manifest) == (
        serialize_execution_manifest(manifest)
    )


def test_manifest_serialization_returns_utf8_bytes():
    result = serialize_execution_manifest(make_manifest())

    assert type(result) is bytes
    assert result.decode("utf-8")


def test_manifest_round_trip_preserves_manifest():
    manifest = make_manifest()

    restored = deserialize_execution_manifest(
        serialize_execution_manifest(manifest)
    )

    assert restored == manifest
    assert type(restored.test_paths) is tuple


def test_manifest_serialization_contains_independent_schema_version():
    payload = json.loads(
        serialize_execution_manifest(make_manifest())
    )

    assert (
        payload["schema_version"]
        == EXECUTION_MANIFEST_SCHEMA_VERSION
    )
    assert EXECUTION_MANIFEST_SCHEMA_VERSION == "2.0"
    assert SERIALIZATION_SCHEMA_VERSION == "1.0"


def test_manifest_serialization_uses_json_array_for_test_paths():
    payload = json.loads(
        serialize_execution_manifest(make_manifest())
    )

    assert payload["test_paths"] == [
        "tests/test_approval.py",
        "tests/test_execution.py",
    ]


def test_manifest_fingerprint_is_deterministic():
    manifest = make_manifest()

    assert fingerprint_execution_manifest(manifest) == (
        fingerprint_execution_manifest(manifest)
    )


def test_manifest_fingerprint_is_sha256_hex():
    result = fingerprint_execution_manifest(make_manifest())

    assert len(result) == 64
    assert all(character in "0123456789abcdef" for character in result)


def test_changed_manifest_produces_different_fingerprint():
    manifest = make_manifest()
    changed = make_manifest(timeout_seconds=301)

    assert fingerprint_execution_manifest(manifest) != (
        fingerprint_execution_manifest(changed)
    )

def test_changed_environment_produces_different_manifest_fingerprint():
    manifest = make_manifest()
    changed = make_manifest(environment_fingerprint="e" * 64)

    assert fingerprint_execution_manifest(manifest) != (
        fingerprint_execution_manifest(changed)
    )

def test_manifest_serialization_rejects_wrong_type():
    with pytest.raises(TypeError):
        serialize_execution_manifest(object())


def test_manifest_deserialization_rejects_wrong_input_type():
    with pytest.raises(TypeError):
        deserialize_execution_manifest("{}")


@pytest.mark.parametrize(
    "payload",
    [
        b"",
        b"{",
        b"\xff",
        b"[]",
        b"null",
        b'"text"',
    ],
)
def test_manifest_deserialization_rejects_invalid_json(payload):
    with pytest.raises((ValueError, TypeError)):
        deserialize_execution_manifest(payload)


def test_manifest_deserialization_rejects_duplicate_keys():
    payload = serialize_execution_manifest(make_manifest()).decode("utf-8")
    duplicate_payload = payload.replace(
        '"schema_version":"2.0"',
        '"schema_version":"2.0","schema_version":"2.0"',
    ).encode("utf-8")

    with pytest.raises(ValueError, match="Duplicate"):
        deserialize_execution_manifest(duplicate_payload)


def test_manifest_deserialization_rejects_unknown_fields():
    payload = json.loads(serialize_execution_manifest(make_manifest()))
    payload["unexpected"] = "value"

    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")

    with pytest.raises(ValueError, match="fields"):
        deserialize_execution_manifest(encoded)


def test_manifest_deserialization_rejects_missing_fields():
    payload = json.loads(serialize_execution_manifest(make_manifest()))
    del payload["policy_version"]

    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")

    with pytest.raises(ValueError, match="fields"):
        deserialize_execution_manifest(encoded)


def test_manifest_deserialization_rejects_unsupported_schema_version():
    payload = json.loads(serialize_execution_manifest(make_manifest()))
    payload["schema_version"] = "999.0"

    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")

    with pytest.raises(ValueError, match="version"):
        deserialize_execution_manifest(encoded)


def test_manifest_deserialization_rejects_noncanonical_json():
    payload = json.dumps(
        json.loads(serialize_execution_manifest(make_manifest())),
        indent=2,
    ).encode("utf-8")

    with pytest.raises(ValueError, match="canonical"):
        deserialize_execution_manifest(payload)


def test_manifest_deserialization_rejects_non_finite_constants():
    payload = serialize_execution_manifest(make_manifest()).decode("utf-8")
    payload = payload.replace(
        '"timeout_seconds":300',
        '"timeout_seconds":NaN',
    ).encode("utf-8")

    with pytest.raises(ValueError, match="Non-finite"):
        deserialize_execution_manifest(payload)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("profile", "shell"),
        ("test_paths", "tests/test_one.py"),
        ("timeout_seconds", True),
        ("timeout_seconds", 0),
        ("repository_fingerprint", "invalid"),
        ("repository_revision", "invalid"),
        ("environment_fingerprint", "invalid"),
        ("policy_version", ""),
    ],
)
def test_manifest_deserialization_rejects_invalid_field_values(
    field,
    value,
):
    payload = json.loads(serialize_execution_manifest(make_manifest()))
    payload[field] = value

    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")

    with pytest.raises((TypeError, ValueError)):
        deserialize_execution_manifest(encoded)


def test_manifest_deserialization_rejects_non_string_test_paths():
    payload = json.loads(serialize_execution_manifest(make_manifest()))
    payload["test_paths"] = ["tests/test_one.py", 123]

    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")

    with pytest.raises(TypeError, match="test path"):
        deserialize_execution_manifest(encoded)

@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("profile", "arbitrary"),
        ("test_paths", ("tests/../outside.py",)),
        ("timeout_seconds", True),
        ("repository_fingerprint", "invalid"),
        ("repository_revision", "invalid"),
        ("environment_fingerprint", "invalid"),
        ("policy_version", ""),
    ],
)
def test_manifest_serialization_revalidates_after_frozen_model_bypass(
    field,
    value,
):
    manifest = make_manifest()

    object.__setattr__(manifest, field, value)

    with pytest.raises((TypeError, ValueError)):
        serialize_execution_manifest(manifest)

    with pytest.raises((TypeError, ValueError)):
        fingerprint_execution_manifest(manifest)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("approval_record_id", "not-a-uuid"),
        ("consumption_id", "not-a-uuid"),
        ("execution_id", "not-a-uuid"),
        ("consumed_at", datetime(2026, 12, 6, 8, 0)),
        ("manifest_fingerprint", "invalid"),
        ("repository_fingerprint", "invalid"),
        ("repository_revision", "invalid"),
        ("audit_event_id", "not-a-uuid"),
    ],
)
def test_consumption_serialization_revalidates_after_frozen_model_bypass(
    field,
    value,
):
    consumption = make_consumption()

    object.__setattr__(consumption, field, value)

    with pytest.raises((TypeError, ValueError)):
        serialize_approval_consumption(consumption)

    with pytest.raises((TypeError, ValueError)):
        fingerprint_approval_consumption(consumption)