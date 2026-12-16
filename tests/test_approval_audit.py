
"""Integration tests for PRAMAN approval-to-audit recording."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from framework.agents.models import (
    AgentEvidence,
    AgentRequest,
    QAPlan,
    QAPlanStep,
)
from framework.approval.audit import AuditedApprovalEngine
from framework.approval.engine import ApprovalEngine
from framework.approval.identity import AuthenticatedPrincipal
from framework.approval.models import (
    ApprovalRequest,
    fingerprint_agent_request,
    fingerprint_qa_plan,
)
from framework.approval.policies import ApprovalPolicy
from framework.audit.journal import AuditJournal
from framework.audit.approval_validation import validate_approval_event
from framework.audit.models import AuditEvent
from framework.audit.sqlite_journal import (
    SQLiteAuditJournal,
    _V2_CREATE_APPROVAL_CONSUMPTIONS_TABLE,
    SCHEMA_VERSION,
)
from framework.execution.models import ApprovalConsumption
from framework.execution.serialization import (
    fingerprint_approval_consumption,
)


NOW = datetime(2026, 12, 5, 7, 0, tzinfo=timezone.utc)


class FakeIdentityProvider:
    def __init__(self, error=None):
        self._error = error
        self.calls = 0

    @property
    def provider_name(self):
        return "test-provider"

    def authenticate(self):
        self.calls += 1

        if self._error is not None:
            raise self._error

        return AuthenticatedPrincipal(
            subject="user-123",
            provider="test-provider",
            assertion_id="assertion-001",
            authenticated_at=NOW - timedelta(minutes=1),
            expires_at=NOW + timedelta(minutes=10),
        )


def make_request():
    evidence = AgentEvidence(
        evidence_id="repo-001",
        source_type="repository",
        source_path="tests/test_example.py",
        start_line=1,
        end_line=2,
        content="def test_example():\n    assert True\n",
    )

    agent_request = AgentRequest(
        objective="Verify example behavior",
        evidence=(evidence,),
        repository_revision="a" * 40,
        constraints=("Do not modify source files.",),
    )

    step = QAPlanStep(
        step_id="step-1",
        step_type="automated_test",
        title="Run example test",
        description="Verify the example test.",
        rationale="Evidence identifies the test.",
        expected_result="The test passes.",
        priority="high",
        evidence_refs=("repo-001",),
    )

    plan = QAPlan(
        summary="Verify example behavior.",
        steps=(step,),
        limitations=(),
    )

    return ApprovalRequest(
        request_id=str(uuid4()),
        request_fingerprint=fingerprint_agent_request(agent_request),
        plan_fingerprint=fingerprint_qa_plan(plan),
        repository_fingerprint="b" * 64,
        repository_revision="a" * 40,
        execution_manifest_fingerprint="c" * 64,
        policy_version="1.0",
        created_at=NOW - timedelta(minutes=2),
        expires_at=NOW + timedelta(minutes=13),
    )


def make_engine(provider=None):
    identity_provider = (
        provider if provider is not None else FakeIdentityProvider()
    )

    approval_engine = ApprovalEngine(
        policy=ApprovalPolicy(
            version="1.0",
            max_request_lifetime_seconds=900,
            allowed_identity_providers=("test-provider",),
            require_rejection_reason=True,
        ),
        identity_provider=identity_provider,
        clock=lambda: NOW,
    )

    return approval_engine, identity_provider


def make_audit_event():
    """Create a valid event for filling a test journal."""
    return AuditEvent(
        event_id=str(uuid4()),
        event_type="policy.violation",
        occurred_at=NOW,
        outcome="denied",
        reason="Test capacity reservation.",
    )


def test_audited_engine_records_approved_decision():
    approval_engine, provider = make_engine()
    journal = AuditJournal()

    audited_engine = AuditedApprovalEngine(
        approval_engine,
        journal,
    )

    record = audited_engine.submit_decision(
        make_request(),
        "approved",
    )

    entries = journal.snapshot()

    assert len(entries) == 1
    assert journal.verify() is True
    assert record.decision.decision == "approved"
    assert provider.calls == 1

    event = entries[0].event

    assert event.event_type == "approval.approved"
    assert event.outcome == "approved"
    assert event.approval_request_id == record.approval_request.request_id
    assert event.approval_record_id == record.record_id
    assert event.actor_subject == "user-123"
    assert event.identity_provider == "test-provider"
    assert event.occurred_at == record.decision.decided_at
    assert event.policy_version == "1.0"
    assert event.repository_revision == "a" * 40
    assert event.manifest_fingerprint == "c" * 64
    assert event.reason is None


def test_audited_engine_records_rejected_decision_and_reason():
    approval_engine, provider = make_engine()
    journal = AuditJournal()

    audited_engine = AuditedApprovalEngine(
        approval_engine,
        journal,
    )

    record = audited_engine.submit_decision(
        make_request(),
        "rejected",
        "The test scope is too broad.",
    )

    assert len(journal.snapshot()) == 1
    assert journal.verify() is True
    assert record.decision.decision == "rejected"
    assert provider.calls == 1

    event = journal.snapshot()[0].event

    assert event.event_type == "approval.rejected"
    assert event.outcome == "rejected"
    assert event.approval_record_id == record.record_id
    assert event.actor_subject == "user-123"
    assert event.identity_provider == "test-provider"
    assert event.reason == "The test scope is too broad."


def test_authentication_failure_creates_no_audit_event():
    provider = FakeIdentityProvider(
        error=PermissionError("Authentication denied.")
    )
    approval_engine, _ = make_engine(provider)
    journal = AuditJournal()

    audited_engine = AuditedApprovalEngine(
        approval_engine,
        journal,
    )

    with pytest.raises(PermissionError, match="Authentication denied"):
        audited_engine.submit_decision(
            make_request(),
            "approved",
        )

    assert provider.calls == 1
    assert journal.snapshot() == ()
    assert journal.verify() is True


def test_invalid_decision_creates_no_audit_event():
    approval_engine, provider = make_engine()
    journal = AuditJournal()

    audited_engine = AuditedApprovalEngine(
        approval_engine,
        journal,
    )

    with pytest.raises(ValueError):
        audited_engine.submit_decision(
            make_request(),
            "maybe",
        )

    assert provider.calls == 1
    assert journal.snapshot() == ()
    assert journal.verify() is True


def test_rejection_without_required_reason_creates_no_audit_event():
    approval_engine, provider = make_engine()
    journal = AuditJournal()

    audited_engine = AuditedApprovalEngine(
        approval_engine,
        journal,
    )

    with pytest.raises(PermissionError, match="reason is required"):
        audited_engine.submit_decision(
            make_request(),
            "rejected",
        )

    assert provider.calls == 1
    assert journal.snapshot() == ()


def test_full_journal_prevents_returning_approval_record():
    approval_engine, provider = make_engine()
    journal = AuditJournal(max_events=1)

    journal.append(make_audit_event())
    original_snapshot = journal.snapshot()

    audited_engine = AuditedApprovalEngine(
        approval_engine,
        journal,
    )

    with pytest.raises(OverflowError, match="capacity"):
        audited_engine.submit_decision(
            make_request(),
            "approved",
        )

    assert provider.calls == 1
    assert journal.snapshot() == original_snapshot
    assert journal.verify() is True


def test_in_memory_journal_rejects_modified_approval_fingerprint():
    approval_engine, _ = make_engine()
    journal = AuditJournal()

    audited_engine = AuditedApprovalEngine(
        approval_engine,
        journal,
    )

    record = audited_engine.submit_decision(
        make_request(),
        "approved",
    )

    # Simulate unauthorized modification of the stored fingerprint.
    journal._approval_fingerprints[record.record_id] = "0" * 64

    with pytest.raises(
        RuntimeError,
        match="integrity verification failed",
    ):
        journal.get_approval_record(record.record_id)

    # The audit event hash chain remains independently valid.
    assert journal.verify() is True


def test_audited_engine_rejects_invalid_approval_engine():
    with pytest.raises(TypeError, match="ApprovalEngine"):
        AuditedApprovalEngine(
            object(),
            AuditJournal(),
        )


def test_audited_engine_rejects_invalid_audit_journal():
    approval_engine, provider = make_engine()

    with pytest.raises(TypeError, match="AuditJournal"):
        AuditedApprovalEngine(
            approval_engine,
            object(),
        )

    assert provider.calls == 0


def test_audited_engine_records_decision_in_sqlite_journal(tmp_path):
    approval_engine, provider = make_engine()
    database_path = tmp_path / "approval-audit.db"

    with SQLiteAuditJournal(database_path) as journal:
        audited_engine = AuditedApprovalEngine(
            approval_engine,
            journal,
        )

        record = audited_engine.submit_decision(
            make_request(),
            "approved",
        )

        entries = journal.snapshot()

        assert len(entries) == 1
        assert journal.event_count == 1
        assert journal.verify() is True
        assert record.decision.decision == "approved"
        assert provider.calls == 1

        event = entries[0].event

        assert event.event_type == "approval.approved"
        assert event.approval_record_id == record.record_id
        assert event.actor_subject == "user-123"

        stored_record = journal.get_approval_record(record.record_id)

        assert stored_record == record

    # Both the approval record and audit event must survive reopening.
    with SQLiteAuditJournal(database_path) as reopened:
        entries = reopened.snapshot()
        restored_record = reopened.get_approval_record(record.record_id)

        assert len(entries) == 1
        assert entries[0].event.event_type == "approval.approved"
        assert restored_record == record
        assert restored_record.approval_request.request_id == (
            record.approval_request.request_id
        )
        assert reopened.verify() is True


def test_sqlite_journal_rejects_modified_approval_fingerprint(tmp_path):
    approval_engine, _ = make_engine()
    database_path = tmp_path / "approval-fingerprint.db"

    with SQLiteAuditJournal(database_path) as journal:
        audited_engine = AuditedApprovalEngine(
            approval_engine,
            journal,
        )

        record = audited_engine.submit_decision(
            make_request(),
            "approved",
        )

        journal._connection.execute(
            """
            UPDATE approval_records
            SET record_fingerprint = ?
            WHERE record_id = ?
            """,
            ("0" * 64, record.record_id),
        )

        with pytest.raises(
            RuntimeError,
            match="integrity verification failed",
        ):
            journal.get_approval_record(record.record_id)


def test_sqlite_journal_rejects_malformed_approval_payload(tmp_path):
    approval_engine, _ = make_engine()
    database_path = tmp_path / "approval-payload.db"

    with SQLiteAuditJournal(database_path) as journal:
        audited_engine = AuditedApprovalEngine(
            approval_engine,
            journal,
        )

        record = audited_engine.submit_decision(
            make_request(),
            "approved",
        )

        journal._connection.execute(
            """
            UPDATE approval_records
            SET record_json = ?
            WHERE record_id = ?
            """,
            (b"not-valid-json", record.record_id),
        )

        with pytest.raises(
            RuntimeError,
            match="integrity verification failed",
        ):
            journal.get_approval_record(record.record_id)


def test_sqlite_approval_storage_rolls_back_when_audit_insert_fails(
    tmp_path,
):
    approval_engine, provider = make_engine()
    database_path = tmp_path / "approval-rollback.db"

    with SQLiteAuditJournal(database_path) as journal:
        # Simulate a database failure after the approval-record insert.
        journal._connection.execute(
            """
            CREATE TRIGGER reject_approval_audit_insert
            BEFORE INSERT ON audit_events
            BEGIN
                SELECT RAISE(ABORT, 'simulated audit insert failure');
            END
            """
        )

        audited_engine = AuditedApprovalEngine(
            approval_engine,
            journal,
        )

        with pytest.raises(
            sqlite3.IntegrityError,
            match="simulated audit insert failure",
        ):
            audited_engine.submit_decision(
                make_request(),
                "approved",
            )

        approval_count = journal._connection.execute(
            "SELECT COUNT(*) FROM approval_records"
        ).fetchone()[0]

        event_count = journal._connection.execute(
            "SELECT COUNT(*) FROM audit_events"
        ).fetchone()[0]

        assert approval_count == 0
        assert event_count == 0
        assert journal.verify() is True
        assert provider.calls == 1


def test_sqlite_consumes_approval_once_and_records_authorization(
    tmp_path,
):
    approval_engine, provider = make_engine()
    database_path = tmp_path / "approval-consumption.db"

    policy = ApprovalPolicy(
        version="1.0",
        max_request_lifetime_seconds=900,
        allowed_identity_providers=("test-provider",),
        require_rejection_reason=True,
    )

    with SQLiteAuditJournal(
        database_path,
        clock=lambda: NOW,
    ) as journal:
        audited_engine = AuditedApprovalEngine(
            approval_engine,
            journal,
        )

        record = audited_engine.submit_decision(
            make_request(),
            "approved",
        )

        consumption = journal.consume_approval(
            approval_record_id=record.record_id,
            manifest_fingerprint="c" * 64,
            repository_fingerprint="b" * 64,
            repository_revision="a" * 40,
            policy=policy,
        )

        assert consumption.approval_record_id == record.record_id
        assert consumption.manifest_fingerprint == "c" * 64
        assert consumption.repository_fingerprint == "b" * 64
        assert consumption.repository_revision == "a" * 40

        entries = journal.snapshot()

        assert len(entries) == 2
        assert entries[-1].event.event_type == (
            "execution.authorization_granted"
        )
        assert entries[-1].event.execution_id == consumption.execution_id
        assert entries[-1].event.event_id == consumption.audit_event_id
        assert journal.verify() is True
        assert provider.calls == 1

        with pytest.raises(
            PermissionError,
            match="already been consumed",
        ):
            journal.consume_approval(
                approval_record_id=record.record_id,
                manifest_fingerprint="c" * 64,
                repository_fingerprint="b" * 64,
                repository_revision="a" * 40,
                policy=policy,
            )

        # A rejected replay must not append another audit event.
        assert journal.event_count == 2
        assert journal.verify() is True


def test_sqlite_rejects_mutated_approval_policy_before_consumption(
    tmp_path,
):
    approval_engine, _ = make_engine()
    database_path = tmp_path / "mutated-approval-policy.db"

    policy = ApprovalPolicy(
        version="1.0",
        max_request_lifetime_seconds=900,
        allowed_identity_providers=("test-provider",),
        require_rejection_reason=True,
    )

    with SQLiteAuditJournal(
        database_path,
        clock=lambda: NOW,
    ) as journal:
        audited_engine = AuditedApprovalEngine(
            approval_engine,
            journal,
        )

        record = audited_engine.submit_decision(
            make_request(),
            "approved",
        )

        object.__setattr__(
            policy,
            "max_request_lifetime_seconds",
            0,
        )

        with pytest.raises(ValueError):
            journal.consume_approval(
                approval_record_id=record.record_id,
                manifest_fingerprint="c" * 64,
                repository_fingerprint="b" * 64,
                repository_revision="a" * 40,
                policy=policy,
            )

        # The invalid policy must not consume approval or append an event.
        assert journal.event_count == 1
        assert journal.verify() is True

        consumption_count = journal._connection.execute(
            "SELECT COUNT(*) FROM approval_consumptions"
        ).fetchone()[0]

        assert consumption_count == 0


@pytest.mark.parametrize(
    ("field_name", "invalid_value", "expected_message"),
    [
        (
            "manifest_fingerprint",
            "d" * 64,
            "Execution manifest does not match",
        ),
        (
            "repository_fingerprint",
            "e" * 64,
            "Repository fingerprint does not match",
        ),
        (
            "repository_revision",
            "f" * 40,
            "Repository revision does not match",
        ),
    ],
)
def test_sqlite_rejects_approval_scope_mismatch(
    tmp_path,
    field_name,
    invalid_value,
    expected_message,
):
    approval_engine, _ = make_engine()
    database_path = tmp_path / f"scope-mismatch-{field_name}.db"

    policy = ApprovalPolicy(
        version="1.0",
        max_request_lifetime_seconds=900,
        allowed_identity_providers=("test-provider",),
        require_rejection_reason=True,
    )

    approved_values = {
        "manifest_fingerprint": "c" * 64,
        "repository_fingerprint": "b" * 64,
        "repository_revision": "a" * 40,
    }

    approved_values[field_name] = invalid_value

    with SQLiteAuditJournal(
        database_path,
        clock=lambda: NOW,
    ) as journal:
        audited_engine = AuditedApprovalEngine(
            approval_engine,
            journal,
        )

        record = audited_engine.submit_decision(
            make_request(),
            "approved",
        )

        with pytest.raises(
            PermissionError,
            match=expected_message,
        ):
            journal.consume_approval(
                approval_record_id=record.record_id,
                manifest_fingerprint=approved_values[
                    "manifest_fingerprint"
                ],
                repository_fingerprint=approved_values[
                    "repository_fingerprint"
                ],
                repository_revision=approved_values[
                    "repository_revision"
                ],
                policy=policy,
            )

        # Scope mismatch must not consume approval or append authorization.
        assert journal.event_count == 1

        consumption_count = journal._connection.execute(
            "SELECT COUNT(*) FROM approval_consumptions"
        ).fetchone()[0]

        assert consumption_count == 0
        assert journal.verify() is True


def test_sqlite_rejects_expired_approval_for_execution(
    tmp_path,
):
    approval_engine, _ = make_engine()
    database_path = tmp_path / "expired-approval.db"

    policy = ApprovalPolicy(
        version="1.0",
        max_request_lifetime_seconds=900,
        allowed_identity_providers=("test-provider",),
        require_rejection_reason=True,
    )

    # The approval request expires 13 minutes after NOW.
    # Advance the journal clock beyond that expiry.
    expired_time = NOW + timedelta(minutes=14)

    with SQLiteAuditJournal(
        database_path,
        clock=lambda: expired_time,
    ) as journal:
        audited_engine = AuditedApprovalEngine(
            approval_engine,
            journal,
        )

        record = audited_engine.submit_decision(
            make_request(),
            "approved",
        )

        # Historical approval evidence must remain valid.
        assert journal.get_approval_record(record.record_id) == record
        assert journal.verify() is True

        with pytest.raises(
            PermissionError,
            match="Approval request has expired",
        ):
            journal.consume_approval(
                approval_record_id=record.record_id,
                manifest_fingerprint="c" * 64,
                repository_fingerprint="b" * 64,
                repository_revision="a" * 40,
                policy=policy,
            )

        # Expiry must not consume the approval or grant authorization.
        assert journal.event_count == 1

        consumption_count = journal._connection.execute(
            "SELECT COUNT(*) FROM approval_consumptions"
        ).fetchone()[0]

        assert consumption_count == 0
        assert journal.verify() is True


def test_sqlite_consumption_rolls_back_when_commit_is_blocked_by_reader(
    tmp_path,
):
    approval_engine, _ = make_engine()
    database_path = tmp_path / "consumption-commit-lock.db"

    policy = ApprovalPolicy(
        version="1.0",
        max_request_lifetime_seconds=900,
        allowed_identity_providers=("test-provider",),
        require_rejection_reason=True,
    )

    with SQLiteAuditJournal(
        database_path,
        clock=lambda: NOW,
        busy_timeout_ms=50,
    ) as journal:
        audited_engine = AuditedApprovalEngine(
            approval_engine,
            journal,
        )

        record = audited_engine.submit_decision(
            make_request(),
            "approved",
        )

        reader = sqlite3.connect(
            database_path,
            timeout=1,
        )

        try:
            # Hold a read transaction on an independent connection.
            # DELETE journal mode requires an exclusive lock to commit.
            reader.execute("BEGIN")
            reader.execute(
                "SELECT COUNT(*) FROM audit_events"
            ).fetchone()

            with pytest.raises(
                sqlite3.OperationalError,
                match="locked",
            ):
                journal.consume_approval(
                    approval_record_id=record.record_id,
                    manifest_fingerprint="c" * 64,
                    repository_fingerprint="b" * 64,
                    repository_revision="a" * 40,
                    policy=policy,
                )

            # The failed COMMIT must not leave an open transaction.
            assert journal._connection.in_transaction is False

            # Neither the authorization event nor consumption
            # record may survive the failed transaction.
            assert journal.event_count == 1

            consumption_count = journal._connection.execute(
                "SELECT COUNT(*) FROM approval_consumptions"
            ).fetchone()[0]

            assert consumption_count == 0
            assert journal.verify() is True

        finally:
            reader.rollback()
            reader.close()

        # Once the reader releases its lock, the same approval
        # must remain usable.
        consumption = journal.consume_approval(
            approval_record_id=record.record_id,
            manifest_fingerprint="c" * 64,
            repository_fingerprint="b" * 64,
            repository_revision="a" * 40,
            policy=policy,
        )

        assert consumption.approval_record_id == record.record_id
        assert journal.event_count == 2

        consumption_count = journal._connection.execute(
            "SELECT COUNT(*) FROM approval_consumptions"
        ).fetchone()[0]

        assert consumption_count == 1
        assert journal.verify() is True


def test_sqlite_consumption_rolls_back_authorization_event_on_failure(
    tmp_path,
):
    approval_engine, _ = make_engine()
    database_path = tmp_path / "consumption-rollback.db"

    policy = ApprovalPolicy(
        version="1.0",
        max_request_lifetime_seconds=900,
        allowed_identity_providers=("test-provider",),
        require_rejection_reason=True,
    )

    with SQLiteAuditJournal(
        database_path,
        clock=lambda: NOW,
    ) as journal:
        audited_engine = AuditedApprovalEngine(
            approval_engine,
            journal,
        )

        record = audited_engine.submit_decision(
            make_request(),
            "approved",
        )

        # Fail the consumption insert after the authorization
        # event has already been inserted in the transaction.
        journal._connection.execute(
            """
            CREATE TRIGGER reject_consumption_insert
            BEFORE INSERT ON approval_consumptions
            BEGIN
                SELECT RAISE(
                    ABORT,
                    'simulated consumption insert failure'
                );
            END
            """
        )

        with pytest.raises(
            sqlite3.IntegrityError,
            match="simulated consumption insert failure",
        ):
            journal.consume_approval(
                approval_record_id=record.record_id,
                manifest_fingerprint="c" * 64,
                repository_fingerprint="b" * 64,
                repository_revision="a" * 40,
                policy=policy,
            )

        # The authorization event must have rolled back too.
        assert journal.event_count == 1

        consumption_count = journal._connection.execute(
            "SELECT COUNT(*) FROM approval_consumptions"
        ).fetchone()[0]

        assert consumption_count == 0
        assert journal.verify() is True

        # The approval remains available for a legitimate retry.
        assert journal.get_approval_record(record.record_id) == record


def test_sqlite_consumption_rolls_back_on_keyboard_interrupt(
    tmp_path,
    monkeypatch,
):
    approval_engine, _ = make_engine()
    database_path = tmp_path / "consumption-interrupted.db"

    policy = ApprovalPolicy(
        version="1.0",
        max_request_lifetime_seconds=900,
        allowed_identity_providers=("test-provider",),
        require_rejection_reason=True,
    )

    with SQLiteAuditJournal(
        database_path,
        clock=lambda: NOW,
    ) as journal:
        audited_engine = AuditedApprovalEngine(
            approval_engine,
            journal,
        )

        record = audited_engine.submit_decision(
            make_request(),
            "approved",
        )

        original_verify_database = journal._verify_database
        verification_calls = 0

        def interrupt_before_commit():
            nonlocal verification_calls
            verification_calls += 1

            if verification_calls == 2:
                raise KeyboardInterrupt(
                    "simulated interruption before commit"
                )

            return original_verify_database()

        monkeypatch.setattr(
            journal,
            "_verify_database",
            interrupt_before_commit,
        )

        with pytest.raises(
            KeyboardInterrupt,
            match="simulated interruption before commit",
        ):
            journal.consume_approval(
                approval_record_id=record.record_id,
                manifest_fingerprint="c" * 64,
                repository_fingerprint="b" * 64,
                repository_revision="a" * 40,
                policy=policy,
            )

        # The interrupted transaction must be fully rolled back.
        assert journal._connection.in_transaction is False
        assert journal.event_count == 1

        consumption_count = journal._connection.execute(
            "SELECT COUNT(*) FROM approval_consumptions"
        ).fetchone()[0]

        assert consumption_count == 0
        assert journal.get_approval_record(record.record_id) == record
        assert journal.verify() is True


def test_sqlite_allows_only_one_concurrent_approval_consumption(
    tmp_path,
):
    approval_engine, _ = make_engine()
    database_path = tmp_path / "concurrent-consumption.db"

    policy = ApprovalPolicy(
        version="1.0",
        max_request_lifetime_seconds=900,
        allowed_identity_providers=("test-provider",),
        require_rejection_reason=True,
    )

    with SQLiteAuditJournal(
        database_path,
        clock=lambda: NOW,
    ) as journal_one:
        audited_engine = AuditedApprovalEngine(
            approval_engine,
            journal_one,
        )

        record = audited_engine.submit_decision(
            make_request(),
            "approved",
        )

        # Open a genuinely independent SQLite connection.
        with SQLiteAuditJournal(
            database_path,
            clock=lambda: NOW,
        ) as journal_two:
            barrier = Barrier(2)

            def attempt_consumption(journal):
                barrier.wait(timeout=10)

                try:
                    consumption = journal.consume_approval(
                        approval_record_id=record.record_id,
                        manifest_fingerprint="c" * 64,
                        repository_fingerprint="b" * 64,
                        repository_revision="a" * 40,
                        policy=policy,
                    )
                    return ("consumed", consumption)

                except PermissionError as exc:
                    return ("rejected", str(exc))

            with ThreadPoolExecutor(max_workers=2) as executor:
                future_one = executor.submit(
                    attempt_consumption,
                    journal_one,
                )
                future_two = executor.submit(
                    attempt_consumption,
                    journal_two,
                )

                results = [
                    future_one.result(timeout=15),
                    future_two.result(timeout=15),
                ]

            statuses = sorted(result[0] for result in results)

            assert statuses == ["consumed", "rejected"]

            rejected_results = [
                result
                for result in results
                if result[0] == "rejected"
            ]

            assert "already been consumed" in rejected_results[0][1]

            # Exactly one execution authorization must exist.
            entries = journal_one.snapshot()

            authorization_events = [
                entry.event
                for entry in entries
                if entry.event.event_type
                == "execution.authorization_granted"
            ]

            assert len(authorization_events) == 1
            assert journal_one.event_count == 2

            consumption_count = journal_one._connection.execute(
                "SELECT COUNT(*) FROM approval_consumptions"
            ).fetchone()[0]

            assert consumption_count == 1
            assert journal_one.verify() is True
            assert journal_two.verify() is True


def test_sqlite_consumption_persists_after_reopening(tmp_path):
    approval_engine, _ = make_engine()
    database_path = tmp_path / "consumption-persistence.db"

    policy = ApprovalPolicy(
        version="1.0",
        max_request_lifetime_seconds=900,
        allowed_identity_providers=("test-provider",),
        require_rejection_reason=True,
    )

    with SQLiteAuditJournal(
        database_path,
        clock=lambda: NOW,
    ) as journal:
        audited_engine = AuditedApprovalEngine(
            approval_engine,
            journal,
        )

        record = audited_engine.submit_decision(
            make_request(),
            "approved",
        )

        original_consumption = journal.consume_approval(
            approval_record_id=record.record_id,
            manifest_fingerprint="c" * 64,
            repository_fingerprint="b" * 64,
            repository_revision="a" * 40,
            policy=policy,
        )

        assert journal.event_count == 2
        assert journal.verify() is True

    # The original connection is now closed.
    # Reopening must restore the consumed state.
    with SQLiteAuditJournal(
        database_path,
        clock=lambda: NOW,
    ) as reopened:
        restored_record = reopened.get_approval_record(
            record.record_id
        )

        assert restored_record == record
        assert reopened.event_count == 2
        assert reopened.verify() is True

        with pytest.raises(
            PermissionError,
            match="already been consumed",
        ):
            reopened.consume_approval(
                approval_record_id=record.record_id,
                manifest_fingerprint="c" * 64,
                repository_fingerprint="b" * 64,
                repository_revision="a" * 40,
                policy=policy,
            )

        assert reopened.event_count == 2
        assert reopened.verify() is True

        consumption_count = reopened._connection.execute(
            "SELECT COUNT(*) FROM approval_consumptions"
        ).fetchone()[0]

        assert consumption_count == 1

def test_sqlite_consumption_fingerprint_corruption_fails_verification(
    tmp_path,
):
    approval_engine, _ = make_engine()
    database_path = tmp_path / "consumption-corruption.db"

    policy = ApprovalPolicy(
        version="1.0",
        max_request_lifetime_seconds=900,
        allowed_identity_providers=("test-provider",),
        require_rejection_reason=True,
    )

    with SQLiteAuditJournal(
        database_path,
        clock=lambda: NOW,
    ) as journal:
        audited_engine = AuditedApprovalEngine(
            approval_engine,
            journal,
        )

        record = audited_engine.submit_decision(
            make_request(),
            "approved",
        )

        journal.consume_approval(
            approval_record_id=record.record_id,
            manifest_fingerprint="c" * 64,
            repository_fingerprint="b" * 64,
            repository_revision="a" * 40,
            policy=policy,
        )

        assert journal.verify() is True

    # Corrupt the persisted fingerprint using a separate connection.
    connection = sqlite3.connect(database_path)

    try:
        connection.execute(
            """
            UPDATE approval_consumptions
            SET consumption_fingerprint = ?
            WHERE approval_record_id = ?
            """,
            ("0" * 64, record.record_id),
        )
        connection.commit()
    finally:
        connection.close()

    # Reopening must reject the corrupted consumption record.
    with pytest.raises(
        RuntimeError,
        match="Persistent approval consumption integrity verification failed.",
    ):
        SQLiteAuditJournal(
            database_path,
            clock=lambda: NOW,
        )

def make_approval_record_and_event():
    approval_engine, _ = make_engine()
    journal = AuditJournal()

    audited_engine = AuditedApprovalEngine(
        approval_engine,
        journal,
    )

    record = audited_engine.submit_decision(
        make_request(),
        "approved",
    )

    event = journal.snapshot()[0].event

    return record, event

def test_v2_database_migration_preserves_approval_history(
    tmp_path,
):
    path = tmp_path / "legacy-v2.db"

    record, event = make_approval_record_and_event()

    with SQLiteAuditJournal(path) as journal:
        journal.store_approval(record, event)
        original_snapshot = journal.snapshot()

    connection = sqlite3.connect(path)

    try:
        connection.execute(
            "DROP TABLE approval_consumptions"
        )
        connection.execute(
            _V2_CREATE_APPROVAL_CONSUMPTIONS_TABLE
        )
        connection.execute("PRAGMA user_version = 2")
        connection.commit()
    finally:
        connection.close()

    with SQLiteAuditJournal(path) as migrated:
        assert migrated.snapshot() == original_snapshot

        stored_record = migrated.get_approval_record(
            record.record_id
        )

        assert stored_record is not None
        assert stored_record.record_id == record.record_id
        assert migrated.verify() is True

        user_version = migrated._connection.execute(
            "PRAGMA user_version"
        ).fetchone()[0]

        assert user_version == SCHEMA_VERSION


def test_v2_migration_rejects_existing_consumption_records(
    tmp_path,
):
    path = tmp_path / "legacy-v2-with-consumption.db"

    approval_engine, _ = make_engine()

    policy = ApprovalPolicy(
        version="1.0",
        max_request_lifetime_seconds=900,
        allowed_identity_providers=("test-provider",),
        require_rejection_reason=True,
    )

    # First create a genuine v3 database with an approval
    # record and a completed approval consumption.
    with SQLiteAuditJournal(
        path,
        clock=lambda: NOW,
    ) as journal:
        audited_engine = AuditedApprovalEngine(
            approval_engine,
            journal,
        )

        record = audited_engine.submit_decision(
            make_request(),
            "approved",
        )

        journal.consume_approval(
            approval_record_id=record.record_id,
            manifest_fingerprint="c" * 64,
            repository_fingerprint="b" * 64,
            repository_revision="a" * 40,
            policy=policy,
        )

        assert journal.verify() is True

    # Convert the v3 consumption table into its genuine
    # historical v2 shape, preserving its existing row.
    connection = sqlite3.connect(path)

    try:
        consumption_row = connection.execute(
            """
            SELECT
                approval_record_id,
                consumption_id,
                execution_id,
                consumed_at,
                manifest_fingerprint,
                repository_fingerprint,
                repository_revision,
                audit_event_id
            FROM approval_consumptions
            """
        ).fetchone()

        assert consumption_row is not None

        connection.execute(
            "DROP TABLE approval_consumptions"
        )
        connection.execute(
            _V2_CREATE_APPROVAL_CONSUMPTIONS_TABLE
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
            consumption_row,
        )
        connection.execute("PRAGMA user_version = 2")
        connection.commit()
    finally:
        connection.close()

    # Migration must reject the unverifiable v2 consumption.
    with pytest.raises(
        RuntimeError,
        match="Version 2 database contains consumption records",
    ):
        SQLiteAuditJournal(
            path,
            clock=lambda: NOW,
        )

    # Verify that the failed migration did not modify the
    # original v2 database.
    connection = sqlite3.connect(path)

    try:
        user_version = connection.execute(
            "PRAGMA user_version"
        ).fetchone()[0]

        consumption_count = connection.execute(
            "SELECT COUNT(*) FROM approval_consumptions"
        ).fetchone()[0]

        approval_count = connection.execute(
            "SELECT COUNT(*) FROM approval_records"
        ).fetchone()[0]

        event_count = connection.execute(
            "SELECT COUNT(*) FROM audit_events"
        ).fetchone()[0]

        consumption_columns = {
            row[1]
            for row in connection.execute(
                "PRAGMA table_info(approval_consumptions)"
            ).fetchall()
        }

        assert user_version == 2
        assert consumption_count == 1
        assert approval_count == 1
        assert event_count == 2
        assert "consumption_fingerprint" not in consumption_columns
    finally:
        connection.close()

def test_sqlite_store_approval_retains_independent_snapshots(tmp_path):
    record, event = make_approval_record_and_event()
    database_path = tmp_path / "approval-audit.db"

    original_record_id = record.record_id
    original_approver = record.approver_subject
    original_event_id = event.event_id
    original_outcome = event.outcome

    with SQLiteAuditJournal(database_path) as journal:
        entry = journal.store_approval(record, event)

        # Mutate the original caller-owned objects after persistence.
        object.__setattr__(
            record,
            "approver_subject",
            "tampered-approver",
        )
        object.__setattr__(
            event,
            "event_id",
            str(uuid4()),
        )
        object.__setattr__(event, "outcome", "tampered")

        # The returned entry must retain its independent event.
        assert entry.event.event_id == original_event_id
        assert entry.event.outcome == original_outcome

        # The persisted approval record must remain unchanged.
        stored_record = journal.get_approval_record(original_record_id)
        assert stored_record is not None
        assert stored_record.approver_subject == original_approver

        # The persisted audit chain must still be valid.
        assert journal.verify() is True


def test_audit_validation_rejects_mutated_approval_request():
    record, event = make_approval_record_and_event()

    object.__setattr__(
        record.approval_request,
        "request_fingerprint",
        "invalid",
    )

    with pytest.raises(ValueError):
        validate_approval_event(record, event)


def test_audit_validation_rejects_mutated_approval_decision():
    record, event = make_approval_record_and_event()

    object.__setattr__(record.decision, "decision", "pending")

    with pytest.raises(ValueError):
        validate_approval_event(record, event)


def test_audit_validation_rejects_mutated_approver_identity():
    record, event = make_approval_record_and_event()

    object.__setattr__(record, "approver_subject", "")

    with pytest.raises(ValueError):
        validate_approval_event(record, event)


def test_audit_validation_rejects_mutated_nested_model_type():
    record, event = make_approval_record_and_event()

    object.__setattr__(record, "approval_request", object())

    with pytest.raises(TypeError):
        validate_approval_event(record, event)


def test_audited_engine_rejects_mutated_record_before_persistence():
    approval_engine, provider = make_engine()
    journal = AuditJournal()

    original_submit_decision = approval_engine.submit_decision

    def return_mutated_record(*args, **kwargs):
        record = original_submit_decision(*args, **kwargs)

        object.__setattr__(
            record,
            "approver_subject",
            "",
        )

        return record

    approval_engine.submit_decision = return_mutated_record

    audited_engine = AuditedApprovalEngine(
        approval_engine,
        journal,
    )

    with pytest.raises(ValueError):
        audited_engine.submit_decision(
            make_request(),
            "approved",
        )

    assert provider.calls == 1
    assert journal.snapshot() == ()
    assert journal.verify() is True


def test_sqlite_consumption_scope_tampering_fails_even_with_recomputed_fingerprint(
    tmp_path,
):
    approval_engine, _ = make_engine()
    database_path = tmp_path / "consumption-scope-tampering.db"

    policy = ApprovalPolicy(
        version="1.0",
        max_request_lifetime_seconds=900,
        allowed_identity_providers=("test-provider",),
        require_rejection_reason=True,
    )

    with SQLiteAuditJournal(
        database_path,
        clock=lambda: NOW,
    ) as journal:
        audited_engine = AuditedApprovalEngine(
            approval_engine,
            journal,
        )

        record = audited_engine.submit_decision(
            make_request(),
            "approved",
        )

        journal.consume_approval(
            approval_record_id=record.record_id,
            manifest_fingerprint="c" * 64,
            repository_fingerprint="b" * 64,
            repository_revision="a" * 40,
            policy=policy,
        )

        assert journal.verify() is True

    # Change the repository revision while preserving a valid
    # consumption fingerprint. This isolates the approved-scope check.
    connection = sqlite3.connect(database_path)

    try:
        row = connection.execute(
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
            (record.record_id,),
        ).fetchone()

        assert row is not None

        (
            consumption_id,
            execution_id,
            consumed_at,
            manifest_fingerprint,
            repository_fingerprint,
            _,
            audit_event_id,
        ) = row

        tampered_consumption = ApprovalConsumption(
            approval_record_id=record.record_id,
            consumption_id=consumption_id,
            execution_id=execution_id,
            consumed_at=datetime.fromisoformat(consumed_at),
            manifest_fingerprint=manifest_fingerprint,
            repository_fingerprint=repository_fingerprint,
            repository_revision="d" * 40,
            audit_event_id=audit_event_id,
        )

        tampered_fingerprint = fingerprint_approval_consumption(
            tampered_consumption
        )

        connection.execute(
            """
            UPDATE approval_consumptions
            SET repository_revision = ?,
                consumption_fingerprint = ?
            WHERE approval_record_id = ?
            """,
            (
                tampered_consumption.repository_revision,
                tampered_fingerprint,
                record.record_id,
            ),
        )
        connection.commit()
    finally:
        connection.close()

    # The fingerprint is valid for the altered consumption,
    # but the altered revision no longer matches the approval.
    with pytest.raises(
        RuntimeError,
        match="Persistent approval consumption integrity verification failed.",
    ):
        SQLiteAuditJournal(
            database_path,
            clock=lambda: NOW,
        )


def test_sqlite_consumption_rejects_substituted_audit_event(
    tmp_path,
):
    approval_engine, _ = make_engine()
    database_path = tmp_path / "consumption-event-substitution.db"

    policy = ApprovalPolicy(
        version="1.0",
        max_request_lifetime_seconds=900,
        allowed_identity_providers=("test-provider",),
        require_rejection_reason=True,
    )

    with SQLiteAuditJournal(
        database_path,
        clock=lambda: NOW,
    ) as journal:
        audited_engine = AuditedApprovalEngine(
            approval_engine,
            journal,
        )

        record = audited_engine.submit_decision(
            make_request(),
            "approved",
        )

        journal.consume_approval(
            approval_record_id=record.record_id,
            manifest_fingerprint="c" * 64,
            repository_fingerprint="b" * 64,
            repository_revision="a" * 40,
            policy=policy,
        )

        assert journal.verify() is True

    connection = sqlite3.connect(database_path)

    try:
        approval_event_id = connection.execute(
            """
            SELECT event_id
            FROM audit_events
            ORDER BY sequence ASC
            LIMIT 1
            """
        ).fetchone()[0]

        row = connection.execute(
            """
            SELECT
                consumption_id,
                execution_id,
                consumed_at,
                manifest_fingerprint,
                repository_fingerprint,
                repository_revision
            FROM approval_consumptions
            WHERE approval_record_id = ?
            """,
            (record.record_id,),
        ).fetchone()

        assert row is not None

        (
            consumption_id,
            execution_id,
            consumed_at,
            manifest_fingerprint,
            repository_fingerprint,
            repository_revision,
        ) = row

        substituted_consumption = ApprovalConsumption(
            approval_record_id=record.record_id,
            consumption_id=consumption_id,
            execution_id=execution_id,
            consumed_at=datetime.fromisoformat(consumed_at),
            manifest_fingerprint=manifest_fingerprint,
            repository_fingerprint=repository_fingerprint,
            repository_revision=repository_revision,
            audit_event_id=approval_event_id,
        )

        substituted_fingerprint = fingerprint_approval_consumption(
            substituted_consumption
        )

        connection.execute(
            """
            UPDATE approval_consumptions
            SET audit_event_id = ?,
                consumption_fingerprint = ?
            WHERE approval_record_id = ?
            """,
            (
                approval_event_id,
                substituted_fingerprint,
                record.record_id,
            ),
        )
        connection.commit()
    finally:
        connection.close()

    with pytest.raises(
        RuntimeError,
        match="Persistent approval consumption integrity verification failed.",
    ):
        SQLiteAuditJournal(
            database_path,
            clock=lambda: NOW,
        )