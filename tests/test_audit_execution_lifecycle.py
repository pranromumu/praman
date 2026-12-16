
"""Integration tests for PRAMAN execution lifecycle auditing."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
import subprocess
from threading import Barrier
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
from framework.audit.models import AuditEvent
from framework.audit.serialization import (
    calculate_event_hash,
    serialize_audit_event,
)
from framework.audit.sqlite_journal import SQLiteAuditJournal
from framework.execution.authorization import ExecutionAuthorizationService
from framework.execution.environment import (
    ExecutionEnvironmentProfile,
    NetworkPolicy,
    fingerprint_execution_environment,
)
from framework.execution.models import ExecutionManifest
from framework.execution.policies import ExecutionPolicy
from framework.execution.repository import RepositoryVerifier
from framework.execution.serialization import fingerprint_execution_manifest

NOW = datetime(2026, 12, 13, 9, 0, tzinfo=timezone.utc)

ENVIRONMENT_PROFILE = ExecutionEnvironmentProfile(
    profile_id="praman-pytest-linux",
    worker_image_digest="sha256:" + "a" * 64,
    python_version="3.12.10",
    dependency_fingerprint="b" * 64,
    isolation_backend="gvisor",
    isolation_backend_version="1.0.0",
    network_policy=NetworkPolicy.DENY_ALL,
    cpu_limit_millis=2000,
    memory_limit_bytes=1024 * 1024 * 1024,
    process_limit=64,
    scratch_limit_bytes=512 * 1024 * 1024,
    output_limit_bytes=4 * 1024 * 1024,
    read_only_root=True,
)

ENVIRONMENT_FINGERPRINT = fingerprint_execution_environment(
    ENVIRONMENT_PROFILE
)


def run_git(directory: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(directory), *arguments],
        capture_output=True,
        check=True,
        text=True,
        timeout=10,
        shell=False,
    )
    return result.stdout.strip()


def create_repository(tmp_path: Path) -> Path:
    root = tmp_path / "repository"
    root.mkdir()

    run_git(root, "init")
    run_git(root, "config", "user.name", "PRAMAN Tests")
    run_git(root, "config", "user.email", "tests@example.invalid")

    tests_directory = root / "tests"
    tests_directory.mkdir()

    (tests_directory / "test_example.py").write_text(
        "def test_example():\n    assert True\n",
        encoding="utf-8",
    )

    run_git(root, "add", ".")
    run_git(root, "commit", "-m", "Initial test commit")

    return root


class FakeIdentityProvider:
    provider_name = "test-provider"

    def __init__(self, now: datetime):
        self.now = now

    def authenticate(self):
        return AuthenticatedPrincipal(
            subject="test-approver",
            provider=self.provider_name,
            assertion_id=str(uuid4()),
            authenticated_at=self.now - timedelta(minutes=1),
            expires_at=self.now + timedelta(minutes=10),
        )


def make_approval_policy():
    return ApprovalPolicy(
        version="1.0",
        max_request_lifetime_seconds=900,
        allowed_identity_providers=("test-provider",),
        require_rejection_reason=True,
    )


def make_manifest(snapshot):
    return ExecutionManifest(
        profile="pytest",
        test_paths=("tests/test_example.py",),
        timeout_seconds=300,
        repository_fingerprint=snapshot.fingerprint,
        repository_revision=snapshot.revision,
        environment_fingerprint=ENVIRONMENT_FINGERPRINT,
        policy_version="1.0",
    )


def make_approved_record(journal, manifest, snapshot):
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
        repository_revision=snapshot.revision,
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

    request = ApprovalRequest(
        request_id=str(uuid4()),
        request_fingerprint=fingerprint_agent_request(agent_request),
        plan_fingerprint=fingerprint_qa_plan(plan),
        repository_fingerprint=snapshot.fingerprint,
        repository_revision=snapshot.revision,
        execution_manifest_fingerprint=(
            fingerprint_execution_manifest(manifest)
        ),
        policy_version="1.0",
        created_at=NOW - timedelta(minutes=2),
        expires_at=NOW + timedelta(minutes=13),
    )

    approval_engine = ApprovalEngine(
        policy=make_approval_policy(),
        identity_provider=FakeIdentityProvider(NOW),
        clock=lambda: NOW,
    )

    audited_engine = AuditedApprovalEngine(
        approval_engine,
        journal,
    )

    return audited_engine.submit_decision(request, "approved", "")


@pytest.fixture
def authorized_execution(tmp_path):
    """Create a real approved and consumed execution authorization."""
    journal = SQLiteAuditJournal(
        tmp_path / "audit.db",
        clock=lambda: NOW,
    )

    with journal:
        repository_directory = create_repository(tmp_path)
        verifier = RepositoryVerifier()

        snapshot = verifier.verify(
            repository_directory,
            test_paths=("tests/test_example.py",),
        )

        manifest = make_manifest(snapshot)
        record = make_approved_record(
            journal,
            manifest,
            snapshot,
        )

        service = ExecutionAuthorizationService(
            repository_verifier=verifier,
            execution_policy=ExecutionPolicy(
                environment_profile=ENVIRONMENT_PROFILE,
            ),
            approval_policy=make_approval_policy(),
            audit_journal=journal,
            clock=lambda: NOW,
        )

        authorization = service.authorize(
            approval_record_id=record.record_id,
            manifest=manifest,
            repository_directory=repository_directory,
        )

        yield journal, authorization


def test_authorized_execution_fixture_creates_persisted_authorization(
    authorized_execution,
):
    journal, authorization = authorized_execution

    consumption = authorization.consumption

    assert consumption.execution_id
    assert consumption.approval_record_id
    assert consumption.audit_event_id
    assert consumption.manifest_fingerprint
    assert consumption.repository_fingerprint

    entries = journal.snapshot()

    authorization_events = [
        entry.event
        for entry in entries
        if entry.event.event_type == "execution.authorization_granted"
    ]

    assert len(authorization_events) == 1
    assert authorization_events[0].execution_id == consumption.execution_id
    assert journal.verify() is True


def make_lifecycle_event(
    journal,
    authorization,
    event_type,
    occurred_at,
    *,
    outcome=None,
    reason=None,
):
    consumption = authorization.consumption

    approval_record = journal.get_approval_record(
        consumption.approval_record_id
    )
    assert approval_record is not None

    outcomes = {
        "execution.started": "started",
        "execution.completed": "succeeded",
        "execution.failed": "failed",
        "policy.violation": "denied",
    }

    return AuditEvent(
        event_id=str(uuid4()),
        event_type=event_type,
        occurred_at=occurred_at,
        actor_subject=approval_record.approver_subject,
        identity_provider=approval_record.identity_provider,
        approval_request_id=(
            approval_record.approval_request.request_id
        ),
        approval_record_id=consumption.approval_record_id,
        execution_id=consumption.execution_id,
        outcome=outcome or outcomes[event_type],
        reason=reason,
        policy_version=authorization.manifest.policy_version,
        repository_revision=consumption.repository_revision,
        manifest_fingerprint=consumption.manifest_fingerprint,
    )

def test_execution_lifecycle_records_started_and_completed(
    authorized_execution,
):
    journal, authorization = authorized_execution

    started_event = make_lifecycle_event(
        journal,
        authorization,
        "execution.started",
        NOW + timedelta(seconds=1),
    )

    completed_event = make_lifecycle_event(
        journal,
        authorization,
        "execution.completed",
        NOW + timedelta(seconds=2),
    )

    journal.record_execution_event(started_event)
    journal.record_execution_event(completed_event)

    entries = journal.snapshot()

    lifecycle_events = [
        entry.event
        for entry in entries
        if entry.event.execution_id
        == authorization.consumption.execution_id
        and entry.event.event_type
        in {
            "execution.started",
            "execution.completed",
        }
    ]

    assert [event.event_type for event in lifecycle_events] == [
        "execution.started",
        "execution.completed",
    ]

    assert journal.verify() is True

def test_execution_cannot_complete_before_start(
    authorized_execution,
):
    journal, authorization = authorized_execution

    completed_event = make_lifecycle_event(
        journal,
        authorization,
        "execution.completed",
        NOW + timedelta(seconds=1),
    )

    entries_before = journal.snapshot()

    with pytest.raises(
        ValueError,
        match="Execution termination requires a started execution.",
    ):
        journal.record_execution_event(completed_event)

    assert journal.snapshot() == entries_before
    assert journal.verify() is True

def test_execution_cannot_be_started_twice(
    authorized_execution,
):
    journal, authorization = authorized_execution

    first_started_event = make_lifecycle_event(
        journal,
        authorization,
        "execution.started",
        NOW + timedelta(seconds=1),
    )

    duplicate_started_event = make_lifecycle_event(
        journal,
        authorization,
        "execution.started",
        NOW + timedelta(seconds=2),
    )

    journal.record_execution_event(first_started_event)

    entries_before = journal.snapshot()

    with pytest.raises(
        ValueError,
        match="Execution can only be started once after authorization.",
    ):
        journal.record_execution_event(duplicate_started_event)

    assert journal.snapshot() == entries_before
    assert journal.verify() is True

def test_execution_cannot_be_terminated_twice(
    authorized_execution,
):
    journal, authorization = authorized_execution

    started_event = make_lifecycle_event(
        journal,
        authorization,
        "execution.started",
        NOW + timedelta(seconds=1),
    )

    completed_event = make_lifecycle_event(
        journal,
        authorization,
        "execution.completed",
        NOW + timedelta(seconds=2),
    )

    duplicate_terminal_event = make_lifecycle_event(
        journal,
        authorization,
        "execution.failed",
        NOW + timedelta(seconds=3),
    )

    journal.record_execution_event(started_event)
    journal.record_execution_event(completed_event)

    entries_before = journal.snapshot()

    with pytest.raises(
        ValueError,
        match="Execution termination requires a started execution.",
    ):
        journal.record_execution_event(duplicate_terminal_event)

    assert journal.snapshot() == entries_before
    assert journal.verify() is True

def test_execution_lifecycle_rejects_different_actor(
    authorized_execution,
):
    journal, authorization = authorized_execution

    started_event = make_lifecycle_event(
        journal,
        authorization,
        "execution.started",
        NOW + timedelta(seconds=1),
    )

    completed_event = make_lifecycle_event(
        journal,
        authorization,
        "execution.completed",
        NOW + timedelta(seconds=2),
    )

    mismatched_event = replace(
        completed_event,
        actor_subject="different-actor",
    )

    journal.record_execution_event(started_event)

    entries_before = journal.snapshot()

    with pytest.raises(
        ValueError,
        match="Execution lifecycle event does not match authorization: actor_subject.",
    ):
        journal.record_execution_event(mismatched_event)

    assert journal.snapshot() == entries_before
    assert journal.verify() is True

@pytest.mark.parametrize(
    ("field_name", "replacement"),
    [
        ("identity_provider", "different-provider"),
        ("approval_request_id", str(uuid4())),
        ("approval_record_id", str(uuid4())),
        ("policy_version", "2.0"),
        ("repository_revision", "a" * 40),
        ("manifest_fingerprint", "c" * 64),
    ],
)
def test_execution_lifecycle_rejects_mismatched_authorization_metadata(
    authorized_execution,
    field_name,
    replacement,
):
    journal, authorization = authorized_execution

    started_event = make_lifecycle_event(
        journal,
        authorization,
        "execution.started",
        NOW + timedelta(seconds=1),
    )

    completed_event = make_lifecycle_event(
        journal,
        authorization,
        "execution.completed",
        NOW + timedelta(seconds=2),
    )

    mismatched_event = replace(
        completed_event,
        **{field_name: replacement},
    )

    journal.record_execution_event(started_event)

    entries_before = journal.snapshot()

    with pytest.raises(
        ValueError,
        match=(
            "Execution lifecycle event does not match authorization: "
            f"{field_name}."
        ),
    ):
        journal.record_execution_event(mismatched_event)

    assert journal.snapshot() == entries_before
    assert journal.verify() is True

def test_execution_lifecycle_rejects_non_chronological_timestamp(
    authorized_execution,
):
    journal, authorization = authorized_execution

    started_event = make_lifecycle_event(
        journal,
        authorization,
        "execution.started",
        NOW + timedelta(seconds=2),
    )

    completed_event = make_lifecycle_event(
        journal,
        authorization,
        "execution.completed",
        NOW + timedelta(seconds=1),
    )

    journal.record_execution_event(started_event)

    entries_before = journal.snapshot()

    with pytest.raises(
        ValueError,
        match="Execution lifecycle timestamps are not chronological.",
    ):
        journal.record_execution_event(completed_event)

    assert journal.snapshot() == entries_before
    assert journal.verify() is True

def test_execution_policy_violation_does_not_terminate_execution(
    authorized_execution,
):
    journal, authorization = authorized_execution

    started_event = make_lifecycle_event(
        journal,
        authorization,
        "execution.started",
        NOW + timedelta(seconds=1),
    )

    violation_event = make_lifecycle_event(
        journal,
        authorization,
        "policy.violation",
        NOW + timedelta(seconds=2),
        reason="Execution attempted a prohibited operation.",
    )

    completed_event = make_lifecycle_event(
        journal,
        authorization,
        "execution.completed",
        NOW + timedelta(seconds=3),
    )

    journal.record_execution_event(started_event)
    journal.record_execution_event(violation_event)
    journal.record_execution_event(completed_event)

    entries = journal.snapshot()

    lifecycle_events = [
        entry.event
        for entry in entries
        if entry.event.execution_id
        == authorization.consumption.execution_id
        and entry.event.event_type
        in {
            "execution.started",
            "policy.violation",
            "execution.completed",
        }
    ]

    assert [event.event_type for event in lifecycle_events] == [
        "execution.started",
        "policy.violation",
        "execution.completed",
    ]

    assert lifecycle_events[1].outcome == "denied"
    assert lifecycle_events[1].reason == (
        "Execution attempted a prohibited operation."
    )
    assert journal.verify() is True

def test_execution_lifecycle_survives_close_and_reopen(
    tmp_path,
    authorized_execution,
):
    journal, authorization = authorized_execution

    started_event = make_lifecycle_event(
        journal,
        authorization,
        "execution.started",
        NOW + timedelta(seconds=1),
    )

    completed_event = make_lifecycle_event(
        journal,
        authorization,
        "execution.completed",
        NOW + timedelta(seconds=2),
    )

    journal.record_execution_event(started_event)
    journal.record_execution_event(completed_event)

    original_entries = journal.snapshot()
    database_path = tmp_path / "audit.db"

    journal.close()

    with SQLiteAuditJournal(database_path) as reopened:
        reopened_entries = reopened.snapshot()

        assert reopened_entries == original_entries
        assert reopened.verify() is True

def test_reopened_journal_rejects_rehashed_lifecycle_tampering(
    tmp_path,
    authorized_execution,
):
    import sqlite3

    journal, authorization = authorized_execution

    started_event = make_lifecycle_event(
        journal,
        authorization,
        "execution.started",
        NOW + timedelta(seconds=1),
    )

    journal.record_execution_event(started_event)

    database_path = tmp_path / "audit.db"
    entries = journal.snapshot()

    started_entry = next(
        entry
        for entry in entries
        if entry.event.event_type == "execution.started"
    )

    tampered_event = replace(
        started_entry.event,
        actor_subject="tampered-actor",
    )

    tampered_json = serialize_audit_event(tampered_event)

    tampered_hash = calculate_event_hash(
        started_entry.sequence,
        started_entry.previous_hash,
        tampered_event,
    )

    journal.close()

    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            UPDATE audit_events
            SET event_json = ?, event_hash = ?
            WHERE sequence = ?
            """,
            (
                tampered_json,
                tampered_hash,
                started_entry.sequence,
            ),
        )
        connection.commit()

    with pytest.raises(
        RuntimeError,
        match="Persistent execution lifecycle integrity verification failed",
    ):
        SQLiteAuditJournal(database_path)

def test_execution_policy_violation_before_start_is_rejected(
    authorized_execution,
):
    journal, authorization = authorized_execution

    violation_event = make_lifecycle_event(
        journal,
        authorization,
        "policy.violation",
        NOW + timedelta(seconds=1),
        reason="Execution attempted a prohibited operation.",
    )

    entries_before = journal.snapshot()

    with pytest.raises(
        ValueError,
        match="Execution policy violations require a started execution.",
    ):
        journal.record_execution_event(violation_event)

    assert journal.snapshot() == entries_before
    assert journal.verify() is True

def test_execution_rejects_policy_violation_after_completion(
    authorized_execution,
):
    journal, authorization = authorized_execution

    started_event = make_lifecycle_event(
        journal,
        authorization,
        "execution.started",
        NOW + timedelta(seconds=1),
    )

    completed_event = make_lifecycle_event(
        journal,
        authorization,
        "execution.completed",
        NOW + timedelta(seconds=2),
    )

    violation_event = make_lifecycle_event(
        journal,
        authorization,
        "policy.violation",
        NOW + timedelta(seconds=3),
        reason="Late policy violation.",
    )

    journal.record_execution_event(started_event)
    journal.record_execution_event(completed_event)

    entries_before = journal.snapshot()

    with pytest.raises(
        ValueError,
        match="Execution policy violations require a started execution.",
    ):
        journal.record_execution_event(violation_event)

    assert journal.snapshot() == entries_before
    assert journal.verify() is True

def test_execution_failed_is_a_terminal_lifecycle_event(
    authorized_execution,
):
    journal, authorization = authorized_execution

    started_event = make_lifecycle_event(
        journal,
        authorization,
        "execution.started",
        NOW + timedelta(seconds=1),
    )

    failed_event = make_lifecycle_event(
        journal,
        authorization,
        "execution.failed",
        NOW + timedelta(seconds=2),
        reason="Worker execution failed.",
    )

    completed_event = make_lifecycle_event(
        journal,
        authorization,
        "execution.completed",
        NOW + timedelta(seconds=3),
    )

    journal.record_execution_event(started_event)
    journal.record_execution_event(failed_event)

    entries_before = journal.snapshot()

    with pytest.raises(
        ValueError,
        match="Execution termination requires a started execution.",
    ):
        journal.record_execution_event(completed_event)

    assert journal.snapshot() == entries_before
    assert journal.verify() is True


def test_concurrent_execution_start_allows_only_one_winner(
    tmp_path,
    authorized_execution,
):
    journal, authorization = authorized_execution
    database_path = tmp_path / "audit.db"

    started_events = [
        make_lifecycle_event(
            journal,
            authorization,
            "execution.started",
            NOW + timedelta(seconds=1),
        )
        for _ in range(2)
    ]

    barrier = Barrier(2)

    def attempt_start(event):
        with SQLiteAuditJournal(
            database_path,
            clock=lambda: NOW,
        ) as independent_journal:
            barrier.wait(timeout=10)

            try:
                independent_journal.record_execution_event(event)
                return "accepted"
            except ValueError:
                return "rejected"

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(attempt_start, event)
            for event in started_events
        ]

        results = [
            future.result(timeout=30)
            for future in futures
        ]

    assert results.count("accepted") == 1
    assert results.count("rejected") == 1

    entries = journal.snapshot()

    persisted_start_events = [
        entry.event
        for entry in entries
        if entry.event.event_type == "execution.started"
        and entry.event.execution_id
        == authorization.consumption.execution_id
    ]

    assert len(persisted_start_events) == 1
    assert journal.verify() is True

def test_concurrent_execution_termination_allows_only_one_winner(
    tmp_path,
    authorized_execution,
):
    journal, authorization = authorized_execution
    database_path = tmp_path / "audit.db"

    started_event = make_lifecycle_event(
        journal,
        authorization,
        "execution.started",
        NOW + timedelta(seconds=1),
    )

    completed_event = make_lifecycle_event(
        journal,
        authorization,
        "execution.completed",
        NOW + timedelta(seconds=2),
    )

    failed_event = make_lifecycle_event(
        journal,
        authorization,
        "execution.failed",
        NOW + timedelta(seconds=2),
    )

    journal.record_execution_event(started_event)

    barrier = Barrier(2)

    def attempt_termination(event):
        with SQLiteAuditJournal(
            database_path,
            clock=lambda: NOW,
        ) as independent_journal:
            barrier.wait(timeout=10)

            try:
                independent_journal.record_execution_event(event)
                return "accepted"
            except ValueError:
                return "rejected"

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = (
            executor.submit(attempt_termination, completed_event),
            executor.submit(attempt_termination, failed_event),
        )

        results = [future.result(timeout=30) for future in futures]

    assert results.count("accepted") == 1
    assert results.count("rejected") == 1

    entries = journal.snapshot()

    terminal_events = [
        entry.event
        for entry in entries
        if entry.event.event_type in {
            "execution.completed",
            "execution.failed",
        }
    ]

    assert len(terminal_events) == 1
    assert journal.verify() is True