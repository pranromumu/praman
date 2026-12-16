
"""Tests for the persistent SQLite audit journal."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest

from framework.audit.journal import AuditEntry
from framework.audit.models import AuditEvent
from framework.audit.serialization import ZERO_HASH
from framework.audit.sqlite_journal import (
    APPLICATION_ID,
    SCHEMA_VERSION,
    SQLiteAuditJournal,
)


def make_event(event_type="policy.violation") -> AuditEvent:
    """Create a neutral audit event for generic journal tests."""
    return AuditEvent(
        event_id=str(uuid4()),
        event_type=event_type,
        occurred_at=datetime.now(timezone.utc),
        actor_subject="test-approver",
        identity_provider="test-provider",
        approval_request_id=None,
        approval_record_id=None,
        execution_id=None,
        outcome="denied",
        reason="Test audit event.",
        policy_version="1.0",
        repository_revision=None,
        manifest_fingerprint=None,
    )


def test_new_database_starts_empty(tmp_path):
    path = tmp_path / "audit.db"

    with SQLiteAuditJournal(path) as journal:
        assert journal.database_path == path
        assert journal.event_count == 0
        assert journal.snapshot() == ()
        assert journal.verify() is True

def test_v1_database_migration_preserves_audit_history(tmp_path):
    path = tmp_path / "legacy-v1.db"

    with SQLiteAuditJournal(path) as journal:
        original_entry = journal.append(make_event())
        original_snapshot = journal.snapshot()

        assert original_entry.sequence == 1

    connection = sqlite3.connect(path)

    try:
        connection.execute(
            "DROP TABLE approval_consumptions"
        )
        connection.execute(
            "DROP TABLE approval_records"
        )
        connection.execute("PRAGMA user_version = 1")
        connection.commit()
    finally:
        connection.close()

    with SQLiteAuditJournal(path) as migrated:
        assert migrated.snapshot() == original_snapshot
        assert migrated.event_count == 1
        assert migrated.verify() is True

        user_version = migrated._connection.execute(
            "PRAGMA user_version"
        ).fetchone()[0]

        assert user_version == SCHEMA_VERSION

def test_v1_migration_rejects_corrupted_audit_chain_without_mutation(
    tmp_path,
):
    path = tmp_path / "corrupted-v1.db"

    # Create a genuine audit event using the current schema.
    with SQLiteAuditJournal(path) as journal:
        journal.append(make_event())

    connection = sqlite3.connect(path)

    try:
        # Corrupt the stored hash.
        connection.execute(
            "UPDATE audit_events SET event_hash = ? WHERE sequence = 1",
            ("f" * 64,),
        )

        # Reconstruct the historical v1 schema.
        connection.execute("DROP TABLE approval_consumptions")
        connection.execute("DROP TABLE approval_records")
        connection.execute("PRAGMA user_version = 1")
        connection.commit()
    finally:
        connection.close()

    # Migration must reject the corrupted legacy audit chain.
    with pytest.raises(RuntimeError):
        SQLiteAuditJournal(path)

    # Confirm failed migration preserved the original database.
    connection = sqlite3.connect(path)

    try:
        user_version = connection.execute(
            "PRAGMA user_version"
        ).fetchone()[0]

        schema_objects = set(
            connection.execute(
                """
                SELECT type, name
                FROM sqlite_master
                WHERE substr(name, 1, 7) != 'sqlite_'
                """
            ).fetchall()
        )

        stored_hash = connection.execute(
            "SELECT event_hash FROM audit_events WHERE sequence = 1"
        ).fetchone()[0]

        assert user_version == 1
        assert schema_objects == {("table", "audit_events")}
        assert stored_hash == "f" * 64
    finally:
        connection.close()


def test_database_receives_expected_identity_metadata(tmp_path):
    path = tmp_path / "audit.db"

    journal = SQLiteAuditJournal(path)
    journal.close()

    connection = sqlite3.connect(path)

    try:
        application_id = connection.execute(
            "PRAGMA application_id"
        ).fetchone()[0]

        user_version = connection.execute(
            "PRAGMA user_version"
        ).fetchone()[0]
    finally:
        connection.close()

    assert application_id == APPLICATION_ID
    assert user_version == SCHEMA_VERSION


def test_database_connection_uses_full_synchronous_mode_and_delete_journal(
    tmp_path,
):
    path = tmp_path / "audit.db"

    with SQLiteAuditJournal(path) as journal:
        synchronous = journal._connection.execute(
            "PRAGMA synchronous"
        ).fetchone()[0]

        journal_mode = journal._connection.execute(
            "PRAGMA journal_mode"
        ).fetchone()[0]

        # SQLite: 2 means FULL synchronous mode.
        assert synchronous == 2
        assert journal_mode.lower() == "delete"

@pytest.mark.parametrize(
    "event_type",
    [
        "approval.approved",
        "approval.rejected",
        "execution.authorization_granted",
    ],
)
def test_append_rejects_events_requiring_dedicated_operations(
    tmp_path,
    event_type,
):
    path = tmp_path / "audit.db"

    with SQLiteAuditJournal(path) as journal:
        event = make_event(event_type=event_type)

        with pytest.raises(
            ValueError,
            match="dedicated journal operation",
        ):
            journal.append(event)

        assert journal.event_count == 0
        assert journal.snapshot() == ()
        assert journal.verify() is True

def test_append_creates_first_entry(tmp_path):
    path = tmp_path / "audit.db"
    event = make_event()

    with SQLiteAuditJournal(path) as journal:
        entry = journal.append(event)

        assert type(entry) is AuditEntry
        assert entry.sequence == 1
        assert entry.event == event
        assert entry.previous_hash == ZERO_HASH
        assert len(entry.event_hash) == 64
        assert journal.event_count == 1
        assert journal.verify() is True


def test_append_retains_independent_event_snapshot(tmp_path):
    path = tmp_path / "audit.db"
    event = make_event()

    with SQLiteAuditJournal(path) as journal:
        entry = journal.append(event)

        original_event_id = event.event_id
        original_outcome = event.outcome

        object.__setattr__(event, "event_id", str(uuid4()))
        object.__setattr__(event, "outcome", "tampered")

        assert entry.event.event_id == original_event_id
        assert entry.event.outcome == original_outcome
        assert journal.verify() is True

        stored_entry = journal.snapshot()[0]
        assert stored_entry.event.event_id == original_event_id
        assert stored_entry.event.outcome == original_outcome


def test_multiple_appends_form_a_hash_chain(tmp_path):
    path = tmp_path / "audit.db"

    with SQLiteAuditJournal(path) as journal:
        first = journal.append(make_event())
        second = journal.append(make_event())
        third = journal.append(make_event())

        assert first.sequence == 1
        assert second.sequence == 2
        assert third.sequence == 3

        assert second.previous_hash == first.event_hash
        assert third.previous_hash == second.event_hash

        assert journal.event_count == 3
        assert journal.verify() is True


def test_entries_survive_close_and_reopen(tmp_path):
    path = tmp_path / "audit.db"
    first_event = make_event()
    second_event = make_event()

    with SQLiteAuditJournal(path) as journal:
        first = journal.append(first_event)
        second = journal.append(second_event)

    with SQLiteAuditJournal(path) as reopened:
        entries = reopened.snapshot()

        assert len(entries) == 2
        assert entries[0] == first
        assert entries[1] == second
        assert entries[0].event == first_event
        assert entries[1].event == second_event
        assert reopened.verify() is True


def test_duplicate_event_id_is_rejected_without_mutation(tmp_path):
    path = tmp_path / "audit.db"
    event = make_event()

    with SQLiteAuditJournal(path) as journal:
        journal.append(event)

        with pytest.raises(sqlite3.IntegrityError):
            journal.append(event)

        entries = journal.snapshot()

        assert len(entries) == 1
        assert entries[0].event == event
        assert journal.verify() is True

def test_append_rolls_back_after_audit_event_insert_failure(tmp_path):
    path = tmp_path / "append-rollback.db"

    with SQLiteAuditJournal(path) as journal:
        original = journal.append(make_event())

        journal._connection.execute(
            """
            CREATE TRIGGER fail_audit_event_insert
            BEFORE INSERT ON audit_events
            BEGIN
                SELECT RAISE(
                    ABORT,
                    'simulated audit event insert failure'
                );
            END
            """
        )

        with pytest.raises(
            sqlite3.IntegrityError,
            match="simulated audit event insert failure",
        ):
            journal.append(make_event())

        entries = journal.snapshot()

        assert len(entries) == 1
        assert entries[0] == original
        assert journal.event_count == 1
        assert journal.verify() is True

        journal._connection.execute(
            "DROP TRIGGER fail_audit_event_insert"
        )

        subsequent = journal.append(make_event())

        assert subsequent.sequence == 2
        assert subsequent.previous_hash == original.event_hash
        assert journal.event_count == 2
        assert journal.verify() is True


def test_capacity_limit_rejects_additional_events(tmp_path):
    path = tmp_path / "audit.db"

    with SQLiteAuditJournal(path, max_events=2) as journal:
        journal.append(make_event())
        journal.append(make_event())

        with pytest.raises(OverflowError):
            journal.append(make_event())

        assert journal.event_count == 2
        assert len(journal.snapshot()) == 2
        assert journal.verify() is True


def test_append_rolls_back_on_keyboard_interrupt_before_commit(
    tmp_path,
):
    path = tmp_path / "append-interrupt.db"

    class InterruptOnCommit:
        def __init__(self, connection):
            self._connection = connection

        def execute(self, sql, *args, **kwargs):
            if sql.strip().upper() == "COMMIT":
                raise KeyboardInterrupt(
                    "simulated interruption before commit"
                )

            return self._connection.execute(sql, *args, **kwargs)

        def __getattr__(self, name):
            return getattr(self._connection, name)

    with SQLiteAuditJournal(path) as journal:
        original = journal.append(make_event())
        original_snapshot = journal.snapshot()
        connection = journal._connection

        journal._connection = InterruptOnCommit(connection)

        try:
            with pytest.raises(
                KeyboardInterrupt,
                match="simulated interruption before commit",
            ):
                journal.append(make_event())
        finally:
            journal._connection = connection

        assert connection.in_transaction is False
        assert journal.snapshot() == original_snapshot
        assert journal.event_count == 1
        assert journal.verify() is True

        subsequent = journal.append(make_event())

        assert subsequent.sequence == 2
        assert subsequent.previous_hash == original.event_hash
        assert journal.event_count == 2
        assert journal.verify() is True


def test_reopening_with_capacity_below_existing_count_is_rejected(
    tmp_path,
):
    path = tmp_path / "audit.db"

    with SQLiteAuditJournal(path, max_events=3) as journal:
        journal.append(make_event())
        journal.append(make_event())

    with pytest.raises(RuntimeError):
        SQLiteAuditJournal(path, max_events=1)


def test_non_audit_event_type_is_rejected(tmp_path):
    path = tmp_path / "audit.db"

    with SQLiteAuditJournal(path) as journal:
        with pytest.raises(TypeError):
            journal.append(object())

        assert journal.event_count == 0


@pytest.mark.parametrize(
    "database_path",
    [
        "",
        ":memory:",
    ],
)
def test_non_persistent_paths_are_rejected(database_path):
    with pytest.raises(ValueError):
        SQLiteAuditJournal(database_path)


def test_invalid_database_path_type_is_rejected():
    with pytest.raises(TypeError):
        SQLiteAuditJournal(None)


@pytest.mark.parametrize("max_events", [0, -1, True, 1.5])
def test_invalid_capacity_is_rejected(max_events):
    with pytest.raises((TypeError, ValueError)):
        SQLiteAuditJournal("audit.db", max_events=max_events)


@pytest.mark.parametrize("timeout", [-1, 120001, True, 1.5])
def test_invalid_busy_timeout_is_rejected(timeout):
    with pytest.raises((TypeError, ValueError)):
        SQLiteAuditJournal(
            "audit.db",
            busy_timeout_ms=timeout,
        )


def test_missing_parent_directory_is_not_created(tmp_path):
    path = tmp_path / "missing" / "audit.db"

    with pytest.raises(FileNotFoundError):
        SQLiteAuditJournal(path)

    assert not path.parent.exists()


def test_directory_cannot_be_used_as_database_path(tmp_path):
    with pytest.raises(ValueError):
        SQLiteAuditJournal(tmp_path)


def test_close_is_idempotent_and_blocks_further_operations(tmp_path):
    journal = SQLiteAuditJournal(tmp_path / "audit.db")

    journal.close()
    journal.close()

    with pytest.raises(RuntimeError):
        journal.snapshot()

    with pytest.raises(RuntimeError):
        journal.append(make_event())

    with pytest.raises(RuntimeError):
        journal.verify()


def test_context_manager_closes_journal(tmp_path):
    path = tmp_path / "audit.db"

    with SQLiteAuditJournal(path) as journal:
        journal.append(make_event())

    with pytest.raises(RuntimeError):
        journal.snapshot()


@pytest.mark.parametrize(
    "column,value",
    [
        ("event_json", b"{}"),
        ("event_id", "not-the-event-id"),
        ("previous_hash", "f" * 64),
        ("event_hash", "e" * 64),
        ("sequence", 5),
    ],
)
def test_modified_database_entry_fails_verification(
    tmp_path,
    column,
    value,
):
    path = tmp_path / "audit.db"

    journal = SQLiteAuditJournal(path)
    journal.append(make_event())

    connection = sqlite3.connect(path)

    try:
        connection.execute(
            f"UPDATE audit_events SET {column} = ? WHERE sequence = 1",
            (value,),
        )
        connection.commit()
    finally:
        connection.close()

    assert journal.verify() is False

    with pytest.raises(RuntimeError):
        journal.snapshot()

    journal.close()

def test_event_count_rejects_corrupted_journal(tmp_path):
    path = tmp_path / "audit.db"

    journal = SQLiteAuditJournal(path)
    journal.append(make_event())

    connection = sqlite3.connect(path)

    try:
        connection.execute(
            "UPDATE audit_events SET event_hash = ? WHERE sequence = 1",
            ("f" * 64,),
        )
        connection.commit()
    finally:
        connection.close()

    assert journal.verify() is False

    with pytest.raises(RuntimeError):
        _ = journal.event_count

    journal.close()


def test_deleted_entry_breaks_existing_chain(tmp_path):
    path = tmp_path / "audit.db"

    journal = SQLiteAuditJournal(path)
    journal.append(make_event())
    journal.append(make_event())

    connection = sqlite3.connect(path)

    try:
        connection.execute(
            "DELETE FROM audit_events WHERE sequence = 1"
        )
        connection.commit()
    finally:
        connection.close()

    assert journal.verify() is False
    journal.close()


def test_malformed_event_json_is_rejected_on_reopen(tmp_path):
    path = tmp_path / "audit.db"

    with SQLiteAuditJournal(path) as journal:
        journal.append(make_event())

    connection = sqlite3.connect(path)

    try:
        connection.execute(
            "UPDATE audit_events SET event_json = ? WHERE sequence = 1",
            (b"not-json",),
        )
        connection.commit()
    finally:
        connection.close()

    with pytest.raises(RuntimeError):
        SQLiteAuditJournal(path)


def test_unexpected_trigger_is_rejected(tmp_path):
    path = tmp_path / "audit.db"

    journal = SQLiteAuditJournal(path)
    journal.close()

    connection = sqlite3.connect(path)

    try:
        connection.execute(
            """
            CREATE TRIGGER unexpected_audit_trigger
            AFTER INSERT ON audit_events
            BEGIN
                SELECT 1;
            END
            """
        )
        connection.commit()
    finally:
        connection.close()

    with pytest.raises(RuntimeError):
        SQLiteAuditJournal(path)

def test_trigger_with_sqlite_like_prefix_is_rejected(tmp_path):
    path = tmp_path / "audit.db"

    journal = SQLiteAuditJournal(path)
    journal.close()

    connection = sqlite3.connect(path)

    try:
        connection.execute(
            """
            CREATE TRIGGER sqliteXunexpected
            AFTER INSERT ON audit_events
            BEGIN
                SELECT 1;
            END
            """
        )
        connection.commit()
    finally:
        connection.close()

    with pytest.raises(RuntimeError):
        SQLiteAuditJournal(path)

def test_unexpected_view_is_rejected(tmp_path):
    path = tmp_path / "audit.db"

    journal = SQLiteAuditJournal(path)
    journal.close()

    connection = sqlite3.connect(path)

    try:
        connection.execute(
            "CREATE VIEW unexpected_view AS SELECT * FROM audit_events"
        )
        connection.commit()
    finally:
        connection.close()

    with pytest.raises(RuntimeError):
        SQLiteAuditJournal(path)


def test_wrong_application_id_is_rejected(tmp_path):
    path = tmp_path / "audit.db"

    journal = SQLiteAuditJournal(path)
    journal.close()

    connection = sqlite3.connect(path)

    try:
        connection.execute("PRAGMA application_id = 12345")
        connection.commit()
    finally:
        connection.close()

    with pytest.raises(RuntimeError):
        SQLiteAuditJournal(path)


def test_wrong_schema_version_is_rejected(tmp_path):
    path = tmp_path / "audit.db"

    journal = SQLiteAuditJournal(path)
    journal.close()

    connection = sqlite3.connect(path)

    try:
        connection.execute("PRAGMA user_version = 999")
        connection.commit()
    finally:
        connection.close()

    with pytest.raises(RuntimeError):
        SQLiteAuditJournal(path)


def test_unrelated_sqlite_database_is_rejected(tmp_path):
    path = tmp_path / "unrelated.db"
    connection = sqlite3.connect(path)

    try:
        connection.execute(
            "CREATE TABLE unrelated (id INTEGER PRIMARY KEY)"
        )
        connection.commit()
    finally:
        connection.close()

    with pytest.raises(RuntimeError):
        SQLiteAuditJournal(path)


def test_sqlite_database_error_makes_verify_return_false(tmp_path):
    path = tmp_path / "audit.db"

    journal = SQLiteAuditJournal(path)
    journal.append(make_event())

    connection = sqlite3.connect(path)

    try:
        connection.execute("DROP TABLE audit_events")
        connection.commit()
    finally:
        connection.close()

    assert journal.verify() is False
    journal.close()


def test_separate_journal_instances_serialize_concurrent_appends(
    tmp_path,
):
    path = tmp_path / "audit.db"
    event_count = 20

    def append_one_event(_):
        with SQLiteAuditJournal(
            path,
            max_events=100,
            busy_timeout_ms=10_000,
        ) as journal:
            return journal.append(make_event())

    with ThreadPoolExecutor(max_workers=4) as executor:
        entries = list(
            executor.map(append_one_event, range(event_count))
        )

    with SQLiteAuditJournal(path, max_events=100) as journal:
        snapshot = journal.snapshot()

        assert len(snapshot) == event_count
        assert journal.event_count == event_count
        assert journal.verify() is True

        assert sorted(entry.sequence for entry in entries) == list(
            range(1, event_count + 1)
        )

        assert [entry.sequence for entry in snapshot] == list(
            range(1, event_count + 1)
        )
