
"""Tests for SQLite approval-consumption integrity."""

from datetime import datetime, timezone
from uuid import uuid4

from framework.audit.models import AuditEvent
from framework.audit.serialization import (
    ZERO_HASH,
    calculate_event_hash,
    serialize_audit_event,
)
from framework.audit.sqlite_journal import SQLiteAuditJournal


def test_orphaned_authorization_event_fails_verification(tmp_path):
    database_path = tmp_path / "orphaned-authorization.db"

    with SQLiteAuditJournal(database_path) as journal:
        event = AuditEvent(
            event_id=str(uuid4()),
            event_type="execution.authorization_granted",
            occurred_at=datetime.now(timezone.utc),
            actor_subject="test-approver",
            identity_provider="test-provider",
            approval_request_id=str(uuid4()),
            approval_record_id=str(uuid4()),
            execution_id=str(uuid4()),
            outcome="authorized",
            reason=None,
            policy_version="1.0",
            repository_revision="a" * 40,
            manifest_fingerprint="b" * 64,
        )

        event_json = serialize_audit_event(event)
        event_hash = calculate_event_hash(
            1,
            ZERO_HASH,
            event,
        )

        # Insert a validly hashed authorization event without
        # its required approval-consumption database record.
        journal._connection.execute(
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
                1,
                event.event_id,
                event_json,
                ZERO_HASH,
                event_hash,
            ),
        )

        assert journal.verify() is False
