
"""Canonical serialization for PRAMAN approval records.

Approval serialization preserves the complete request, decision, and
descriptive approver identity metadata.

Canonical bytes provide deterministic representation and integrity
fingerprints. They do not authenticate the approver or authorize execution.
"""

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any

from framework.approval.models import (
    ApprovalDecision,
    ApprovalRecord,
    ApprovalRequest,
    validated_approval_record,
)


_TIMESTAMP_PATTERN = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z$"
)

_RECORD_FIELDS = frozenset(
    {
        "schema_version",
        "record_id",
        "approval_request",
        "decision",
        "approver_subject",
        "identity_provider",
    }
)

_REQUEST_FIELDS = frozenset(
    {
        "request_id",
        "request_fingerprint",
        "plan_fingerprint",
        "repository_fingerprint",
        "repository_revision",
        "execution_manifest_fingerprint",
        "policy_version",
        "created_at",
        "expires_at",
    }
)

_DECISION_FIELDS = frozenset(
    {
        "decision",
        "decided_at",
        "reason",
    }
)

APPROVAL_RECORD_SCHEMA_VERSION = "1.0"


def _format_timestamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(
        timespec="microseconds"
    ).replace("+00:00", "Z")


def _parse_timestamp(value: object, field_name: str) -> datetime:
    if (
        type(value) is not str
        or not _TIMESTAMP_PATTERN.fullmatch(value)
    ):
        raise ValueError(
            f"{field_name} must be a canonical UTC timestamp."
        )

    try:
        return datetime.strptime(
            value,
            "%Y-%m-%dT%H:%M:%S.%fZ",
        ).replace(tzinfo=timezone.utc)
    except ValueError as exc:
        raise ValueError(f"{field_name} is invalid.") from exc


def _canonical_json_bytes(value: dict[str, Any]) -> bytes:
    if type(value) is not dict:
        raise TypeError("value must be an exact dictionary.")

    try:
        encoded = json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
            allow_nan=False,
        )
        return encoded.encode("utf-8")
    except (TypeError, ValueError, UnicodeEncodeError) as exc:
        raise ValueError(
            "Approval record cannot be canonically serialized."
        ) from exc


def approval_record_payload(record: ApprovalRecord) -> dict[str, Any]:
    """Convert an exact ApprovalRecord into canonical JSON data."""
    if type(record) is not ApprovalRecord:
        raise TypeError("record must be an exact ApprovalRecord.")

    record = validated_approval_record(record)

    request = record.approval_request
    decision = record.decision

    return {
        "schema_version": APPROVAL_RECORD_SCHEMA_VERSION,
        "record_id": record.record_id,
        "approval_request": {
            "request_id": request.request_id,
            "request_fingerprint": request.request_fingerprint,
            "plan_fingerprint": request.plan_fingerprint,
            "repository_fingerprint": request.repository_fingerprint,
            "repository_revision": request.repository_revision,
            "execution_manifest_fingerprint": (
                request.execution_manifest_fingerprint
            ),
            "policy_version": request.policy_version,
            "created_at": _format_timestamp(request.created_at),
            "expires_at": _format_timestamp(request.expires_at),
        },
        "decision": {
            "decision": decision.decision,
            "decided_at": _format_timestamp(decision.decided_at),
            "reason": decision.reason,
        },
        "approver_subject": record.approver_subject,
        "identity_provider": record.identity_provider,
    }


def serialize_approval_record(record: ApprovalRecord) -> bytes:
    """Serialize a complete approval record into canonical UTF-8 JSON."""
    return _canonical_json_bytes(approval_record_payload(record))


def fingerprint_approval_record(record: ApprovalRecord) -> str:
    """Return the SHA-256 fingerprint of canonical approval record bytes."""
    return hashlib.sha256(
        serialize_approval_record(record)
    ).hexdigest()


class _DuplicateJSONKeyError(ValueError):
    """Raised when a JSON object contains a duplicate key."""


def _reject_duplicate_json_keys(
    pairs: list[tuple[str, Any]],
) -> dict[str, Any]:
    result = {}

    for key, value in pairs:
        if key in result:
            raise _DuplicateJSONKeyError(
                "Duplicate JSON object key."
            )

        result[key] = value

    return result


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"Unsupported JSON constant: {value}.")


def deserialize_approval_record(serialized: bytes) -> ApprovalRecord:
    """Strictly reconstruct an ApprovalRecord from canonical JSON bytes."""
    if type(serialized) is not bytes:
        raise TypeError("serialized must be bytes.")

    try:
        payload = json.loads(
            serialized.decode("utf-8", errors="strict"),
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
        raise ValueError("Invalid approval record JSON.") from exc

    if type(payload) is not dict:
        raise ValueError("Approval record JSON must contain an object.")

    if set(payload) != _RECORD_FIELDS:
        raise ValueError(
            "Approval record JSON has missing or unknown fields."
        )

    if payload["schema_version"] != APPROVAL_RECORD_SCHEMA_VERSION:
        raise ValueError("Unsupported approval record schema version.")

    request_data = payload["approval_request"]
    decision_data = payload["decision"]

    if (
        type(request_data) is not dict
        or set(request_data) != _REQUEST_FIELDS
    ):
        raise ValueError(
            "Approval request JSON has missing or unknown fields."
        )

    if (
        type(decision_data) is not dict
        or set(decision_data) != _DECISION_FIELDS
    ):
        raise ValueError(
            "Approval decision JSON has missing or unknown fields."
        )

    request_values = dict(request_data)
    request_values["created_at"] = _parse_timestamp(
        request_values["created_at"],
        "created_at",
    )
    request_values["expires_at"] = _parse_timestamp(
        request_values["expires_at"],
        "expires_at",
    )

    decision_values = dict(decision_data)
    decision_values["decided_at"] = _parse_timestamp(
        decision_values["decided_at"],
        "decided_at",
    )

    request = ApprovalRequest(**request_values)
    decision = ApprovalDecision(**decision_values)

    record = ApprovalRecord(
        record_id=payload["record_id"],
        approval_request=request,
        decision=decision,
        approver_subject=payload["approver_subject"],
        identity_provider=payload["identity_provider"],
    )

    if serialize_approval_record(record) != serialized:
        raise ValueError(
            "Approval record JSON is not canonical."
        )

    return record
