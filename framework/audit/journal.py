
"""Bounded, thread-safe in-memory audit journal for PRAMAN.

The journal maintains an ordered SHA-256 hash chain and supports
atomic in-memory storage of approval records with their audit events.

This implementation provides in-process integrity verification only.
It does not provide durable storage, authenticated authorship, or
protection against an attacker who can rewrite the entire process state.
"""

from dataclasses import dataclass
from copy import copy
from threading import RLock

from framework.approval.models import ApprovalRecord
from framework.approval.serialization import (
    fingerprint_approval_record,
    serialize_approval_record,
)
from framework.audit.approval_validation import validate_approval_event
from framework.audit.models import AuditEvent
from framework.audit.serialization import (
    ZERO_HASH,
    calculate_event_hash,
    deserialize_audit_event,
    serialize_audit_event,
)
from framework.audit.verification import verify_audit_entries


DEFAULT_MAX_EVENTS = 100_000
MAX_ALLOWED_EVENTS = 1_000_000


@dataclass(frozen=True)
class AuditEntry:
    """One immutable entry in the audit hash chain."""

    sequence: int
    event: AuditEvent
    previous_hash: str
    event_hash: str

def _copy_audit_entry(entry: AuditEntry) -> AuditEntry:
    """Return an independent copy without hiding existing corruption."""
    if type(entry) is not AuditEntry:
        raise TypeError("entry must be an exact AuditEntry.")

    # AuditEvent currently contains only immutable scalar values and
    # an immutable datetime. A shallow copy creates an independent
    # event object while preserving any corruption for verification.
    return AuditEntry(
        sequence=entry.sequence,
        event=copy(entry.event),
        previous_hash=entry.previous_hash,
        event_hash=entry.event_hash,
    )

class AuditJournal:
    """Thread-safe, bounded, fail-closed in-memory audit journal."""

    def __init__(
        self,
        max_events: int = DEFAULT_MAX_EVENTS,
    ) -> None:
        if type(max_events) is not int:
            raise TypeError("max_events must be an integer.")

        if not 1 <= max_events <= MAX_ALLOWED_EVENTS:
            raise ValueError(
                f"max_events must be between 1 and {MAX_ALLOWED_EVENTS}."
            )

        self._max_events = max_events
        self._entries: list[AuditEntry] = []
        self._approval_records: dict[str, ApprovalRecord] = {}
        self._approval_fingerprints: dict[str, str] = {}
        self._approval_request_ids: set[str] = set()
        self._lock = RLock()

    @property
    def max_events(self) -> int:
        return self._max_events

    @property
    def event_count(self) -> int:
        with self._lock:
            return len(self._entries)

    def _verify_locked(self) -> None:
        if not verify_audit_entries(
            tuple(self._entries),
            max_events=self._max_events,
        ):
            raise RuntimeError(
                "Audit journal integrity verification failed."
            )

    def _create_entry_locked(self, event: AuditEvent) -> AuditEntry:
        # Reconstruct the event through canonical serialization.
        # This validates it and ensures the journal owns an independent copy.
        validated_event = deserialize_audit_event(
            serialize_audit_event(event)
        )

        sequence = len(self._entries) + 1

        previous_hash = (
            self._entries[-1].event_hash
            if self._entries
            else ZERO_HASH
        )

        event_hash = calculate_event_hash(
            sequence,
            previous_hash,
            validated_event,
        )

        return AuditEntry(
            sequence=sequence,
            event=validated_event,
            previous_hash=previous_hash,
            event_hash=event_hash,
        )

    def append(self, event: AuditEvent) -> AuditEntry:
        """Verify the existing chain, then append one validated event.

        Existing corruption, invalid events, and capacity exhaustion
        are rejected without modifying the journal.
        """
        if type(event) is not AuditEvent:
            raise TypeError("event must be an exact AuditEvent.")

        with self._lock:
            if len(self._entries) >= self._max_events:
                raise OverflowError("Audit journal capacity reached.")

            self._verify_locked()

            entry = self._create_entry_locked(event)
            self._entries.append(entry)

            return _copy_audit_entry(entry)

    def store_approval(
        self,
        record: ApprovalRecord,
        event: AuditEvent,
    ) -> AuditEntry:
        """Atomically store an approval record and its audit event."""
        validate_approval_event(record, event)

        # Validate and prepare the canonical representation before mutation.
        serialized = serialize_approval_record(record)
        fingerprint = fingerprint_approval_record(record)

        if not serialized or not fingerprint:
            raise ValueError("Approval record serialization is invalid.")

        with self._lock:
            self._verify_locked()

            if len(self._entries) >= self._max_events:
                raise OverflowError("Audit journal capacity reached.")

            if record.record_id in self._approval_records:
                raise ValueError("Approval record already exists.")

            if record.approval_request.request_id in self._approval_request_ids:
                raise ValueError("Approval request already has a stored record.")

            if any(
                entry.event.event_id == event.event_id
                for entry in self._entries
            ):
                raise ValueError("Audit event identifier already exists.")

            entry = self._create_entry_locked(event)

            # Keep rollback information explicit. The lock prevents readers
            # from observing an intermediate state.
            self._entries.append(entry)

            try:
                self._approval_records[record.record_id] = record
                self._approval_fingerprints[record.record_id] = fingerprint
                self._approval_request_ids.add(
                    record.approval_request.request_id
                )
            except Exception:
                self._approval_records.pop(record.record_id, None)
                self._approval_fingerprints.pop(record.record_id, None)
                self._approval_request_ids.discard(
                    record.approval_request.request_id
                )
                self._entries.pop()
                raise

            return _copy_audit_entry(entry)

    def get_approval_record(
        self,
        record_id: str,
    ) -> ApprovalRecord | None:
        """Retrieve an approval record after checking its audit linkage."""
        if type(record_id) is not str or not record_id:
            raise ValueError("record_id must be a non-empty string.")

        with self._lock:
            self._verify_locked()

            record = self._approval_records.get(record_id)

            if record is None:
                return None

            try:
                serialized = serialize_approval_record(record)
                fingerprint = fingerprint_approval_record(record)
                stored_fingerprint = self._approval_fingerprints.get(
                    record_id
                )

                if (
                    not serialized
                    or not fingerprint
                    or type(stored_fingerprint) is not str
                    or fingerprint != stored_fingerprint
                ):
                    raise ValueError(
                        "Stored approval fingerprint does not match."
                    )

                matching_events = [
                    entry.event
                    for entry in self._entries
                    if entry.event.approval_record_id == record_id
                ]

                if len(matching_events) != 1:
                    raise ValueError(
                        "Approval record must have exactly one audit event."
                    )

                validate_approval_event(record, matching_events[0])

            except (TypeError, ValueError) as exc:
                raise RuntimeError(
                    "Stored approval record integrity verification failed."
                ) from exc

            return record

    def snapshot(self) -> tuple[AuditEntry, ...]:
        """Return an immutable snapshot with independent entry copies."""
        with self._lock:
            return tuple(
                _copy_audit_entry(entry)
                for entry in self._entries
            )

    def verify(self) -> bool:
        """Verify the journal using the independent integrity verifier."""
        with self._lock:
            return verify_audit_entries(
                tuple(self._entries),
                max_events=self._max_events,
            )
