
"""Adversarial tests for PRAMAN audit-chain verification."""

from dataclasses import replace
from datetime import datetime, timezone
from uuid import uuid4

import pytest

from framework.audit.journal import AuditEntry, AuditJournal
from framework.audit.models import AuditEvent
from framework.audit.serialization import ZERO_HASH
from framework.audit.verification import (
    MAX_VERIFIABLE_EVENTS,
    verify_audit_entries,
)


def make_event() -> AuditEvent:
    return AuditEvent(
        event_id=str(uuid4()),
        event_type="approval.approved",
        occurred_at=datetime.now(timezone.utc),
        actor_subject="test-approver",
        identity_provider="test-provider",
        approval_request_id=str(uuid4()),
        approval_record_id=str(uuid4()),
        outcome="approved",
        policy_version="1.0",
        repository_revision="a" * 40,
        manifest_fingerprint="b" * 64,
    )


def make_journal(count: int = 3) -> AuditJournal:
    journal = AuditJournal(max_events=max(count, 1))

    for _ in range(count):
        journal.append(make_event())

    return journal


def test_verifies_empty_tuple():
    assert verify_audit_entries(())


def test_verifies_single_entry():
    journal = make_journal(count=1)

    assert verify_audit_entries(journal.snapshot())


def test_verifies_multiple_entries():
    journal = make_journal()

    assert verify_audit_entries(journal.snapshot())


def test_verifies_snapshot_independently_of_journal():
    snapshot = make_journal().snapshot()

    assert verify_audit_entries(snapshot)


def test_rejects_list_instead_of_tuple():
    with pytest.raises(TypeError):
        verify_audit_entries([])


def test_rejects_invalid_entries_argument():
    with pytest.raises(TypeError):
        verify_audit_entries("not-a-snapshot")


def test_rejects_boolean_max_events():
    with pytest.raises(TypeError):
        verify_audit_entries((), max_events=True)


@pytest.mark.parametrize("value", [0, -1, MAX_VERIFIABLE_EVENTS + 1])
def test_rejects_out_of_range_max_events(value):
    with pytest.raises(ValueError):
        verify_audit_entries((), max_events=value)


def test_rejects_snapshot_over_configured_limit():
    snapshot = make_journal(count=3).snapshot()

    assert not verify_audit_entries(snapshot, max_events=2)


def test_accepts_snapshot_at_configured_limit():
    snapshot = make_journal(count=3).snapshot()

    assert verify_audit_entries(snapshot, max_events=3)


def test_rejects_entry_with_invalid_sequence():
    snapshot = make_journal(count=2).snapshot()
    corrupted = (
        replace(snapshot[0], sequence=2),
        snapshot[1],
    )

    assert not verify_audit_entries(corrupted)


def test_rejects_modified_previous_hash():
    snapshot = make_journal(count=2).snapshot()
    corrupted = (
        replace(snapshot[1], previous_hash="f" * 64),
    )

    assert not verify_audit_entries((snapshot[0], *corrupted))


def test_rejects_modified_event_hash():
    snapshot = make_journal(count=2).snapshot()
    corrupted = replace(snapshot[0], event_hash="f" * 64)

    assert not verify_audit_entries((corrupted, snapshot[1]))


def test_rejects_modified_event():
    snapshot = make_journal(count=2).snapshot()
    modified_event = replace(snapshot[0].event, outcome="rejected")
    corrupted = replace(snapshot[0], event=modified_event)

    assert not verify_audit_entries((corrupted, snapshot[1]))


def test_rejects_reordered_entries():
    snapshot = make_journal(count=3).snapshot()

    assert not verify_audit_entries(
        (snapshot[1], snapshot[0], snapshot[2])
    )


def test_rejects_removed_entry():
    snapshot = make_journal(count=3).snapshot()

    assert not verify_audit_entries((snapshot[0], snapshot[2]))


def test_rejects_inserted_entry():
    snapshot = make_journal(count=2).snapshot()

    assert not verify_audit_entries(
        (snapshot[0], snapshot[0], snapshot[1])
    )


def test_rejects_wrong_initial_previous_hash():
    snapshot = make_journal(count=1).snapshot()
    corrupted = replace(snapshot[0], previous_hash="f" * 64)

    assert not verify_audit_entries((corrupted,))


def test_rejects_non_integer_sequence():
    snapshot = make_journal(count=1).snapshot()
    corrupted = replace(snapshot[0], sequence=True)

    assert not verify_audit_entries((corrupted,))


def test_rejects_non_string_event_hash():
    snapshot = make_journal(count=1).snapshot()
    corrupted = replace(snapshot[0], event_hash=None)

    assert not verify_audit_entries((corrupted,))


def test_rejects_non_audit_event():
    snapshot = make_journal(count=1).snapshot()
    corrupted = replace(snapshot[0], event="not-an-audit-event")

    assert not verify_audit_entries((corrupted,))


def test_rejects_entry_with_corrupt_event_data():
    snapshot = make_journal(count=1).snapshot()
    event = snapshot[0].event

    # Simulate corruption that bypasses frozen dataclass protections.
    object.__setattr__(event, "event_type", "invalid.event")

    assert not verify_audit_entries(snapshot)


def test_rejects_entry_with_corrupt_hash_type():
    snapshot = make_journal(count=1).snapshot()
    corrupted = replace(snapshot[0], event_hash=123)

    assert not verify_audit_entries((corrupted,))


def test_verifier_does_not_mutate_snapshot():
    snapshot = make_journal(count=3).snapshot()
    original = snapshot

    assert verify_audit_entries(snapshot)
    assert snapshot == original


def test_verifier_is_deterministic():
    snapshot = make_journal(count=5).snapshot()

    first_result = verify_audit_entries(snapshot)
    second_result = verify_audit_entries(snapshot)

    assert first_result is True
    assert second_result is True


def test_first_entry_must_use_zero_hash():
    snapshot = make_journal(count=1).snapshot()

    assert snapshot[0].previous_hash == ZERO_HASH
    assert verify_audit_entries(snapshot)


def test_rejects_empty_snapshot_when_max_events_is_invalid():
    with pytest.raises(ValueError):
        verify_audit_entries((), max_events=0)

def test_rejects_non_audit_entry():
    assert not verify_audit_entries(("not-an-audit-entry",))


def test_rejects_non_string_previous_hash():
    snapshot = make_journal(count=1).snapshot()
    corrupted = replace(snapshot[0], previous_hash=None)

    assert not verify_audit_entries((corrupted,))


def test_rejects_string_sequence():
    snapshot = make_journal(count=1).snapshot()
    corrupted = replace(snapshot[0], sequence="1")

    assert not verify_audit_entries((corrupted,))