
"""Canonical serialization for PRAMAN execution authorization records.

Canonical bytes provide deterministic representation and integrity
fingerprints. They do not authenticate records or make storage tamper-proof.
"""

import hashlib
import json
from datetime import datetime

from framework.execution.models import (
    ApprovalConsumption,
    ExecutionManifest,
)


SERIALIZATION_SCHEMA_VERSION = "1.0"
EXECUTION_MANIFEST_SCHEMA_VERSION = "2.0"

_CONSUMPTION_FIELDS = {
    "schema_version",
    "approval_record_id",
    "consumption_id",
    "execution_id",
    "consumed_at",
    "manifest_fingerprint",
    "repository_fingerprint",
    "repository_revision",
    "audit_event_id",
}

_MANIFEST_FIELDS = {
    "schema_version",
    "profile",
    "test_paths",
    "timeout_seconds",
    "repository_fingerprint",
    "repository_revision",
    "environment_fingerprint",
    "policy_version",
}


def _timestamp_to_text(value: datetime) -> str:
    return value.isoformat(timespec="microseconds")


def _timestamp_from_text(value: object) -> datetime:
    if type(value) is not str:
        raise TypeError("consumed_at must be a string.")

    try:
        result = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(
            "consumed_at must be a valid ISO timestamp."
        ) from exc

    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError("consumed_at must be timezone-aware.")

    return result


def _canonical_consumption_payload(
    consumption: ApprovalConsumption,
) -> dict[str, str]:
    if type(consumption) is not ApprovalConsumption:
        raise TypeError(
            "consumption must be an ApprovalConsumption instance."
        )

    # Reconstruct the model so every field is validated again.
    # This detects mutations made through object.__setattr__.
    validated_consumption = ApprovalConsumption(
        approval_record_id=consumption.approval_record_id,
        consumption_id=consumption.consumption_id,
        execution_id=consumption.execution_id,
        consumed_at=consumption.consumed_at,
        manifest_fingerprint=consumption.manifest_fingerprint,
        repository_fingerprint=consumption.repository_fingerprint,
        repository_revision=consumption.repository_revision,
        audit_event_id=consumption.audit_event_id,
    )

    return {
        "schema_version": SERIALIZATION_SCHEMA_VERSION,
        "approval_record_id": validated_consumption.approval_record_id,
        "consumption_id": validated_consumption.consumption_id,
        "execution_id": validated_consumption.execution_id,
        "consumed_at": _timestamp_to_text(
            validated_consumption.consumed_at
        ),
        "manifest_fingerprint": (
            validated_consumption.manifest_fingerprint
        ),
        "repository_fingerprint": (
            validated_consumption.repository_fingerprint
        ),
        "repository_revision": validated_consumption.repository_revision,
        "audit_event_id": validated_consumption.audit_event_id,
    }


def _canonical_json_bytes(payload: dict) -> bytes:
    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def serialize_approval_consumption(
    consumption: ApprovalConsumption,
) -> bytes:
    """Serialize a consumption record into deterministic UTF-8 JSON."""
    return _canonical_json_bytes(
        _canonical_consumption_payload(consumption)
    )


def _reject_duplicate_keys(pairs):
    result = {}

    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON object key.")

        result[key] = value

    return result


def _reject_non_finite_constant(value):
    raise ValueError(f"Non-finite JSON constant is not allowed: {value}")


def _load_canonical_json_object(data: bytes, name: str) -> dict:
    if type(data) is not bytes:
        raise TypeError("data must be bytes.")

    try:
        payload = json.loads(
            data.decode("utf-8"),
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_non_finite_constant,
        )
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{name} is not valid UTF-8 JSON.") from exc

    if type(payload) is not dict:
        raise ValueError(f"{name} must contain a JSON object.")

    return payload


def deserialize_approval_consumption(
    data: bytes,
) -> ApprovalConsumption:
    """Deserialize and strictly validate canonical consumption JSON."""
    payload = _load_canonical_json_object(data, "Consumption data")

    if set(payload) != _CONSUMPTION_FIELDS:
        raise ValueError("Consumption JSON fields are invalid.")

    if payload["schema_version"] != SERIALIZATION_SCHEMA_VERSION:
        raise ValueError("Unsupported consumption serialization version.")

    consumption = ApprovalConsumption(
        approval_record_id=payload["approval_record_id"],
        consumption_id=payload["consumption_id"],
        execution_id=payload["execution_id"],
        consumed_at=_timestamp_from_text(payload["consumed_at"]),
        manifest_fingerprint=payload["manifest_fingerprint"],
        repository_fingerprint=payload["repository_fingerprint"],
        repository_revision=payload["repository_revision"],
        audit_event_id=payload["audit_event_id"],
    )

    if serialize_approval_consumption(consumption) != data:
        raise ValueError("Consumption JSON is not in canonical format.")

    return consumption


def fingerprint_approval_consumption(
    consumption: ApprovalConsumption,
) -> str:
    """Return the SHA-256 fingerprint of canonical consumption bytes."""
    canonical_bytes = serialize_approval_consumption(consumption)

    return hashlib.sha256(canonical_bytes).hexdigest()


def _canonical_manifest_payload(
    manifest: ExecutionManifest,
) -> dict:
    if type(manifest) is not ExecutionManifest:
        raise TypeError(
            "manifest must be an ExecutionManifest instance."
        )

    # Reconstruct the model so every field is validated again.
    # This detects mutations made through object.__setattr__.
    validated_manifest = ExecutionManifest(
        profile=manifest.profile,
        test_paths=manifest.test_paths,
        timeout_seconds=manifest.timeout_seconds,
        repository_fingerprint=manifest.repository_fingerprint,
        repository_revision=manifest.repository_revision,
        environment_fingerprint=manifest.environment_fingerprint,
        policy_version=manifest.policy_version,
    )

    return {
        "schema_version": EXECUTION_MANIFEST_SCHEMA_VERSION,
        "profile": validated_manifest.profile,
        "test_paths": list(validated_manifest.test_paths),
        "timeout_seconds": validated_manifest.timeout_seconds,
        "repository_fingerprint": (
            validated_manifest.repository_fingerprint
        ),
        "repository_revision": validated_manifest.repository_revision,
        "policy_version": validated_manifest.policy_version,
        "environment_fingerprint": (
            validated_manifest.environment_fingerprint
        ),
    }


def serialize_execution_manifest(
    manifest: ExecutionManifest,
) -> bytes:
    """Serialize a manifest into deterministic canonical UTF-8 JSON."""
    return _canonical_json_bytes(_canonical_manifest_payload(manifest))


def deserialize_execution_manifest(
    data: bytes,
) -> ExecutionManifest:
    """Deserialize and strictly validate canonical manifest JSON."""
    payload = _load_canonical_json_object(data, "Manifest data")

    if set(payload) != _MANIFEST_FIELDS:
        raise ValueError("Manifest JSON fields are invalid.")

    if payload["schema_version"] != EXECUTION_MANIFEST_SCHEMA_VERSION:
        raise ValueError("Unsupported manifest serialization version.")

    if type(payload["test_paths"]) is not list:
        raise TypeError("Manifest test_paths must be a JSON array.")

    if any(type(path) is not str for path in payload["test_paths"]):
        raise TypeError("Manifest test path entries must be strings.")

    manifest = ExecutionManifest(
        profile=payload["profile"],
        test_paths=tuple(payload["test_paths"]),
        timeout_seconds=payload["timeout_seconds"],
        repository_fingerprint=payload["repository_fingerprint"],
        repository_revision=payload["repository_revision"],
        policy_version=payload["policy_version"],
        environment_fingerprint=payload["environment_fingerprint"],
    )

    if serialize_execution_manifest(manifest) != data:
        raise ValueError("Manifest JSON is not in canonical format.")

    return manifest


def fingerprint_execution_manifest(
    manifest: ExecutionManifest,
) -> str:
    """Return the SHA-256 fingerprint of canonical manifest bytes."""
    canonical_bytes = serialize_execution_manifest(manifest)

    return hashlib.sha256(canonical_bytes).hexdigest()
