
"""Canonical serialization and hashing for PRAMAN audit events.

Canonical serialization ensures that equivalent audit events produce
identical bytes and cryptographic fingerprints.

Hashing provides integrity evidence. It does not authenticate the
event creator or prevent an attacker from rewriting an entire journal.
"""

import hashlib
import json
import math
import re

from datetime import datetime, timezone
from typing import Any

from framework.audit.models import (
    AUDIT_SCHEMA_VERSION,
    AuditEvent,
)


ZERO_HASH = "0" * 64
HASH_PATTERN = re.compile(r"^[a-f0-9]{64}$")

_TIMESTAMP_PATTERN = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z$"
)

_EVENT_PAYLOAD_FIELDS = frozenset(
    {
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
)



def _validated_audit_event(event: AuditEvent) -> AuditEvent:
    """Reconstruct an event to revalidate all fields at trust boundaries."""
    if type(event) is not AuditEvent:
        raise TypeError("event must be an exact AuditEvent.")

    return AuditEvent(
        event_id=event.event_id,
        event_type=event.event_type,
        occurred_at=event.occurred_at,
        actor_subject=event.actor_subject,
        identity_provider=event.identity_provider,
        approval_request_id=event.approval_request_id,
        approval_record_id=event.approval_record_id,
        execution_id=event.execution_id,
        outcome=event.outcome,
        reason=event.reason,
        policy_version=event.policy_version,
        repository_revision=event.repository_revision,
        manifest_fingerprint=event.manifest_fingerprint,
    )


def audit_event_payload(event: AuditEvent) -> dict[str, Any]:
    """Convert a revalidated AuditEvent into its canonical data structure."""
    validated_event = _validated_audit_event(event)

    occurred_at = validated_event.occurred_at.astimezone(timezone.utc)

    return {
        "schema_version": AUDIT_SCHEMA_VERSION,
        "event_id": validated_event.event_id,
        "event_type": validated_event.event_type,
        "occurred_at": occurred_at.isoformat(
            timespec="microseconds"
        ).replace("+00:00", "Z"),
        "actor_subject": validated_event.actor_subject,
        "identity_provider": validated_event.identity_provider,
        "approval_request_id": validated_event.approval_request_id,
        "approval_record_id": validated_event.approval_record_id,
        "execution_id": validated_event.execution_id,
        "outcome": validated_event.outcome,
        "reason": validated_event.reason,
        "policy_version": validated_event.policy_version,
        "repository_revision": validated_event.repository_revision,
        "manifest_fingerprint": validated_event.manifest_fingerprint,
    }


def _validate_json_value(value: Any) -> None:
    """Reject values outside the strict JSON types used by audit data."""
    pending = [value]

    while pending:
        current = pending.pop()

        if type(current) is dict:
            for key, item in current.items():
                if type(key) is not str:
                    raise TypeError("JSON object keys must be strings.")

                pending.append(item)

        elif type(current) is list:
            pending.extend(current)

        elif type(current) is float:
            if not math.isfinite(current):
                raise ValueError(
                    "Non-finite numbers cannot be canonically serialized."
                )

        elif type(current) in (str, int, bool) or current is None:
            continue

        else:
            raise TypeError("Value contains an unsupported JSON type.")


def canonical_json_bytes(value: dict[str, Any]) -> bytes:
    """Encode a strict JSON object deterministically as UTF-8 bytes."""
    if type(value) is not dict:
        raise TypeError("value must be an exact dictionary.")

    _validate_json_value(value)

    try:
        serialized = json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
            allow_nan=False,
        )
    except (TypeError, ValueError, RecursionError) as exc:
        raise ValueError("Value cannot be canonically serialized.") from exc

    return serialized.encode("utf-8")


def serialize_audit_event(event: AuditEvent) -> bytes:
    """Return deterministic canonical bytes for an audit event."""
    return canonical_json_bytes(audit_event_payload(event))

class _DuplicateJSONKeyError(ValueError):
    """Raised when a JSON object contains a duplicate key."""
def _reject_duplicate_json_keys(pairs: list[tuple[str, Any]]) -> dict:
    """Reject duplicate keys instead of silently keeping the last value."""
    result = {}

    for key, value in pairs:
        if key in result:
            raise _DuplicateJSONKeyError("Duplicate JSON object key.")

        result[key] = value

    return result


def _reject_json_constant(value: str) -> None:
    """Reject non-standard JSON constants such as NaN and Infinity."""
    raise ValueError(f"Unsupported JSON constant: {value}.")


def deserialize_audit_event(serialized: bytes) -> AuditEvent:
    """Reconstruct and strictly validate an event from canonical JSON bytes.

    Only the exact canonical representation emitted by
    serialize_audit_event is accepted.
    """
    if type(serialized) is not bytes:
        raise TypeError("serialized must be bytes.")

    try:
        decoded = serialized.decode("utf-8", errors="strict")

        payload = json.loads(
            decoded,
            object_pairs_hook=_reject_duplicate_json_keys,
            parse_constant=_reject_json_constant,
        )
    except _DuplicateJSONKeyError:
        raise
    except (
        UnicodeDecodeError,
        json.JSONDecodeError,
        ValueError,
        RecursionError,
    ) as exc:
        raise ValueError("Invalid audit event JSON.") from exc

    if type(payload) is not dict:
        raise ValueError("Audit event JSON must contain an object.")

    if set(payload) != _EVENT_PAYLOAD_FIELDS:
        raise ValueError("Audit event JSON has missing or unknown fields.")

    if payload["schema_version"] != AUDIT_SCHEMA_VERSION:
        raise ValueError("Unsupported audit event schema version.")

    timestamp = payload["occurred_at"]

    if (
        type(timestamp) is not str
        or not _TIMESTAMP_PATTERN.fullmatch(timestamp)
    ):
        raise ValueError("Audit event timestamp is not canonical UTC.")

    try:
        occurred_at = datetime.strptime(
            timestamp,
            "%Y-%m-%dT%H:%M:%S.%fZ",
        ).replace(tzinfo=timezone.utc)
    except ValueError as exc:
        raise ValueError("Invalid audit event timestamp.") from exc

    event_values = {
        key: value
        for key, value in payload.items()
        if key != "schema_version"
    }

    event_values["occurred_at"] = occurred_at

    event = AuditEvent(**event_values)

    if serialize_audit_event(event) != serialized:
        raise ValueError("Audit event JSON is not canonical.")

    return event


def calculate_event_hash(
    sequence: int,
    previous_hash: str,
    event: AuditEvent,
) -> str:
    """Calculate the SHA-256 hash for one linked audit event.

    The sequence number and previous event hash are included in the
    hashed structure, so changing the order or linkage changes the hash.
    """
    if type(sequence) is not int or sequence < 1:
        raise ValueError("sequence must be a positive integer.")

    if type(previous_hash) is not str:
        raise TypeError("previous_hash must be a string.")

    if not HASH_PATTERN.fullmatch(previous_hash):
        raise ValueError("previous_hash must be a lowercase SHA-256 hash.")

    if type(event) is not AuditEvent:
        raise TypeError("event must be an exact AuditEvent.")

    envelope = {
        "sequence": sequence,
        "previous_hash": previous_hash,
        "event": audit_event_payload(event),
    }

    return hashlib.sha256(canonical_json_bytes(envelope)).hexdigest()
