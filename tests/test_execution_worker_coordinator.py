
"""Integration tests for PRAMAN worker execution coordination."""

import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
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
from framework.audit.sqlite_journal import SQLiteAuditJournal
from framework.execution.authorization import (
    ExecutionAuthorizationService,
)
from framework.execution.environment import (
    ExecutionEnvironmentProfile,
    NetworkPolicy,
    fingerprint_execution_environment,
)
from framework.execution.models import ExecutionManifest
from framework.execution.policies import ExecutionPolicy
from framework.execution.repository import RepositoryVerifier
from framework.execution.serialization import (
    fingerprint_execution_manifest,
)
from framework.execution.snapshot import ExecutionSourceSnapshotBuilder
from framework.execution.worker.coordinator import (
    WorkerExecutionCoordinator,
)
from framework.execution.worker.models import (
    WorkerExecutionRequest,
    WorkerExecutionResult,
    WorkerExecutionStatus,
)
from framework.execution.worker.runner import WorkerRunner
from framework.approval.models import (
    ApprovalRecord,
    ApprovalRequest,
    fingerprint_agent_request,
    fingerprint_qa_plan,
)

NOW = datetime(2026, 12, 6, 7, 0, tzinfo=timezone.utc)
TEST_PATH = "tests/test_example.py"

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

    def authenticate(self):
        return AuthenticatedPrincipal(
            subject="coordinator-test-approver",
            provider=self.provider_name,
            assertion_id=str(uuid4()),
            authenticated_at=NOW - timedelta(minutes=1),
            expires_at=NOW + timedelta(minutes=10),
        )


class FakeBackend:
    """Deterministic backend test double, not an isolation implementation."""

    backend_name = "gvisor"
    backend_version = "1.0.0"

    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.calls = 0
        self.received_request = None

    def execute(self, request):
        self.calls += 1
        self.received_request = request

        if self.error is not None:
            raise self.error

        return self.result


class StepClock:
    """Return monotonically increasing UTC timestamps."""

    def __init__(self, start):
        self.current = start
        self.calls = 0

    def __call__(self):
        value = self.current
        self.current += timedelta(seconds=1)
        self.calls += 1
        return value


def make_approval_policy():
    return ApprovalPolicy(
        version="1.0",
        max_request_lifetime_seconds=900,
        allowed_identity_providers=("test-provider",),
        require_rejection_reason=True,
    )


def build_scenario(tmp_path):
    root = create_repository(tmp_path)
    verifier = RepositoryVerifier()

    repository_snapshot = verifier.verify(
        root,
        test_paths=(TEST_PATH,),
    )

    manifest = ExecutionManifest(
        profile="pytest",
        test_paths=(TEST_PATH,),
        timeout_seconds=300,
        repository_fingerprint=repository_snapshot.fingerprint,
        repository_revision=repository_snapshot.revision,
        environment_fingerprint=fingerprint_execution_environment(
            ENVIRONMENT_PROFILE
        ),
        policy_version="1.0",
    )

    evidence = AgentEvidence(
        evidence_id="repo-001",
        source_type="repository",
        source_path=TEST_PATH,
        start_line=1,
        end_line=2,
        content="def test_example():\n    assert True\n",
    )

    agent_request = AgentRequest(
        objective="Verify example behavior",
        evidence=(evidence,),
        repository_revision=repository_snapshot.revision,
        constraints=("Do not modify source files.",),
    )

    plan = QAPlan(
        summary="Verify example behavior.",
        steps=(
            QAPlanStep(
                step_id="step-1",
                step_type="automated_test",
                title="Run example test",
                description="Verify the example test.",
                rationale="Evidence identifies the test.",
                expected_result="The test passes.",
                priority="high",
                evidence_refs=("repo-001",),
            ),
        ),
        limitations=(),
    )

    approval_request = ApprovalRequest(
        request_id=str(uuid4()),
        request_fingerprint=fingerprint_agent_request(agent_request),
        plan_fingerprint=fingerprint_qa_plan(plan),
        repository_fingerprint=repository_snapshot.fingerprint,
        repository_revision=repository_snapshot.revision,
        execution_manifest_fingerprint=(
            fingerprint_execution_manifest(manifest)
        ),
        policy_version="1.0",
        created_at=NOW - timedelta(minutes=2),
        expires_at=NOW + timedelta(minutes=13),
    )

    approval_policy = make_approval_policy()
    identity_provider = FakeIdentityProvider()

    approval_engine = ApprovalEngine(
        policy=approval_policy,
        identity_provider=identity_provider,
        clock=lambda: NOW,
    )

    database_path = tmp_path / "coordinator.db"

    journal = SQLiteAuditJournal(
        database_path,
        clock=lambda: NOW,
    )

    audited_engine = AuditedApprovalEngine(
        approval_engine,
        journal,
    )

    record = audited_engine.submit_decision(
        approval_request,
        "approved",
    )

    authorization_service = ExecutionAuthorizationService(
        repository_verifier=verifier,
        execution_policy=ExecutionPolicy(
            environment_profile=ENVIRONMENT_PROFILE,
        ),
        approval_policy=approval_policy,
        audit_journal=journal,
        clock=lambda: NOW,
    )

    authorization = authorization_service.authorize(
        approval_record_id=record.record_id,
        manifest=manifest,
        repository_directory=root,
    )

    snapshot_parent = tmp_path / "execution-snapshots"
    snapshot_parent.mkdir()

    source_snapshot = ExecutionSourceSnapshotBuilder(
        destination_parent=snapshot_parent,
    ).build(authorization.repository_snapshot)

    request = WorkerExecutionRequest(
        authorization=authorization,
        source_snapshot=source_snapshot,
        environment_profile=ENVIRONMENT_PROFILE,
    )

    return {
        "journal": journal,
        "approval_policy": approval_policy,
        "record": record,
        "authorization": authorization,
        "request": request,
    }


def make_result(authorization, status=WorkerExecutionStatus.PASSED):
    execution_id = authorization.consumption.execution_id
    started_at = NOW + timedelta(minutes=1)

    if status is WorkerExecutionStatus.PASSED:
        return WorkerExecutionResult(
            execution_id=execution_id,
            status=status,
            started_at=started_at,
            finished_at=started_at + timedelta(seconds=2),
            duration_ms=2000,
            exit_code=0,
            passed_count=1,
        )

    return WorkerExecutionResult(
        execution_id=execution_id,
        status=status,
        started_at=started_at,
        finished_at=started_at + timedelta(seconds=2),
        duration_ms=2000,
        exit_code=1,
        failed_count=1,
        error_code="worker_failed",
    )


def lifecycle_events(journal):
    entries = journal._verify_database()

    return [
        entry.event
        for entry in entries
        if entry.event.event_type.startswith("execution.")
        and entry.event.event_type
        in {
            "execution.started",
            "execution.completed",
            "execution.failed",
        }
    ]


def make_coordinator(journal, approval_policy, backend, clock=None):
    return WorkerExecutionCoordinator(
        approval_journal=journal,
        lifecycle_journal=journal,
        approval_policy=approval_policy,
        runner=WorkerRunner(backend),
        clock=clock or StepClock(NOW + timedelta(minutes=1)),
    )


def test_coordinator_records_successful_execution_lifecycle(tmp_path):
    scenario = build_scenario(tmp_path)

    try:
        backend = FakeBackend(
            result=make_result(scenario["authorization"])
        )

        coordinator = make_coordinator(
            scenario["journal"],
            scenario["approval_policy"],
            backend,
        )

        result = coordinator.run(
            scenario["authorization"],
            scenario["request"],
        )

        assert result.status is WorkerExecutionStatus.PASSED
        assert backend.calls == 1
        assert backend.received_request == scenario["request"]

        events = lifecycle_events(scenario["journal"])

        assert [event.event_type for event in events] == [
            "execution.started",
            "execution.completed",
        ]

        assert [event.outcome for event in events] == [
            "started",
            "succeeded",
        ]

        for event in events:
            assert (
                event.execution_id
                == scenario["authorization"].consumption.execution_id
            )
            assert (
                event.approval_record_id
                == scenario["record"].record_id
            )
            assert event.actor_subject == (
                scenario["record"].approver_subject
            )

        assert scenario["journal"].verify() is True
    finally:
        scenario["journal"].close()


def test_coordinator_rejects_result_for_different_execution(
    tmp_path,
):
    scenario = build_scenario(tmp_path)

    try:
        valid_result = make_result(scenario["authorization"])

        mismatched_result = WorkerExecutionResult(
            execution_id=str(uuid4()),
            status=valid_result.status,
            started_at=valid_result.started_at,
            finished_at=valid_result.finished_at,
            duration_ms=valid_result.duration_ms,
            exit_code=valid_result.exit_code,
            passed_count=valid_result.passed_count,
        )

        backend = FakeBackend(result=mismatched_result)

        coordinator = make_coordinator(
            scenario["journal"],
            scenario["approval_policy"],
            backend,
        )

        with pytest.raises(
            PermissionError,
            match="Backend result does not match the authorized execution",
        ):
            coordinator.run(
                scenario["authorization"],
                scenario["request"],
            )

        events = lifecycle_events(scenario["journal"])

        assert [event.event_type for event in events] == [
            "execution.started",
            "execution.failed",
        ]

        assert events[-1].outcome == "failed"
        assert backend.calls == 1
        assert scenario["journal"].verify() is True

    finally:
        scenario["journal"].close()


def test_coordinator_rejects_unallowlisted_identity_provider(
    tmp_path,
    monkeypatch,
):
    scenario = build_scenario(tmp_path)

    try:
        original_record = scenario["record"]

        altered_record = ApprovalRecord(
            record_id=original_record.record_id,
            approval_request=original_record.approval_request,
            decision=original_record.decision,
            approver_subject=original_record.approver_subject,
            identity_provider="untrusted-provider",
        )

        monkeypatch.setattr(
            scenario["journal"],
            "get_approval_record",
            lambda record_id: altered_record,
        )

        backend = FakeBackend(
            result=make_result(scenario["authorization"])
        )

        coordinator = make_coordinator(
            scenario["journal"],
            scenario["approval_policy"],
            backend,
        )

        with pytest.raises(
            PermissionError,
            match="identity provider",
        ):
            coordinator.run(
                scenario["authorization"],
                scenario["request"],
            )

        assert backend.calls == 0
        assert lifecycle_events(scenario["journal"]) == []
        assert scenario["journal"].verify() is True

    finally:
        scenario["journal"].close()


def test_coordinator_rejects_altered_approved_manifest(
    tmp_path,
    monkeypatch,
):
    scenario = build_scenario(tmp_path)

    try:
        original_record = scenario["record"]
        original_request = original_record.approval_request

        altered_request = ApprovalRequest(
            request_id=original_request.request_id,
            request_fingerprint=original_request.request_fingerprint,
            plan_fingerprint=original_request.plan_fingerprint,
            repository_fingerprint=original_request.repository_fingerprint,
            repository_revision=original_request.repository_revision,
            execution_manifest_fingerprint="c" * 64,
            policy_version=original_request.policy_version,
            created_at=original_request.created_at,
            expires_at=original_request.expires_at,
        )

        altered_record = ApprovalRecord(
            record_id=original_record.record_id,
            approval_request=altered_request,
            decision=original_record.decision,
            approver_subject=original_record.approver_subject,
            identity_provider=original_record.identity_provider,
        )

        monkeypatch.setattr(
            scenario["journal"],
            "get_approval_record",
            lambda record_id: altered_record,
        )

        backend = FakeBackend(
            result=make_result(scenario["authorization"])
        )

        coordinator = make_coordinator(
            scenario["journal"],
            scenario["approval_policy"],
            backend,
        )

        with pytest.raises(
            PermissionError,
            match="manifest_fingerprint",
        ):
            coordinator.run(
                scenario["authorization"],
                scenario["request"],
            )

        assert backend.calls == 0
        assert lifecycle_events(scenario["journal"]) == []
        assert scenario["journal"].verify() is True

    finally:
        scenario["journal"].close()


def test_coordinator_accepts_historically_valid_expired_approval(
    tmp_path,
):
    scenario = build_scenario(tmp_path)

    try:
        # The approval expired after it was successfully consumed.
        # Historical validation must not invalidate that authorization.
        clock = StepClock(NOW + timedelta(minutes=14))

        backend = FakeBackend(
            result=make_result(scenario["authorization"])
        )

        coordinator = make_coordinator(
            scenario["journal"],
            scenario["approval_policy"],
            backend,
            clock=clock,
        )

        result = coordinator.run(
            scenario["authorization"],
            scenario["request"],
        )

        assert result.status is WorkerExecutionStatus.PASSED
        assert backend.calls == 1
        assert scenario["journal"].verify() is True
    finally:
        scenario["journal"].close()


def test_coordinator_records_worker_failure(tmp_path):
    scenario = build_scenario(tmp_path)

    try:
        backend = FakeBackend(
            error=RuntimeError("simulated worker failure")
        )

        coordinator = make_coordinator(
            scenario["journal"],
            scenario["approval_policy"],
            backend,
        )

        with pytest.raises(
            RuntimeError,
            match="simulated worker failure",
        ):
            coordinator.run(
                scenario["authorization"],
                scenario["request"],
            )

        events = lifecycle_events(scenario["journal"])

        assert [event.event_type for event in events] == [
            "execution.started",
            "execution.failed",
        ]

        assert events[-1].outcome == "failed"
        assert backend.calls == 1
        assert scenario["journal"].verify() is True
    finally:
        scenario["journal"].close()


def test_coordinator_does_not_dispatch_when_start_audit_fails(
    tmp_path,
    monkeypatch,
):
    scenario = build_scenario(tmp_path)

    try:
        backend = FakeBackend(
            result=make_result(scenario["authorization"])
        )

        def fail_start(event):
            if event.event_type == "execution.started":
                raise OSError("simulated start audit failure")

            raise AssertionError("Unexpected audit event.")

        monkeypatch.setattr(
            scenario["journal"],
            "record_execution_event",
            fail_start,
        )

        coordinator = make_coordinator(
            scenario["journal"],
            scenario["approval_policy"],
            backend,
        )

        with pytest.raises(
            OSError,
            match="simulated start audit failure",
        ):
            coordinator.run(
                scenario["authorization"],
                scenario["request"],
            )

        assert backend.calls == 0
    finally:
        scenario["journal"].close()


def test_coordinator_does_not_retry_failed_terminal_audit(
    tmp_path,
    monkeypatch,
):
    scenario = build_scenario(tmp_path)

    try:
        backend = FakeBackend(
            result=make_result(scenario["authorization"])
        )

        original_record = (
            scenario["journal"].record_execution_event
        )

        def fail_terminal(event):
            if event.event_type == "execution.completed":
                raise OSError("simulated terminal audit failure")

            return original_record(event)

        monkeypatch.setattr(
            scenario["journal"],
            "record_execution_event",
            fail_terminal,
        )

        coordinator = make_coordinator(
            scenario["journal"],
            scenario["approval_policy"],
            backend,
        )

        with pytest.raises(
            OSError,
            match="simulated terminal audit failure",
        ):
            coordinator.run(
                scenario["authorization"],
                scenario["request"],
            )

        events = lifecycle_events(scenario["journal"])

        assert [event.event_type for event in events] == [
            "execution.started",
        ]

        assert backend.calls == 1
        assert scenario["journal"].verify() is True
    finally:
        scenario["journal"].close()



def test_coordinator_rejects_non_request_before_dispatch(tmp_path):
    scenario = build_scenario(tmp_path)

    try:
        backend = FakeBackend(
            result=make_result(scenario["authorization"])
        )

        coordinator = make_coordinator(
            scenario["journal"],
            scenario["approval_policy"],
            backend,
        )

        with pytest.raises(
            TypeError,
            match="request must be an exact WorkerExecutionRequest",
        ):
            coordinator.run(
                scenario["authorization"],
                object(),
            )

        assert backend.calls == 0
        assert lifecycle_events(scenario["journal"]) == []
    finally:
        scenario["journal"].close()