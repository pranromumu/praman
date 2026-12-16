
"""Tests for PRAMAN bounded, thread-safe audit journal."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import FrozenInstanceError
from datetime import datetime, timezone
from uuid import uuid4

import pytest

from framework.audit.journal import (
    DEFAULT_MAX_EVENTS,
    AuditEntry,
    AuditJournal,
)
from framework.audit.models import AuditEvent
from framework.audit.serialization import ZERO_HASH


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


def make_corrupted_hash_journal() -> AuditJournal:
    journal = AuditJournal()
    journal.append(make_event())

    object.__setattr__(
        journal._entries[0],
        "event_hash",
        "f" * 64,
    )

    return journal


def make_corrupted_event_journal() -> AuditJournal:
    journal = AuditJournal()
    journal.append(make_event())

    entry = journal._entries[0]
    object.__setattr__(entry.event, "event_type", "invalid.event")

    return journal


def test_journal_starts_empty_and_valid():
    journal = AuditJournal()

    assert journal.event_count == 0
    assert journal.snapshot() == ()
    assert journal.verify()


def test_journal_uses_default_capacity():
    journal = AuditJournal()

    assert journal.max_events == DEFAULT_MAX_EVENTS


def test_journal_accepts_custom_capacity():
    journal = AuditJournal(max_events=10)

    assert journal.max_events == 10


def test_journal_appends_first_event():
    journal = AuditJournal()
    event = make_event()

    entry = journal.append(event)

    assert entry.sequence == 1
    assert entry.event == event
    assert entry.previous_hash == ZERO_HASH
    assert len(entry.event_hash) == 64
    assert journal.event_count == 1
    assert journal.verify()


def test_journal_appends_multiple_events_in_order():
    journal = AuditJournal()

    first = journal.append(make_event())
    second = journal.append(make_event(event_type="approval.rejected"))

    assert first.sequence == 1
    assert second.sequence == 2
    assert journal.event_count == 2
    assert journal.verify()


def test_journal_links_each_event_to_previous_hash():
    journal = AuditJournal()

    first = journal.append(make_event())
    second = journal.append(make_event())

    assert first.previous_hash == ZERO_HASH
    assert second.previous_hash == first.event_hash


def test_journal_creates_unique_event_hashes():
    journal = AuditJournal()

    first = journal.append(make_event())
    second = journal.append(make_event())

    assert first.event_hash != second.event_hash


def test_journal_rejects_wrong_event_type():
    journal = AuditJournal()

    with pytest.raises(TypeError, match="AuditEvent"):
        journal.append(object())

    assert journal.event_count == 0
    assert journal.verify()


def test_journal_rejects_capacity_zero():
    with pytest.raises(ValueError, match="max_events"):
        AuditJournal(max_events=0)


def test_journal_rejects_negative_capacity():
    with pytest.raises(ValueError, match="max_events"):
        AuditJournal(max_events=-1)


def test_journal_rejects_capacity_above_limit():
    with pytest.raises(ValueError, match="max_events"):
        AuditJournal(max_events=1_000_001)


def test_journal_rejects_boolean_capacity():
    with pytest.raises(TypeError, match="integer"):
        AuditJournal(max_events=True)


def test_journal_rejects_non_integer_capacity():
    with pytest.raises(TypeError, match="integer"):
        AuditJournal(max_events=10.5)


def test_journal_rejects_append_when_full():
    journal = AuditJournal(max_events=1)
    original = journal.append(make_event())

    with pytest.raises(OverflowError, match="capacity"):
        journal.append(make_event())

    assert journal.event_count == 1
    assert journal.snapshot() == (original,)
    assert journal.verify()


def test_journal_snapshot_is_a_tuple():
    journal = AuditJournal()
    journal.append(make_event())

    snapshot = journal.snapshot()

    assert type(snapshot) is tuple


def test_journal_snapshot_cannot_be_modified():
    journal = AuditJournal()
    journal.append(make_event())

    snapshot = journal.snapshot()

    with pytest.raises(AttributeError):
        snapshot.append(make_event())


def test_journal_entries_are_immutable():
    journal = AuditJournal()
    entry = journal.append(make_event())

    with pytest.raises(FrozenInstanceError):
        entry.sequence = 99


def test_journal_snapshot_does_not_change_after_later_append():
    journal = AuditJournal()

    journal.append(make_event())
    earlier_snapshot = journal.snapshot()

    journal.append(make_event())

    assert len(earlier_snapshot) == 1
    assert journal.event_count == 2


def test_journal_verifies_empty_journal():
    journal = AuditJournal()

    assert journal.verify()


def test_journal_verifies_multiple_entries():
    journal = AuditJournal()

    for _ in range(10):
        journal.append(make_event())

    assert journal.verify()


def test_journal_detects_modified_event_hash():
    journal = AuditJournal()
    journal.append(make_event())

    entry = journal._entries[0]
    object.__setattr__(entry, "event_hash", "f" * 64)

    assert journal.verify() is False


def test_journal_detects_modified_previous_hash():
    journal = AuditJournal()
    journal.append(make_event())
    journal.append(make_event())

    entry = journal._entries[1]
    object.__setattr__(entry, "previous_hash", "f" * 64)

    assert journal.verify() is False


def test_journal_detects_modified_sequence():
    journal = AuditJournal()
    journal.append(make_event())

    entry = journal._entries[0]
    object.__setattr__(entry, "sequence", 99)

    assert journal.verify() is False


def test_journal_detects_modified_event():
    journal = AuditJournal()
    journal.append(make_event())

    entry = journal._entries[0]
    changed_event = make_event(
        event_id=entry.event.event_id,
        event_type="approval.rejected",
        occurred_at=entry.event.occurred_at,
        actor_subject=entry.event.actor_subject,
        identity_provider=entry.event.identity_provider,
        approval_request_id=entry.event.approval_request_id,
        approval_record_id=entry.event.approval_record_id,
        outcome="rejected",
        policy_version=entry.event.policy_version,
        repository_revision=entry.event.repository_revision,
        manifest_fingerprint=entry.event.manifest_fingerprint,
    )

    object.__setattr__(entry, "event", changed_event)

    assert journal.verify() is False


def test_journal_detects_entry_reordering():
    journal = AuditJournal()
    journal.append(make_event())
    journal.append(make_event())

    journal._entries.reverse()

    assert journal.verify() is False


def test_journal_detects_entry_removal():
    journal = AuditJournal()
    journal.append(make_event())
    journal.append(make_event())

    journal._entries.pop(0)

    assert journal.verify() is False


def test_journal_detects_entry_insertion():
    journal = AuditJournal()
    journal.append(make_event())

    journal._entries.append(
        AuditEntry(
            sequence=2,
            event=make_event(),
            previous_hash="0" * 64,
            event_hash="a" * 64,
        )
    )

    assert journal.verify() is False


def test_journal_detects_invalid_entry_type():
    journal = AuditJournal()
    journal.append(make_event())

    journal._entries[0] = object()

    assert journal.verify() is False


def test_journal_detects_excessive_internal_entries():
    journal = AuditJournal(max_events=1)
    journal.append(make_event())

    journal._entries.append(
        AuditEntry(
            sequence=2,
            event=make_event(),
            previous_hash="0" * 64,
            event_hash="a" * 64,
        )
    )

    assert journal.verify() is False


def test_journal_rejects_append_after_hash_corruption():
    journal = make_corrupted_hash_journal()
    original_snapshot = journal.snapshot()

    with pytest.raises(RuntimeError, match="integrity"):
        journal.append(make_event())

    assert journal.snapshot() == original_snapshot
    assert journal.event_count == 1
    assert journal.verify() is False


def test_journal_rejects_append_after_event_corruption():
    journal = make_corrupted_event_journal()
    original_snapshot = journal.snapshot()

    with pytest.raises(RuntimeError, match="integrity"):
        journal.append(make_event())

    assert journal.snapshot() == original_snapshot
    assert journal.event_count == 1
    assert journal.verify() is False


def test_journal_repeatedly_rejects_append_after_corruption():
    journal = make_corrupted_hash_journal()
    original_snapshot = journal.snapshot()

    for _ in range(3):
        with pytest.raises(RuntimeError, match="integrity"):
            journal.append(make_event())

        assert journal.snapshot() == original_snapshot

    assert journal.event_count == 1
    assert journal.verify() is False


def test_journal_rejects_append_after_sequence_corruption():
    journal = AuditJournal()
    journal.append(make_event())

    object.__setattr__(journal._entries[0], "sequence", 99)
    original_snapshot = journal.snapshot()

    with pytest.raises(RuntimeError, match="integrity"):
        journal.append(make_event())

    assert journal.snapshot() == original_snapshot
    assert journal.verify() is False


def test_journal_concurrent_appends_preserve_integrity():
    journal = AuditJournal(max_events=200)

    with ThreadPoolExecutor(max_workers=12) as executor:
        entries = list(
            executor.map(
                lambda _: journal.append(make_event()),
                range(100),
            )
        )

    assert journal.event_count == 100
    assert len({entry.sequence for entry in entries}) == 100
    assert sorted(entry.sequence for entry in entries) == list(
        range(1, 101)
    )
    assert journal.verify()


def test_journal_concurrent_capacity_never_exceeds_limit():
    journal = AuditJournal(max_events=10)

    def append_event(_):
        try:
            journal.append(make_event())
            return "appended"
        except OverflowError:
            return "rejected"

    with ThreadPoolExecutor(max_workers=20) as executor:
        results = list(executor.map(append_event, range(30)))

    assert results.count("appended") == 10
    assert results.count("rejected") == 20
    assert journal.event_count == 10
    assert journal.verify()


def test_append_returns_entry_independent_of_internal_journal():
    journal = AuditJournal()
    original_event = make_event()

    returned_entry = journal.append(original_event)

    # Mutating the original event must not affect the stored entry.
    object.__setattr__(original_event, "event_type", "invalid.event")

    assert journal.verify()

    # Mutating the returned entry must not affect the stored entry.
    object.__setattr__(returned_entry, "event_hash", "f" * 64)

    assert journal.verify()


def test_snapshot_entries_are_independent_of_internal_journal():
    journal = AuditJournal()
    journal.append(make_event())

    snapshot = journal.snapshot()

    object.__setattr__(
        snapshot[0],
        "event_hash",
        "f" * 64,
    )

    assert journal.verify()


def test_repeated_snapshots_do_not_share_entry_or_event_objects():
    journal = AuditJournal()
    journal.append(make_event())

    first = journal.snapshot()
    second = journal.snapshot()

    assert first[0] is not second[0]
    assert first[0].event is not second[0].event
