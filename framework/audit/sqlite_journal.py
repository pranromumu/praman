"""Persistent, transactional SQLite audit journal for PRAMAN.

The journal stores canonical audit event JSON and maintains a SHA-256
hash chain.

Schema version 1 stored audit events only.
Schema version 2 introduced persistent approval records and one-time
approval consumption.
Schema version 3 added consumption fingerprints for integrity
verification while preserving compatible approval and audit history.

The hash chain detects inconsistent entries but does not provide
tamper-proof storage. An attacker able to replace the entire database
could generate a new valid chain. Production deployments should use
independent, protected audit checkpoints or external immutable storage.
"""

import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from typing import Any, Callable, Iterator
from uuid import uuid4

from framework.approval.models import ApprovalRecord
from framework.approval.policies import ApprovalPolicy
from framework.approval.serialization import (
    deserialize_approval_record,
    fingerprint_approval_record,
    serialize_approval_record,
)
from framework.audit.approval_validation import validate_approval_event
from framework.audit.journal import (
    AuditEntry,
    DEFAULT_MAX_EVENTS,
    MAX_ALLOWED_EVENTS,
)
from framework.audit.models import AuditEvent
from framework.audit.serialization import (
    ZERO_HASH,
    calculate_event_hash,
    deserialize_audit_event,
    serialize_audit_event,
)
from framework.audit.verification import verify_audit_entries
from framework.execution.models import ApprovalConsumption
from framework.execution.serialization import (
    fingerprint_approval_consumption,
    serialize_approval_consumption,
)


APPLICATION_ID = 0x5052414D

SCHEMA_VERSION = 3
DEFAULT_BUSY_TIMEOUT_MS = 5_000


_EXECUTION_LIFECYCLE_EVENT_TYPES = frozenset(
    {
        "execution.started",
        "execution.completed",
        "execution.failed",
    }
)

_EXECUTION_CORRELATED_EVENT_TYPES = frozenset(
    {
        *_EXECUTION_LIFECYCLE_EVENT_TYPES,
        "policy.violation",
    }
)

_EXECUTION_TERMINAL_EVENT_TYPES = frozenset(
    {
        "execution.completed",
        "execution.failed",
    }
)


_CREATE_AUDIT_TABLE = """
CREATE TABLE audit_events (
    sequence INTEGER PRIMARY KEY,
    event_id TEXT NOT NULL UNIQUE,
    event_json BLOB NOT NULL,
    previous_hash TEXT NOT NULL,
    event_hash TEXT NOT NULL
)
"""

_CREATE_APPROVAL_RECORDS_TABLE = """
CREATE TABLE approval_records (
    record_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL UNIQUE,
    record_json BLOB NOT NULL,
    record_fingerprint TEXT NOT NULL
)
"""

# Version 2 consumption schema retained for migration validation.
_V2_CREATE_APPROVAL_CONSUMPTIONS_TABLE = """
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

# Version 3 adds a fingerprint covering the complete consumption record.
_CREATE_APPROVAL_CONSUMPTIONS_TABLE = """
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
        REFERENCES audit_events(event_id),
    consumption_fingerprint TEXT NOT NULL
)
"""

_EXPECTED_OBJECTS = {
    ("table", "audit_events"),
    ("table", "approval_records"),
    ("table", "approval_consumptions"),
}

_LEGACY_V1_OBJECTS = {
    ("table", "audit_events"),
}

_EXPECTED_COLUMNS = {
    "audit_events": [
        ("sequence", "INTEGER", 0, 1),
        ("event_id", "TEXT", 1, 0),
        ("event_json", "BLOB", 1, 0),
        ("previous_hash", "TEXT", 1, 0),
        ("event_hash", "TEXT", 1, 0),
    ],
    "approval_records": [
        ("record_id", "TEXT", 0, 1),
        ("request_id", "TEXT", 1, 0),
        ("record_json", "BLOB", 1, 0),
        ("record_fingerprint", "TEXT", 1, 0),
    ],
    "approval_consumptions": [
        ("approval_record_id", "TEXT", 0, 1),
        ("consumption_id", "TEXT", 1, 0),
        ("execution_id", "TEXT", 1, 0),
        ("consumed_at", "TEXT", 1, 0),
        ("manifest_fingerprint", "TEXT", 1, 0),
        ("repository_fingerprint", "TEXT", 1, 0),
        ("repository_revision", "TEXT", 1, 0),
        ("audit_event_id", "TEXT", 1, 0),
        ("consumption_fingerprint", "TEXT", 1, 0),
    ],
}

_V2_EXPECTED_COLUMNS = {
    "audit_events": _EXPECTED_COLUMNS["audit_events"],
    "approval_records": _EXPECTED_COLUMNS["approval_records"],
    "approval_consumptions": [
        ("approval_record_id", "TEXT", 0, 1),
        ("consumption_id", "TEXT", 1, 0),
        ("execution_id", "TEXT", 1, 0),
        ("consumed_at", "TEXT", 1, 0),
        ("manifest_fingerprint", "TEXT", 1, 0),
        ("repository_fingerprint", "TEXT", 1, 0),
        ("repository_revision", "TEXT", 1, 0),
        ("audit_event_id", "TEXT", 1, 0),
    ],
}

_EXPECTED_TABLE_SQL = {
    "audit_events": _CREATE_AUDIT_TABLE,
    "approval_records": _CREATE_APPROVAL_RECORDS_TABLE,
    "approval_consumptions": _CREATE_APPROVAL_CONSUMPTIONS_TABLE,
}

_V2_EXPECTED_TABLE_SQL = {
    "audit_events": _CREATE_AUDIT_TABLE,
    "approval_records": _CREATE_APPROVAL_RECORDS_TABLE,
    "approval_consumptions": _V2_CREATE_APPROVAL_CONSUMPTIONS_TABLE,
}


def _normalize_sql(sql: str) -> str:
    """Normalize SQL whitespace and case for schema comparison."""
    return re.sub(r"\s+", " ", sql).strip().lower()


class SQLiteAuditJournal:
    """Bounded, persistent, fail-closed SQLite audit journal."""

    def __init__(
        self,
        database_path: str | Path,
        max_events: int = DEFAULT_MAX_EVENTS,
        busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if not isinstance(database_path, (str, Path)):
            raise TypeError("database_path must be a string or Path.")

        if type(max_events) is not int:
            raise TypeError("max_events must be an integer.")

        if not 1 <= max_events <= MAX_ALLOWED_EVENTS:
            raise ValueError(
                f"max_events must be between 1 and {MAX_ALLOWED_EVENTS}."
            )

        if type(busy_timeout_ms) is not int:
            raise TypeError("busy_timeout_ms must be an integer.")

        if not 0 <= busy_timeout_ms <= 120_000:
            raise ValueError(
                "busy_timeout_ms must be between 0 and 120000."
            )

        path = Path(database_path)

        if str(database_path).strip() in ("", ":memory:"):
            raise ValueError(
                "A persistent filesystem database path is required."
            )

        if path.exists() and path.is_dir():
            raise ValueError("database_path must identify a file.")

        if not path.parent.exists():
            raise FileNotFoundError(
                "The database parent directory does not exist."
            )

        if clock is not None and not callable(clock):
            raise TypeError("clock must be callable.")

        self._path = path
        self._max_events = max_events
        self._busy_timeout_ms = busy_timeout_ms
        self._clock = (
            clock
            if clock is not None
            else lambda: datetime.now(timezone.utc)
        )
        self._lock = RLock()
        self._closed = False

        try:
            self._connection = sqlite3.connect(
                str(path),
                timeout=busy_timeout_ms / 1000,
                isolation_level=None,
                check_same_thread=False,
            )

            self._connection.execute(
                f"PRAGMA busy_timeout = {busy_timeout_ms}"
            )

            self._connection.execute("PRAGMA foreign_keys = ON")

            foreign_keys = self._connection.execute(
                "PRAGMA foreign_keys"
            ).fetchone()[0]

            if foreign_keys != 1:
                raise RuntimeError(
                    "SQLite foreign-key enforcement is required."
                )

            journal_mode = self._connection.execute(
                "PRAGMA journal_mode = DELETE"
            ).fetchone()[0]

            if journal_mode.lower() != "delete":
                raise RuntimeError(
                    "SQLite audit journal requires DELETE journal mode."
                )

            self._connection.execute("PRAGMA synchronous = FULL")

            synchronous = self._connection.execute(
                "PRAGMA synchronous"
            ).fetchone()[0]

            if synchronous != 2:
                raise RuntimeError(
                    "SQLite FULL synchronous mode is required."
                )

            self._initialize_database()

        except BaseException:
            connection = getattr(self, "_connection", None)

            if connection is not None:
                connection.close()

            self._closed = True
            raise

    def _utc_now(self) -> datetime:
        """Return a validated UTC timestamp from the configured clock."""
        value = self._clock()

        if type(value) is not datetime:
            raise TypeError("The journal clock must return a datetime.")

        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(
                "The journal clock must return a timezone-aware datetime."
            )

        if value.utcoffset().total_seconds() != 0:
            raise ValueError(
                "The journal clock must return a UTC datetime."
            )

        return value

    @property
    def database_path(self) -> Path:
        return self._path

    @property
    def max_events(self) -> int:
        return self._max_events

    @property
    def event_count(self) -> int:
        """Return the event count only after verifying journal integrity."""
        with self._lock:
            self._ensure_open()

            with self._read_transaction():
                return len(self._verify_database())

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("Audit journal is closed.")

    @contextmanager
    def _read_transaction(self) -> Iterator[None]:
        """Run multiple reads against one consistent database snapshot."""
        self._connection.execute("BEGIN")

        try:
            yield
            self._connection.execute("COMMIT")

        except BaseException:
            if self._connection.in_transaction:
                self._connection.execute("ROLLBACK")
            raise

    def _read_schema_objects(self) -> dict[tuple[str, str], str]:
        rows = self._connection.execute(
            """
            SELECT type, name, sql
            FROM sqlite_master
            WHERE substr(name, 1, 7) != 'sqlite_'
            ORDER BY type, name
            """
        ).fetchall()

        objects = {}

        for object_type, name, sql in rows:
            key = (object_type, name)

            if key in objects:
                raise RuntimeError(
                    "Audit database contains duplicate schema objects."
                )

            objects[key] = sql

        return objects

    def _validate_table(self, table_name: str) -> None:
        """Validate a table's exact SQL definition and column layout."""
        stored_sql = self._connection.execute(
            """
            SELECT sql
            FROM sqlite_master
            WHERE type = 'table' AND name = ?
            """,
            (table_name,),
        ).fetchone()

        if stored_sql is None or type(stored_sql[0]) is not str:
            raise RuntimeError(
                f"Audit database table {table_name} is missing."
            )

        if _normalize_sql(stored_sql[0]) != _normalize_sql(
            _EXPECTED_TABLE_SQL[table_name]
        ):
            raise RuntimeError(
                f"Audit database table {table_name} definition is invalid."
            )

        columns = self._connection.execute(
            f"PRAGMA table_info({table_name})"
        ).fetchall()

        actual_columns = [
            (
                row[1],
                row[2].upper(),
                row[3],
                row[5],
            )
            for row in columns
        ]

        if actual_columns != _EXPECTED_COLUMNS[table_name]:
            raise RuntimeError(
                f"Audit database table {table_name} columns are invalid."
            )

    def _validate_v1_schema(
        self,
        objects: dict[tuple[str, str], str],
    ) -> None:
        """Validate the exact original version 1 schema."""
        if set(objects) != _LEGACY_V1_OBJECTS:
            raise RuntimeError(
                "Version 1 audit database contains an unexpected schema object."
            )

        self._validate_table("audit_events")

    def _validate_schema_tables(
        self,
        objects: dict[tuple[str, str], str],
        expected_columns: dict[str, list[tuple[str, str, int, int]]],
        expected_sql: dict[str, str],
        version_label: str,
    ) -> None:
        """Validate exact table definitions and column layouts."""
        if set(objects) != _EXPECTED_OBJECTS:
            raise RuntimeError(
                f"Version {version_label} audit database contains "
                "an unexpected schema object."
            )

        for table_name in (
            "audit_events",
            "approval_records",
            "approval_consumptions",
        ):
            stored_sql = self._connection.execute(
                """
                SELECT sql
                FROM sqlite_master
                WHERE type = 'table' AND name = ?
                """,
                (table_name,),
            ).fetchone()

            if stored_sql is None or type(stored_sql[0]) is not str:
                raise RuntimeError(
                    f"Audit database table {table_name} is missing."
                )

            if _normalize_sql(stored_sql[0]) != _normalize_sql(
                expected_sql[table_name]
            ):
                raise RuntimeError(
                    f"Audit database table {table_name} definition is invalid."
                )

            columns = self._connection.execute(
                f"PRAGMA table_info({table_name})"
            ).fetchall()

            actual_columns = [
                (
                    row[1],
                    row[2].upper(),
                    row[3],
                    row[5],
                )
                for row in columns
            ]

            if actual_columns != expected_columns[table_name]:
                raise RuntimeError(
                    f"Audit database table {table_name} columns are invalid."
                )

        foreign_keys = self._connection.execute(
            "PRAGMA foreign_key_list(approval_consumptions)"
        ).fetchall()

        actual_relationships = {
            (row[2], row[3], row[4])
            for row in foreign_keys
        }

        expected_relationships = {
            ("approval_records", "approval_record_id", "record_id"),
            ("audit_events", "audit_event_id", "event_id"),
        }

        if actual_relationships != expected_relationships:
            raise RuntimeError(
                "Approval consumption foreign-key relationships are invalid."
            )

        violations = self._connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        if violations:
            raise RuntimeError(
                "Audit database contains foreign-key violations."
            )

    def _validate_v2_schema(
        self,
        objects: dict[tuple[str, str], str],
    ) -> None:
        """Validate the exact historical version 2 schema."""
        self._validate_schema_tables(
            objects,
            _V2_EXPECTED_COLUMNS,
            _V2_EXPECTED_TABLE_SQL,
            "2",
        )

    def _validate_v3_schema(
        self,
        objects: dict[tuple[str, str], str],
    ) -> None:
        """Validate the complete version 3 schema."""
        self._validate_schema_tables(
            objects,
            _EXPECTED_COLUMNS,
            _EXPECTED_TABLE_SQL,
            "3",
        )

    def _create_v3_tables(self) -> None:
        """Create the approval persistence tables for schema version 3."""
        self._connection.execute(_CREATE_APPROVAL_RECORDS_TABLE)
        self._connection.execute(_CREATE_APPROVAL_CONSUMPTIONS_TABLE)

    def _migrate_v2_to_v3(self) -> None:
        """Migrate a verified, unused version 2 database to version 3."""
        objects = self._read_schema_objects()
        self._validate_v2_schema(objects)

        # Version 2 consumption rows have no complete-record fingerprint.
        # Never retrospectively trust or bless those rows.
        consumption_count = self._connection.execute(
            "SELECT COUNT(*) FROM approval_consumptions"
        ).fetchone()[0]

        if type(consumption_count) is not int or consumption_count != 0:
            raise RuntimeError(
                "Version 2 database contains consumption records "
                "that cannot be independently verified."
            )

        self._connection.execute(
            "DROP TABLE approval_consumptions"
        )

        self._connection.execute(
            _CREATE_APPROVAL_CONSUMPTIONS_TABLE
        )

    def _initialize_database(self) -> None:
        """Create a new v3 journal or safely migrate and validate a journal."""
        with self._lock:
            self._ensure_open()
            self._connection.execute("BEGIN IMMEDIATE")

            try:
                application_id = self._connection.execute(
                    "PRAGMA application_id"
                ).fetchone()[0]

                user_version = self._connection.execute(
                    "PRAGMA user_version"
                ).fetchone()[0]

                objects = self._read_schema_objects()

                if not objects:
                    if application_id != 0 or user_version != 0:
                        raise RuntimeError(
                            "Empty database contains unexpected metadata."
                        )

                    self._connection.execute(_CREATE_AUDIT_TABLE)
                    self._create_v3_tables()

                    self._connection.execute(
                        f"PRAGMA application_id = {APPLICATION_ID}"
                    )

                    self._connection.execute(
                        f"PRAGMA user_version = {SCHEMA_VERSION}"
                    )

                else:
                    if application_id != APPLICATION_ID:
                        raise RuntimeError(
                            "Database application ID is not recognized."
                        )

                    if user_version == 1:
                        self._validate_v1_schema(objects)

                        # Verify original history before adding new tables.
                        self._verify_audit_chain()

                        self._create_v3_tables()

                        self._connection.execute(
                            f"PRAGMA user_version = {SCHEMA_VERSION}"
                        )

                    elif user_version == 2:
                        self._validate_v2_schema(objects)

                        # Verify the existing audit history before migration.
                        self._verify_audit_chain()

                        self._migrate_v2_to_v3()

                        self._connection.execute(
                            f"PRAGMA user_version = {SCHEMA_VERSION}"
                        )

                    elif user_version == SCHEMA_VERSION:
                        self._validate_v3_schema(objects)

                    else:
                        raise RuntimeError(
                            "Unsupported audit database schema version."
                        )

                # Validate the complete resulting schema.
                final_objects = self._read_schema_objects()
                self._validate_v3_schema(final_objects)

                # Verify the audit chain after migration or initialization.
                self._verify_database()

                self._connection.execute("COMMIT")

            except BaseException:
                if self._connection.in_transaction:
                    self._connection.execute("ROLLBACK")
                raise

    def _load_entries(self) -> tuple[AuditEntry, ...]:
        """Read and reconstruct all stored audit entries."""
        rows = self._connection.execute(
            """
            SELECT sequence, event_id, event_json,
                   previous_hash, event_hash
            FROM audit_events
            ORDER BY sequence ASC
            """
        ).fetchall()

        entries = []

        for row in rows:
            sequence, event_id, event_json, previous_hash, event_hash = row

            if type(event_json) is not bytes:
                raise RuntimeError(
                    "Stored audit event payload is not a byte sequence."
                )

            try:
                event = deserialize_audit_event(event_json)
            except (TypeError, ValueError) as exc:
                raise RuntimeError(
                    "Stored audit event payload is invalid."
                ) from exc

            if event.event_id != event_id:
                raise RuntimeError(
                    "Stored audit event identifier does not match."
                )

            entries.append(
                AuditEntry(
                    sequence=sequence,
                    event=event,
                    previous_hash=previous_hash,
                    event_hash=event_hash,
                )
            )

        return tuple(entries)

    def _verify_audit_chain(self) -> tuple[AuditEntry, ...]:
        """Verify stored audit entries and enforce configured capacity."""
        entries = self._load_entries()

        if len(entries) > self._max_events:
            raise RuntimeError(
                "Stored audit journal exceeds configured capacity."
            )

        if not verify_audit_entries(
            entries,
            max_events=self._max_events,
        ):
            raise RuntimeError(
                "Persistent audit journal integrity verification failed."
            )

        return entries

    def _load_approval_consumption_locked(
        self,
        approval_record_id: str,
        entries: tuple[AuditEntry, ...],
        approval_record: ApprovalRecord,
    ) -> ApprovalConsumption | None:
        """Load and verify one consumption against its approval and event."""
        row = self._connection.execute(
            """
            SELECT
                consumption_id,
                execution_id,
                consumed_at,
                manifest_fingerprint,
                repository_fingerprint,
                repository_revision,
                audit_event_id
            FROM approval_consumptions
            WHERE approval_record_id = ?
            """,
            (approval_record_id,),
        ).fetchone()

        if row is None:
            return None

        (
            consumption_id,
            execution_id,
            consumed_at,
            manifest_fingerprint,
            repository_fingerprint,
            repository_revision,
            audit_event_id,
        ) = row

        if type(consumed_at) is not str:
            raise ValueError("Stored consumption timestamp is invalid.")

        try:
            parsed_timestamp = datetime.fromisoformat(consumed_at)
        except ValueError as exc:
            raise ValueError(
                "Stored consumption timestamp is invalid."
            ) from exc

        consumption = ApprovalConsumption(
            approval_record_id=approval_record_id,
            consumption_id=consumption_id,
            execution_id=execution_id,
            consumed_at=parsed_timestamp,
            manifest_fingerprint=manifest_fingerprint,
            repository_fingerprint=repository_fingerprint,
            repository_revision=repository_revision,
            audit_event_id=audit_event_id,
        )

        canonical_timestamp = consumption.consumed_at.isoformat(
            timespec="microseconds"
        )

        if canonical_timestamp != consumed_at:
            raise ValueError(
                "Stored consumption timestamp is not canonical."
            )

        fingerprint_row = self._connection.execute(
            """
            SELECT consumption_fingerprint
            FROM approval_consumptions
            WHERE approval_record_id = ?
            """,
            (approval_record_id,),
        ).fetchone()

        if fingerprint_row is None or type(fingerprint_row[0]) is not str:
            raise ValueError(
                "Stored consumption fingerprint is invalid."
            )

        calculated_fingerprint = fingerprint_approval_consumption(
            consumption
        )

        if calculated_fingerprint != fingerprint_row[0]:
            raise ValueError(
                "Stored consumption fingerprint does not match."
            )

        request = approval_record.approval_request

        if (
            consumption.manifest_fingerprint
            != request.execution_manifest_fingerprint
            or consumption.repository_fingerprint
            != request.repository_fingerprint
            or consumption.repository_revision
            != request.repository_revision
        ):
            raise ValueError(
                "Consumption does not match its approved execution scope."
            )

        matching_events = [
            entry.event
            for entry in entries
            if entry.event.event_id == consumption.audit_event_id
        ]

        if len(matching_events) != 1:
            raise ValueError(
                "Consumption must have exactly one authorization event."
            )

        event = matching_events[0]

        expected_values = {
            "event_type": "execution.authorization_granted",
            "outcome": "authorized",
            "occurred_at": consumption.consumed_at,
            "actor_subject": approval_record.approver_subject,
            "identity_provider": approval_record.identity_provider,
            "approval_request_id": request.request_id,
            "approval_record_id": approval_record.record_id,
            "execution_id": consumption.execution_id,
            "reason": None,
            "policy_version": request.policy_version,
            "repository_revision": consumption.repository_revision,
            "manifest_fingerprint": consumption.manifest_fingerprint,
        }

        for field_name, expected_value in expected_values.items():
            if getattr(event, field_name) != expected_value:
                raise ValueError(
                    "Authorization event does not match consumption: "
                    f"{field_name}."
                )

        return consumption

    def _verify_database(self) -> tuple[AuditEntry, ...]:
        """Verify the audit chain and all persisted approval records."""
        entries = self._verify_audit_chain()

        approval_rows = self._connection.execute(
            """
            SELECT record_id
            FROM approval_records
            ORDER BY record_id ASC
            """
        ).fetchall()

        try:
            for row in approval_rows:
                record_id = row[0]

                if type(record_id) is not str or not record_id:
                    raise ValueError(
                        "Stored approval record identifier is invalid."
                    )

                record = self._load_approval_record_locked(
                    record_id,
                    entries,
                )

                if record is None:
                    raise ValueError(
                        "Stored approval record is missing."
                    )

        except (TypeError, ValueError, sqlite3.Error) as exc:
            raise RuntimeError(
                "Persistent approval record integrity verification failed."
            ) from exc

        consumption_rows = self._connection.execute(
            """
            SELECT approval_record_id
            FROM approval_consumptions
            ORDER BY approval_record_id ASC
            """
        ).fetchall()

        try:
            verified_authorization_event_ids = set()

            for row in consumption_rows:
                approval_record_id = row[0]

                if (
                    type(approval_record_id) is not str
                    or not approval_record_id
                ):
                    raise ValueError(
                        "Stored consumption approval identifier is invalid."
                    )

                approval_record = self._load_approval_record_locked(
                    approval_record_id,
                    entries,
                )

                if approval_record is None:
                    raise ValueError(
                        "Consumption references a missing approval record."
                    )

                consumption = self._load_approval_consumption_locked(
                    approval_record_id,
                    entries,
                    approval_record,
                )

                if consumption is None:
                    raise ValueError(
                        "Stored consumption record is missing."
                    )

                if (
                    consumption.audit_event_id
                    in verified_authorization_event_ids
                ):
                    raise ValueError(
                        "Multiple consumptions reference the same authorization event."
                    )

                verified_authorization_event_ids.add(
                    consumption.audit_event_id
                )

            for entry in entries:
                if (
                    entry.event.event_type
                    == "execution.authorization_granted"
                    and entry.event.event_id
                    not in verified_authorization_event_ids
                ):
                    raise ValueError(
                        "Authorization event has no matching consumption record."
                    )


        except (TypeError, ValueError, sqlite3.Error) as exc:
            raise RuntimeError(
                "Persistent approval consumption integrity verification failed."
            ) from exc

        try:
            self._verify_execution_lifecycle(entries)
        except (TypeError, ValueError, sqlite3.Error) as exc:
            raise RuntimeError(
                "Persistent execution lifecycle integrity verification failed."
            ) from exc

        return entries


    def _verify_execution_lifecycle(
        self,
        entries: tuple[AuditEntry, ...],
    ) -> None:
        """Verify execution lifecycle events against persisted authorization."""
        authorizations = {}

        for entry in entries:
            event = entry.event

            if event.event_type != "execution.authorization_granted":
                continue

            if event.execution_id is None:
                raise ValueError(
                    "Execution authorization has no execution identifier."
                )

            if event.execution_id in authorizations:
                raise ValueError(
                    "Execution identifier has multiple authorizations."
                )

            authorizations[event.execution_id] = (
                entry.sequence,
                event,
            )

        states = {}
        last_timestamps = {}

        expected_outcomes = {
            "execution.started": "started",
            "execution.completed": "succeeded",
            "execution.failed": "failed",
            "policy.violation": "denied",
        }

        correlated_fields = (
            "actor_subject",
            "identity_provider",
            "approval_request_id",
            "approval_record_id",
            "execution_id",
            "policy_version",
            "repository_revision",
            "manifest_fingerprint",
        )

        for entry in entries:
            event = entry.event

            if event.event_type not in _EXECUTION_CORRELATED_EVENT_TYPES:
                continue

            if event.execution_id is None:
                if event.event_type == "policy.violation":
                    continue

                raise ValueError(
                    "Execution lifecycle event has no execution identifier."
                )

            authorization_data = authorizations.get(event.execution_id)

            if authorization_data is None:
                raise ValueError(
                    "Execution lifecycle event has no persisted authorization."
                )

            authorization_sequence, authorization = authorization_data

            if entry.sequence <= authorization_sequence:
                raise ValueError(
                    "Execution lifecycle event precedes its authorization."
                )

            for field_name in correlated_fields:
                if getattr(event, field_name) != getattr(
                    authorization,
                    field_name,
                ):
                    raise ValueError(
                        "Execution lifecycle event does not match authorization: "
                        f"{field_name}."
                    )

            if event.outcome != expected_outcomes[event.event_type]:
                raise ValueError(
                    "Execution lifecycle event has an invalid outcome."
                )

            previous_timestamp = last_timestamps.get(
                event.execution_id,
                authorization.occurred_at,
            )

            if event.occurred_at < previous_timestamp:
                raise ValueError(
                    "Execution lifecycle timestamps are not chronological."
                )

            state = states.get(event.execution_id, "authorized")

            if event.event_type == "execution.started":
                if state != "authorized":
                    raise ValueError(
                        "Execution can only be started once after authorization."
                    )

                states[event.execution_id] = "started"

            elif event.event_type == "policy.violation":
                if state != "started":
                    raise ValueError(
                        "Execution policy violations require a started execution."
                    )

            elif event.event_type in _EXECUTION_TERMINAL_EVENT_TYPES:
                if state != "started":
                    raise ValueError(
                        "Execution termination requires a started execution."
                    )

                states[event.execution_id] = "terminal"

            last_timestamps[event.execution_id] = event.occurred_at

    def append(self, event: AuditEvent) -> AuditEntry:
        """Atomically verify and append one standalone audit event."""
        if type(event) is not AuditEvent:
            raise TypeError("event must be an exact AuditEvent.")

        event_json = serialize_audit_event(event)
        validated_event = deserialize_audit_event(event_json)


        reserved_event_types = {
            "approval.approved",
            "approval.rejected",
            "execution.authorization_granted",
            *_EXECUTION_LIFECYCLE_EVENT_TYPES,
        }

        if (
            validated_event.event_type in reserved_event_types
            or (
                validated_event.event_type == "policy.violation"
                and validated_event.execution_id is not None
            )
        ):
            raise ValueError(
                f"Event type {validated_event.event_type!r} must be persisted "
                "through its dedicated journal operation."
            )

        with self._lock:
            self._ensure_open()
            self._connection.execute("BEGIN IMMEDIATE")

            try:
                entries = self._verify_database()

                if len(entries) >= self._max_events:
                    raise OverflowError(
                        "Audit journal capacity reached."
                    )

                sequence = len(entries) + 1

                previous_hash = (
                    entries[-1].event_hash
                    if entries
                    else ZERO_HASH
                )

                event_hash = calculate_event_hash(
                    sequence,
                    previous_hash,
                    validated_event,
                )

                entry = AuditEntry(
                    sequence=sequence,
                    event=validated_event,
                    previous_hash=previous_hash,
                    event_hash=event_hash,
                )

                self._connection.execute(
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
                        validated_event.event_id,
                        event_json,
                        previous_hash,
                        event_hash,
                    ),
                )

                self._connection.execute("COMMIT")
                return entry

            except BaseException:
                if self._connection.in_transaction:
                    self._connection.execute("ROLLBACK")
                raise


    def record_execution_event(
        self,
        event: AuditEvent,
    ) -> AuditEntry:
        """Atomically validate and record an execution lifecycle event."""
        if type(event) is not AuditEvent:
            raise TypeError("event must be an exact AuditEvent.")

        event_json = serialize_audit_event(event)
        validated_event = deserialize_audit_event(event_json)

        if validated_event.event_type not in _EXECUTION_CORRELATED_EVENT_TYPES:
            raise ValueError(
                "Event must be an execution lifecycle or correlated "
                "policy violation event."
            )

        if validated_event.execution_id is None:
            raise ValueError(
                "Execution lifecycle events require an execution identifier."
            )

        with self._lock:
            self._ensure_open()
            self._connection.execute("BEGIN IMMEDIATE")

            try:
                entries = self._verify_database()

                if len(entries) >= self._max_events:
                    raise OverflowError(
                        "Audit journal capacity reached."
                    )

                sequence = len(entries) + 1
                previous_hash = (
                    entries[-1].event_hash
                    if entries
                    else ZERO_HASH
                )

                event_hash = calculate_event_hash(
                    sequence,
                    previous_hash,
                    validated_event,
                )

                entry = AuditEntry(
                    sequence=sequence,
                    event=validated_event,
                    previous_hash=previous_hash,
                    event_hash=event_hash,
                )

                candidate_entries = (*entries, entry)

                self._verify_execution_lifecycle(candidate_entries)

                self._connection.execute(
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
                        validated_event.event_id,
                        event_json,
                        previous_hash,
                        event_hash,
                    ),
                )

                self._connection.execute("COMMIT")
                return entry

            except BaseException:
                if self._connection.in_transaction:
                    self._connection.execute("ROLLBACK")
                raise

    def store_approval(
        self,
        record: ApprovalRecord,
        event: AuditEvent,
    ) -> AuditEntry:
        """Atomically persist an approval record and its audit event."""
        record_json = serialize_approval_record(record)
        validated_record = deserialize_approval_record(record_json)

        event_json = serialize_audit_event(event)
        validated_event = deserialize_audit_event(event_json)

        validate_approval_event(validated_record, validated_event)

        record_fingerprint = fingerprint_approval_record(
            validated_record
        )

        if not record_json or not record_fingerprint or not event_json:
            raise ValueError("Approval serialization is invalid.")

        with self._lock:
            self._ensure_open()
            self._connection.execute("BEGIN IMMEDIATE")

            try:
                entries = self._verify_database()

                if len(entries) >= self._max_events:
                    raise OverflowError(
                        "Audit journal capacity reached."
                    )

                existing_record = self._connection.execute(
                    """
                    SELECT 1
                    FROM approval_records
                    WHERE record_id = ? OR request_id = ?
                    """,
                    (
                        validated_record.record_id,
                        validated_record.approval_request.request_id,
                    ),
                ).fetchone()

                if existing_record is not None:
                    raise ValueError(
                        "Approval record or request already exists."
                    )

                existing_event = self._connection.execute(
                    """
                    SELECT 1
                    FROM audit_events
                    WHERE event_id = ?
                    """,
                    (validated_event.event_id,),
                ).fetchone()

                if existing_event is not None:
                    raise ValueError(
                        "Audit event identifier already exists."
                    )

                sequence = len(entries) + 1
                previous_hash = (
                    entries[-1].event_hash
                    if entries
                    else ZERO_HASH
                )

                event_hash = calculate_event_hash(
                    sequence,
                    previous_hash,
                    validated_event,
                )

                entry = AuditEntry(
                    sequence=sequence,
                    event=validated_event,
                    previous_hash=previous_hash,
                    event_hash=event_hash,
                )

                self._connection.execute(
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
                        validated_record.record_id,
                        validated_record.approval_request.request_id,
                        record_json,
                        record_fingerprint,
                    ),
                )

                self._connection.execute(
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
                        validated_event.event_id,
                        event_json,
                        previous_hash,
                        event_hash,
                    ),
                )

                self._connection.execute("COMMIT")
                return entry

            except BaseException:
                if self._connection.in_transaction:
                    self._connection.execute("ROLLBACK")
                raise

    def consume_approval(
        self,
        approval_record_id: str,
        manifest_fingerprint: str,
        repository_fingerprint: str,
        repository_revision: str,
        policy: ApprovalPolicy,
    ) -> ApprovalConsumption:
        """Atomically consume an approved execution authorization once."""
        if type(approval_record_id) is not str or not approval_record_id:
            raise ValueError(
                "approval_record_id must be a non-empty string."
            )

        if type(manifest_fingerprint) is not str:
            raise TypeError("manifest_fingerprint must be a string.")

        if type(repository_fingerprint) is not str:
            raise TypeError("repository_fingerprint must be a string.")

        if type(repository_revision) is not str:
            raise TypeError("repository_revision must be a string.")

        if type(policy) is not ApprovalPolicy:
            raise TypeError("policy must be an exact ApprovalPolicy.")

        validated_policy = ApprovalPolicy(
            version=policy.version,
            max_request_lifetime_seconds=(
                policy.max_request_lifetime_seconds
            ),
            allowed_identity_providers=(
                policy.allowed_identity_providers
            ),
            require_rejection_reason=(
                policy.require_rejection_reason
            ),
        )
        with self._lock:
            self._ensure_open()
            self._connection.execute("BEGIN IMMEDIATE")

            try:
                entries = self._verify_database()

                if len(entries) >= self._max_events:
                    raise OverflowError(
                        "Audit journal capacity reached."
                    )

                approval_record = self._load_approval_record_locked(
                    approval_record_id,
                    entries,
                )

                if approval_record is None:
                    raise PermissionError(
                        "Approval record does not exist."
                    )

                now = self._utc_now()

                validated_policy.validate_execution_approval(
                    approval_record,
                    now,
                )

                approval_request = approval_record.approval_request

                if (
                    manifest_fingerprint
                    != approval_request.execution_manifest_fingerprint
                ):
                    raise PermissionError(
                        "Execution manifest does not match the approved manifest."
                    )

                if (
                    repository_fingerprint
                    != approval_request.repository_fingerprint
                ):
                    raise PermissionError(
                        "Repository fingerprint does not match the approved repository."
                    )

                if (
                    repository_revision
                    != approval_request.repository_revision
                ):
                    raise PermissionError(
                        "Repository revision does not match the approved revision."
                    )

                existing_consumption = self._connection.execute(
                    """
                    SELECT 1
                    FROM approval_consumptions
                    WHERE approval_record_id = ?
                    """,
                    (approval_record_id,),
                ).fetchone()

                if existing_consumption is not None:
                    raise PermissionError(
                        "Approval has already been consumed."
                    )

                consumption_id = str(uuid4())
                execution_id = str(uuid4())
                audit_event_id = str(uuid4())

                consumption = ApprovalConsumption(
                    approval_record_id=approval_record.record_id,
                    consumption_id=consumption_id,
                    execution_id=execution_id,
                    consumed_at=now,
                    manifest_fingerprint=manifest_fingerprint,
                    repository_fingerprint=repository_fingerprint,
                    repository_revision=repository_revision,
                    audit_event_id=audit_event_id,
                )

                event = AuditEvent(
                    event_id=audit_event_id,
                    event_type="execution.authorization_granted",
                    occurred_at=now,
                    actor_subject=approval_record.approver_subject,
                    identity_provider=approval_record.identity_provider,
                    approval_request_id=approval_request.request_id,
                    approval_record_id=approval_record.record_id,
                    execution_id=execution_id,
                    outcome="authorized",
                    reason=None,
                    policy_version=approval_request.policy_version,
                    repository_revision=repository_revision,
                    manifest_fingerprint=manifest_fingerprint,
                )

                event_json = serialize_audit_event(event)
                consumption_fingerprint = (
                    fingerprint_approval_consumption(consumption)
                )

                if not event_json or not consumption_fingerprint:
                    raise ValueError(
                        "Approval consumption serialization is invalid."
                    )

                sequence = len(entries) + 1
                previous_hash = (
                    entries[-1].event_hash
                    if entries
                    else ZERO_HASH
                )

                event_hash = calculate_event_hash(
                    sequence,
                    previous_hash,
                    event,
                )

                self._connection.execute(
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

                self._connection.execute(
                    """
                    INSERT INTO approval_consumptions (
                        approval_record_id,
                        consumption_id,
                        execution_id,
                        consumed_at,
                        manifest_fingerprint,
                        repository_fingerprint,
                        repository_revision,
                        audit_event_id,
                        consumption_fingerprint
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        consumption.approval_record_id,
                        consumption.consumption_id,
                        consumption.execution_id,
                        consumption.consumed_at.isoformat(
                            timespec="microseconds"
                        ),
                        consumption.manifest_fingerprint,
                        consumption.repository_fingerprint,
                        consumption.repository_revision,
                        consumption.audit_event_id,
                        consumption_fingerprint,
                    ),
                )

                # Verify both records and their relationship before commit.
                self._verify_database()

                self._connection.execute("COMMIT")
                return consumption

            except BaseException:
                if self._connection.in_transaction:
                    self._connection.execute("ROLLBACK")
                raise

    def _load_approval_record_locked(
        self,
        record_id: str,
        entries: tuple[AuditEntry, ...],
    ) -> ApprovalRecord | None:
        """Load and verify one approval record against its audit event."""
        row = self._connection.execute(
            """
            SELECT request_id, record_json, record_fingerprint
            FROM approval_records
            WHERE record_id = ?
            """,
            (record_id,),
        ).fetchone()

        if row is None:
            return None

        request_id, record_json, stored_fingerprint = row

        if type(record_json) is not bytes:
            raise ValueError(
                "Stored approval payload is not bytes."
            )

        if type(stored_fingerprint) is not str:
            raise ValueError(
                "Stored approval fingerprint is invalid."
            )

        record = deserialize_approval_record(record_json)

        calculated_fingerprint = fingerprint_approval_record(record)

        if calculated_fingerprint != stored_fingerprint:
            raise ValueError(
                "Stored approval fingerprint does not match."
            )

        if (
            record.record_id != record_id
            or record.approval_request.request_id != request_id
        ):
            raise ValueError(
                "Stored approval identifiers do not match."
            )

        matching_events = [
            entry.event
            for entry in entries
            if (
                entry.event.approval_record_id == record_id
                and entry.event.event_type in (
                    "approval.approved",
                    "approval.rejected",
                )
            )
        ]

        if len(matching_events) != 1:
            raise ValueError(
                "Approval record must have exactly one "
                "approval decision audit event."
            )

        validate_approval_event(record, matching_events[0])

        return record

    def get_approval_record(
        self,
        record_id: str,
    ) -> ApprovalRecord | None:
        """Retrieve an approval record after verifying its integrity."""
        if type(record_id) is not str or not record_id:
            raise ValueError("record_id must be a non-empty string.")

        with self._lock:
            self._ensure_open()

            try:
                with self._read_transaction():
                    entries = self._verify_database()

                    return self._load_approval_record_locked(
                        record_id,
                        entries,
                    )

            except (
                TypeError,
                ValueError,
                sqlite3.Error,
            ) as exc:
                raise RuntimeError(
                    "Stored approval record integrity verification failed."
                ) from exc

    def snapshot(self) -> tuple[AuditEntry, ...]:
        """Return an immutable, independently verified journal snapshot."""
        with self._lock:
            self._ensure_open()

            with self._read_transaction():
                return self._verify_database()

    def verify(self) -> bool:
        """Verify the complete persistent hash chain."""
        with self._lock:
            self._ensure_open()

            try:
                with self._read_transaction():
                    self._verify_database()

                    violations = self._connection.execute(
                        "PRAGMA foreign_key_check"
                    ).fetchall()

                    if violations:
                        return False

            except (
                sqlite3.Error,
                RuntimeError,
                TypeError,
                ValueError,
                OverflowError,
            ):
                return False

            return True

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        with self._lock:
            if not self._closed:
                self._connection.close()
                self._closed = True

    def __enter__(self) -> "SQLiteAuditJournal":
        with self._lock:
            self._ensure_open()

        return self

    def __exit__(
        self,
        exc_type: Any,
        exc_value: Any,
        traceback: Any,
    ) -> None:
        self.close()
