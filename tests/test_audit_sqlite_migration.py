
"""Tests for SQLite audit journal schema migration."""

import sqlite3
from datetime import datetime, timezone
from uuid import uuid4

import pytest

from framework.audit.models import AuditEvent
from framework.audit.serialization import (
    ZERO_HASH,
    calculate_event_hash,
    serialize_audit_event,
)
from framework.audit.sqlite_journal import (
    APPLICATION_ID,
    SCHEMA_VERSION,
    SQLiteAuditJournal,
)


LEGACY_SCHEMA_VERSION = 1
LEGACY_V2_SCHEMA_VERSION = 2

LEGACY_CREATE_TABLE = """
CREATE TABLE audit_events (
    sequence INTEGER PRIMARY KEY,
    event_id TEXT NOT NULL UNIQUE,
    event_json BLOB NOT NULL,
    previous_hash TEXT NOT NULL,
    event_hash TEXT NOT NULL
)
"""

LEGACY_V2_CREATE_APPROVAL_RECORDS_TABLE = """
CREATE TABLE approval_records (
    record_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL UNIQUE,
    record_json BLOB NOT NULL,
    record_fingerprint TEXT NOT NULL
)
"""

LEGACY_V2_CREATE_APPROVAL_CONSUMPTIONS_TABLE = """
CREATE TABLE approval_consumptions (
    approval_record_id TEXT PRIMARY KEY
        REFERENCES approval_records(record_id),
    consumption_id TEXT NOT NULL UNIQUE,
    execution_id TEXT NOT NULL UNIQUE,
    consumed_at TEXT NOT NULL,
    manifest_fingerprint TEXT NOT NULL,
    repository_fingerprint TEXT NOT NULL,
    repository_revision TEXT NOT NULL,
    audit_event_id TEXT NOT NULL UNIQUE
        REFERENCES audit_events(event_id)
)
"""


def make_event() -> AuditEvent:
    """Create a valid event for migration tests."""
    return AuditEvent(
        event_id=str(uuid4()),
        event_type="approval.approved",
        occurred_at=datetime.now(timezone.utc),
        actor_subject="migration-test-approver",
        identity_provider="migration-test-provider",
        approval_request_id=str(uuid4()),
        approval_record_id=str(uuid4()),
        execution_id=None,
        outcome="approved",
        reason=None,
        policy_version="1.0",
        repository_revision="a" * 40,
        manifest_fingerprint="b" * 64,
    )


def _insert_events(connection, events):
    """Insert events with a valid original hash chain."""
    previous_hash = ZERO_HASH

    for sequence, event in enumerate(events, start=1):
        event_json = serialize_audit_event(event)

        event_hash = calculate_event_hash(
            sequence,
            previous_hash,
            event,
        )

        connection.execute(
            """
            INSERT INTO audit_events (
                sequence,
                event_id,
                event_json,
                previous_hash,
                event_hash
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                sequence,
                event.event_id,
                event_json,
                previous_hash,
                event_hash,
            ),
        )

        previous_hash = event_hash


def create_legacy_v1_database(path, events):
    """Create a genuine version 1 database independently."""
    connection = sqlite3.connect(path)

    try:
        connection.execute(LEGACY_CREATE_TABLE)

        connection.execute(
            f"PRAGMA application_id = {APPLICATION_ID}"
        )

        connection.execute(
            f"PRAGMA user_version = {LEGACY_SCHEMA_VERSION}"
        )

        _insert_events(connection, events)
        connection.commit()

    finally:
        connection.close()


def create_legacy_v2_database(path, events, include_consumption=False):
    """Create a genuine version 2 database independently."""
    connection = sqlite3.connect(path)

    try:
        connection.execute("PRAGMA foreign_keys = ON")

        connection.execute(LEGACY_CREATE_TABLE)
        connection.execute(LEGACY_V2_CREATE_APPROVAL_RECORDS_TABLE)
        connection.execute(LEGACY_V2_CREATE_APPROVAL_CONSUMPTIONS_TABLE)

        connection.execute(
            f"PRAGMA application_id = {APPLICATION_ID}"
        )

        connection.execute(
            f"PRAGMA user_version = {LEGACY_V2_SCHEMA_VERSION}"
        )

        _insert_events(connection, events)

        if include_consumption:
            if not events:
                raise ValueError(
                    "A consumption fixture requires an audit event."
                )

            record_id = str(uuid4())
            request_id = str(uuid4())
            consumption_id = str(uuid4())
            execution_id = str(uuid4())

            connection.execute(
                """
                INSERT INTO approval_records (
                    record_id,
                    request_id,
                    record_json,
                    record_fingerprint
                )
                VALUES (?, ?, ?, ?)
                """,
                (
                    record_id,
                    request_id,
                    b"legacy-test-record",
                    "d" * 64,
                ),
            )

            connection.execute(
                """
                INSERT INTO approval_consumptions (
                    approval_record_id,
                    consumption_id,
                    execution_id,
                    consumed_at,
                    manifest_fingerprint,
                    repository_fingerprint,
                    repository_revision,
                    audit_event_id
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record_id,
                    consumption_id,
                    execution_id,
                    "2026-12-06T08:00:00+00:00",
                    "a" * 64,
                    "b" * 64,
                    "c" * 40,
                    events[0].event_id,
                ),
            )

        connection.commit()

    finally:
        connection.close()


def read_database_metadata(path):
    connection = sqlite3.connect(path)

    try:
        application_id = connection.execute(
            "PRAGMA application_id"
        ).fetchone()[0]

        user_version = connection.execute(
            "PRAGMA user_version"
        ).fetchone()[0]

        objects = connection.execute(
            """
            SELECT type, name
            FROM sqlite_master
            WHERE name NOT LIKE 'sqlite_%'
            ORDER BY type, name
            """
        ).fetchall()

        return application_id, user_version, objects

    finally:
        connection.close()


def read_consumption_rows(path):
    connection = sqlite3.connect(path)

    try:
        return connection.execute(
            "SELECT * FROM approval_consumptions"
        ).fetchall()

    finally:
        connection.close()


def test_valid_v1_database_migrates_and_preserves_audit_history(
    tmp_path,
):
    path = tmp_path / "legacy-audit.db"
    original_events = [make_event(), make_event(), make_event()]

    create_legacy_v1_database(path, original_events)

    with SQLiteAuditJournal(path) as journal:
        entries = journal.snapshot()

        assert SCHEMA_VERSION == 3
        assert journal.event_count == len(original_events)
        assert journal.verify() is True

        assert [entry.sequence for entry in entries] == [1, 2, 3]
        assert [entry.event for entry in entries] == original_events

        previous_hash = ZERO_HASH

        for entry in entries:
            assert entry.previous_hash == previous_hash
            previous_hash = entry.event_hash

    application_id, user_version, objects = read_database_metadata(path)

    assert application_id == APPLICATION_ID
    assert user_version == 3

    table_names = {
        name
        for object_type, name in objects
        if object_type == "table"
    }

    assert {
        "audit_events",
        "approval_records",
        "approval_consumptions",
    }.issubset(table_names)

    columns = {
        row[1]
        for row in sqlite3.connect(path).execute(
            "PRAGMA table_info(approval_consumptions)"
        ).fetchall()
    }

    assert "consumption_fingerprint" in columns


def test_valid_v2_database_migrates_and_preserves_audit_history(
    tmp_path,
):
    path = tmp_path / "legacy-v2.db"
    original_events = [make_event(), make_event()]

    create_legacy_v2_database(path, original_events)

    with SQLiteAuditJournal(path) as journal:
        entries = journal.snapshot()

        assert journal.event_count == len(original_events)
        assert journal.verify() is True
        assert [entry.event for entry in entries] == original_events

        previous_hash = ZERO_HASH

        for entry in entries:
            assert entry.previous_hash == previous_hash
            previous_hash = entry.event_hash

    application_id, user_version, objects = read_database_metadata(path)

    assert application_id == APPLICATION_ID
    assert user_version == 3

    table_names = {
        name
        for object_type, name in objects
        if object_type == "table"
    }

    assert {
        "audit_events",
        "approval_records",
        "approval_consumptions",
    }.issubset(table_names)

    connection = sqlite3.connect(path)

    try:
        columns = {
            row[1]
            for row in connection.execute(
                "PRAGMA table_info(approval_consumptions)"
            ).fetchall()
        }

        assert "consumption_fingerprint" in columns

    finally:
        connection.close()


def test_v2_database_with_consumption_rows_is_rejected_unchanged(
    tmp_path,
):
    path = tmp_path / "v2-with-consumption.db"
    original_events = [make_event()]

    create_legacy_v2_database(
        path,
        original_events,
        include_consumption=True,
    )

    before_metadata = read_database_metadata(path)
    before_consumptions = read_consumption_rows(path)

    with pytest.raises(
        RuntimeError,
        match="consumption records",
    ):
        SQLiteAuditJournal(path)

    after_metadata = read_database_metadata(path)
    after_consumptions = read_consumption_rows(path)

    assert after_metadata == before_metadata
    assert after_consumptions == before_consumptions

    assert before_metadata[1] == LEGACY_V2_SCHEMA_VERSION


def test_corrupted_v1_database_is_rejected_without_migration(
    tmp_path,
):
    path = tmp_path / "corrupted-v1.db"

    create_legacy_v1_database(path, [make_event()])

    connection = sqlite3.connect(path)

    try:
        connection.execute(
            """
            UPDATE audit_events
            SET event_hash = ?
            WHERE sequence = 1
            """,
            ("f" * 64,),
        )
        connection.commit()

    finally:
        connection.close()

    with pytest.raises(RuntimeError):
        SQLiteAuditJournal(path)

    application_id, user_version, objects = read_database_metadata(path)

    assert application_id == APPLICATION_ID
    assert user_version == LEGACY_SCHEMA_VERSION

    table_names = {
        name
        for object_type, name in objects
        if object_type == "table"
    }

    assert "audit_events" in table_names
    assert "approval_records" not in table_names
    assert "approval_consumptions" not in table_names


def test_unsupported_schema_version_is_rejected_without_modification(
    tmp_path,
):
    path = tmp_path / "unsupported.db"

    create_legacy_v1_database(path, [])

    connection = sqlite3.connect(path)

    try:
        connection.execute("PRAGMA user_version = 999")
        connection.commit()

    finally:
        connection.close()

    before = read_database_metadata(path)

    with pytest.raises(RuntimeError):
        SQLiteAuditJournal(path)

    after = read_database_metadata(path)

    assert after == before


def test_new_database_is_created_directly_with_schema_v3(tmp_path):
    path = tmp_path / "new-audit.db"

    with SQLiteAuditJournal(path) as journal:
        assert journal.event_count == 0
        assert journal.verify() is True

    application_id, user_version, objects = read_database_metadata(path)

    assert application_id == APPLICATION_ID
    assert user_version == 3

    table_names = {
        name
        for object_type, name in objects
        if object_type == "table"
    }

    assert {
        "audit_events",
        "approval_records",
        "approval_consumptions",
    }.issubset(table_names)

    connection = sqlite3.connect(path)

    try:
        columns = {
            row[1]
            for row in connection.execute(
                "PRAGMA table_info(approval_consumptions)"
            ).fetchall()
        }

        assert "consumption_fingerprint" in columns

    finally:
        connection.close()