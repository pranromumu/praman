
"""Integration tests for PRAMAN execution authorization."""

import subprocess
from dataclasses import replace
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
from framework.audit.models import AuditEvent
from framework.audit.sqlite_journal import SQLiteAuditJournal
from framework.execution.authorization import (
    ExecutionAuthorization,
    ExecutionAuthorizationService,
)
from framework.execution.environment import (
    ExecutionEnvironmentProfile,
    NetworkPolicy,
    fingerprint_execution_environment,
)
from framework.execution.models import (
    ApprovalConsumption,
    ExecutionManifest,
)
from framework.execution.repository import (
    RepositorySnapshot,
    RepositoryVerifier,
)
from framework.execution.policies import ExecutionPolicy
from framework.execution.repository import RepositoryVerifier
from framework.execution.serialization import (
    fingerprint_execution_manifest,
)
from framework.execution.snapshot import (
    ExecutionSourceSnapshotBuilder,
)
from framework.execution.worker.models import WorkerExecutionRequest
from framework.execution.snapshot_manifest import (
    ExecutionSnapshotFile,
    ExecutionSnapshotManifest,
)


NOW = datetime(2026, 12, 6, 7, 0, tzinfo=timezone.utc)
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
        self.calls = 0

    def authenticate(self):
        self.calls += 1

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


def make_approved_record(
    journal,
    manifest,
    snapshot,
    *,
    now=NOW,
    decision="approved",
    expires_at=None,
):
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
        created_at=now - timedelta(minutes=2),
        expires_at=expires_at or now + timedelta(minutes=13),
    )

    identity_provider = FakeIdentityProvider(now)
    approval_policy = make_approval_policy()

    approval_engine = ApprovalEngine(
        policy=approval_policy,
        identity_provider=identity_provider,
        clock=lambda: now,
    )

    audited_engine = AuditedApprovalEngine(
        approval_engine,
        journal,
    )

    record = audited_engine.submit_decision(
        request,
        decision,
        "Test rejection." if decision == "rejected" else "",
    )

    return record, approval_policy, identity_provider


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


def make_service(
    journal,
    approval_policy,
    *,
    verifier=None,
    clock=None,
):
    return ExecutionAuthorizationService(
        repository_verifier=(
            verifier
            if verifier is not None
            else RepositoryVerifier()
        ),
        execution_policy=ExecutionPolicy(
            environment_profile=ENVIRONMENT_PROFILE,
        ),
        approval_policy=approval_policy,
        audit_journal=journal,
        clock=(
            clock
            if clock is not None
            else lambda: NOW
        ),
    )


def test_authorization_service_retains_independent_policy_copies(
    tmp_path,
):
    original_environment = replace(ENVIRONMENT_PROFILE)
    original_execution_policy = ExecutionPolicy(
        environment_profile=original_environment,
    )
    original_approval_policy = make_approval_policy()

    with SQLiteAuditJournal(
        tmp_path / "policy-copy.db"
    ) as journal:
        service = ExecutionAuthorizationService(
            repository_verifier=RepositoryVerifier(),
            execution_policy=original_execution_policy,
            approval_policy=original_approval_policy,
            audit_journal=journal,
            clock=lambda: NOW,
        )

        # Mutate the caller-owned objects after service construction.
        object.__setattr__(
            original_environment,
            "profile_id",
            "tampered-profile",
        )
        object.__setattr__(
            original_execution_policy,
            "version",
            "9.9",
        )
        object.__setattr__(
            original_approval_policy,
            "max_request_lifetime_seconds",
            1,
        )

        # The service must retain independent, original values.
        assert (
            service._execution_policy.environment_profile
            is not original_environment
        )
        assert (
            service._execution_policy.environment_profile.profile_id
            == ENVIRONMENT_PROFILE.profile_id
        )
        assert service._execution_policy.version == "1.0"
        assert (
            service._approval_policy.max_request_lifetime_seconds
            == 900
        )

        assert service._execution_policy is not original_execution_policy
        assert service._approval_policy is not original_approval_policy


def test_authorization_service_retains_independent_repository_verifier_configuration(
    tmp_path,
):
    original_verifier = RepositoryVerifier(
        timeout_seconds=17,
        max_test_paths=23,
    )

    with SQLiteAuditJournal(
        tmp_path / "verifier-copy.db"
    ) as journal:
        service = ExecutionAuthorizationService(
            repository_verifier=original_verifier,
            execution_policy=ExecutionPolicy(
                environment_profile=replace(ENVIRONMENT_PROFILE),
            ),
            approval_policy=make_approval_policy(),
            audit_journal=journal,
            clock=lambda: NOW,
        )

        # Mutate the caller-owned verifier after service construction.
        original_verifier._timeout_seconds = 1
        original_verifier._max_test_paths = 1

        # The service must retain independent original settings.
        assert service._repository_verifier is not original_verifier
        assert service._repository_verifier._timeout_seconds == 17
        assert service._repository_verifier._max_test_paths == 23


def test_authorization_service_preserves_falsey_clock_callable(tmp_path):
    class FalseyClock:
        def __bool__(self):
            return False

        def __call__(self):
            return NOW

    supplied_clock = FalseyClock()

    with SQLiteAuditJournal(
        tmp_path / "falsey-clock.db"
    ) as journal:
        service = make_service(
            journal,
            make_approval_policy(),
            clock=supplied_clock,
        )

        assert service._clock is supplied_clock
        assert service._clock() == NOW

def assert_approval_not_consumed(journal, approval_record_id):
    row = journal._connection.execute(
        """
        SELECT COUNT(*)
        FROM approval_consumptions
        WHERE approval_record_id = ?
        """,
        (approval_record_id,),
    ).fetchone()

    assert row == (0,), (
        f"Approval {approval_record_id} was consumed unexpectedly."
    )


def test_authorize_returns_verified_one_time_authorization(tmp_path):
    root = create_repository(tmp_path)
    database_path = tmp_path / "authorization.db"

    verifier = RepositoryVerifier()
    snapshot = verifier.verify(
        root,
        test_paths=("tests/test_example.py",),
    )
    manifest = make_manifest(snapshot)

    with SQLiteAuditJournal(
        database_path,
        clock=lambda: NOW,
    ) as journal:
        record, policy, provider = make_approved_record(
            journal,
            manifest,
            snapshot,
        )

        service = make_service(
            journal,
            policy,
            verifier=verifier,
        )

        authorization = service.authorize(
            approval_record_id=record.record_id,
            manifest=manifest,
            repository_directory=root,
        )

        assert type(authorization) is ExecutionAuthorization
        assert authorization.manifest == manifest
        assert authorization.repository_snapshot == snapshot
        assert (
            authorization.consumption.approval_record_id
            == record.record_id
        )
        assert (
            authorization.consumption.manifest_fingerprint
            == fingerprint_execution_manifest(manifest)
        )

        # Materialize the exact repository snapshot returned by authorization.
        snapshot_parent = tmp_path / "execution-snapshots"
        snapshot_parent.mkdir()

        snapshot_builder = ExecutionSourceSnapshotBuilder(
            destination_parent=snapshot_parent,
        )

        source_snapshot = snapshot_builder.build(
            authorization.repository_snapshot
        )

        # The materialized snapshot must preserve the authorized identity.
        assert (
            source_snapshot.repository_fingerprint
            == authorization.repository_snapshot.fingerprint
        )
        assert (
            source_snapshot.revision
            == authorization.repository_snapshot.revision
        )
        assert (
            source_snapshot.tree
            == authorization.repository_snapshot.tree
        )

        # Verify the actual materialized source file.
        materialized_test = (
            Path(source_snapshot.snapshot_directory)
            / "tests"
            / "test_example.py"
        )

        assert materialized_test.read_text(encoding="utf-8") == (
            "def test_example():\n"
            "    assert True\n"
        )

        assert source_snapshot.manifest.repository_fingerprint == (
            authorization.repository_snapshot.fingerprint
        )
        assert provider.calls == 1

    # Consumption must persist after the database is reopened.
    with SQLiteAuditJournal(
        database_path,
        clock=lambda: NOW,
    ) as reopened:
        service = make_service(
            reopened,
            policy,
            verifier=verifier,
        )

        with pytest.raises(
            PermissionError,
            match="consumed",
        ):
            service.authorize(
                approval_record_id=record.record_id,
                manifest=manifest,
                repository_directory=root,
            )


def test_authorize_rejects_unknown_approval_record(tmp_path):
    root = create_repository(tmp_path)
    snapshot = RepositoryVerifier().verify(
        root,
        test_paths=("tests/test_example.py",),
    )
    manifest = make_manifest(snapshot)

    with SQLiteAuditJournal(
        tmp_path / "unknown-approval-record.db",
        clock=lambda: NOW,
    ) as journal:
        record, policy, _ = make_approved_record(
            journal,
            manifest,
            snapshot,
        )

        unknown_record_id = str(uuid4())

        service = make_service(journal, policy)

        event_count_before = len(journal.snapshot())

        with pytest.raises(
            PermissionError,
            match="does not exist",
        ):
            service.authorize(
                approval_record_id=unknown_record_id,
                manifest=manifest,
                repository_directory=root,
            )

        assert_approval_not_consumed(
            journal,
            record.record_id,
        )
        assert len(journal.snapshot()) == event_count_before
        assert journal.verify() is True
        assert_approval_not_consumed(journal, record.record_id)


def test_authorize_rejects_manifest_not_approved(tmp_path):
    root = create_repository(tmp_path)
    snapshot = RepositoryVerifier().verify(
        root,
        test_paths=("tests/test_example.py",),
    )
    manifest = make_manifest(snapshot)

    with SQLiteAuditJournal(
        tmp_path / "manifest-mismatch.db",
        clock=lambda: NOW,
    ) as journal:
        record, policy, _ = make_approved_record(
            journal,
            manifest,
            snapshot,
        )

        changed_manifest = ExecutionManifest(
            profile="pytest",
            test_paths=("tests/test_example.py",),
            timeout_seconds=301,
            repository_fingerprint=snapshot.fingerprint,
            repository_revision=snapshot.revision,
            environment_fingerprint=ENVIRONMENT_FINGERPRINT,
            policy_version="1.0",
        )

        service = make_service(journal, policy)

        with pytest.raises(
            PermissionError,
            match="approved manifest",
        ):
            service.authorize(
                approval_record_id=record.record_id,
                manifest=changed_manifest,
                repository_directory=root,
            )

def test_authorize_rejects_rejected_approval(tmp_path):
    root = create_repository(tmp_path)
    snapshot = RepositoryVerifier().verify(
        root,
        test_paths=("tests/test_example.py",),
    )
    manifest = make_manifest(snapshot)

    with SQLiteAuditJournal(
        tmp_path / "rejected.db",
        clock=lambda: NOW,
    ) as journal:
        record, policy, _ = make_approved_record(
            journal,
            manifest,
            snapshot,
            decision="rejected",
        )

        service = make_service(journal, policy)

        with pytest.raises(
            PermissionError,
            match="Rejected approval",
        ):
            service.authorize(
                approval_record_id=record.record_id,
                manifest=manifest,
                repository_directory=root,
            )


def test_authorize_rejects_expired_approval(tmp_path):
    root = create_repository(tmp_path)
    snapshot = RepositoryVerifier().verify(
        root,
        test_paths=("tests/test_example.py",),
    )
    manifest = make_manifest(snapshot)

    expired_time = NOW + timedelta(minutes=2)

    with SQLiteAuditJournal(
        tmp_path / "expired.db",
        clock=lambda: expired_time,
    ) as journal:
        record, policy, _ = make_approved_record(
            journal,
            manifest,
            snapshot,
            expires_at=NOW + timedelta(minutes=1),
        )

        service = make_service(
            journal,
            policy,
            clock=lambda: expired_time,
        )

        with pytest.raises(
            PermissionError,
            match="expired",
        ):
            service.authorize(
                approval_record_id=record.record_id,
                manifest=manifest,
                repository_directory=root,
            )


def test_authorize_rejects_approval_expiring_before_journal_consumption(
    tmp_path,
):
    root = create_repository(tmp_path)
    snapshot = RepositoryVerifier().verify(
        root,
        test_paths=("tests/test_example.py",),
    )
    manifest = make_manifest(snapshot)

    journal_time = NOW + timedelta(minutes=2)

    with SQLiteAuditJournal(
        tmp_path / "journal-expiry-boundary.db",
        clock=lambda: journal_time,
    ) as journal:
        record, policy, _ = make_approved_record(
            journal,
            manifest,
            snapshot,
            expires_at=NOW + timedelta(minutes=1),
        )

        # The service's preliminary check sees a valid approval.
        service = make_service(
            journal,
            policy,
            clock=lambda: NOW,
        )

        # The journal's authoritative clock sees an expired approval.
        with pytest.raises(
            PermissionError,
            match="expired",
        ):
            service.authorize(
                approval_record_id=record.record_id,
                manifest=manifest,
                repository_directory=root,
            )

        # The failed final authorization must not consume the approval.
        assert_approval_not_consumed(journal, record.record_id)
        assert journal.event_count == 1
        assert journal.verify() is True


def test_authorize_rejects_dirty_repository_without_consuming(
    tmp_path,
):
    root = create_repository(tmp_path)
    snapshot = RepositoryVerifier().verify(
        root,
        test_paths=("tests/test_example.py",),
    )
    manifest = make_manifest(snapshot)

    with SQLiteAuditJournal(
        tmp_path / "dirty-repository.db",
        clock=lambda: NOW,
    ) as journal:
        record, policy, _ = make_approved_record(
            journal,
            manifest,
            snapshot,
        )

        (root / "tests" / "test_example.py").write_text(
            "# changed after approval\n",
            encoding="utf-8",
        )

        service = make_service(journal, policy)

        with pytest.raises(
            PermissionError,
            match="not clean",
        ):
            service.authorize(
                approval_record_id=record.record_id,
                manifest=manifest,
                repository_directory=root,
            )

        assert journal.verify() is True
        assert journal.get_approval_record(record.record_id) == record


def test_authorize_rejects_repository_change_before_consumption(
    tmp_path,
    monkeypatch,
):
    root = create_repository(tmp_path)
    verifier = RepositoryVerifier()
    snapshot = verifier.verify(
        root,
        test_paths=("tests/test_example.py",),
    )
    manifest = make_manifest(snapshot)

    with SQLiteAuditJournal(
        tmp_path / "repository-race.db",
        clock=lambda: NOW,
    ) as journal:
        record, policy, _ = make_approved_record(
            journal,
            manifest,
            snapshot,
        )

        service = make_service(
            journal,
            policy,
            verifier=verifier,
        )

        original_reverify = service._repository_verifier.reverify

        def change_repository_then_reverify(
            original_snapshot,
            *,
            test_paths,
        ):
            (root / "tests" / "test_example.py").write_text(
                "# changed before re-verification\n",
                encoding="utf-8",
            )

            return original_reverify(
                original_snapshot,
                test_paths=test_paths,
            )

        monkeypatch.setattr(
            service._repository_verifier,
            "reverify",
            change_repository_then_reverify,
        )

        with pytest.raises(
            PermissionError,
            match="not clean",
        ):
            service.authorize(
                approval_record_id=record.record_id,
                manifest=manifest,
                repository_directory=root,
            )

        assert journal.verify() is True
        assert journal.get_approval_record(record.record_id) == record



@pytest.mark.parametrize(
    ("model_name", "field_name", "invalid_value"),
    [
        ("manifest", "timeout_seconds", 0),
        ("repository_snapshot", "revision", "invalid-revision"),
        ("consumption", "manifest_fingerprint", "invalid-fingerprint"),
    ],
)
def test_execution_authorization_rejects_invalid_nested_models(
    tmp_path,
    model_name,
    field_name,
    invalid_value,
):
    root = create_repository(tmp_path)
    verifier = RepositoryVerifier()

    snapshot = verifier.verify(
        root,
        test_paths=("tests/test_example.py",),
    )
    manifest = make_manifest(snapshot)

    with SQLiteAuditJournal(
        tmp_path / "authorization-validation.db",
        clock=lambda: NOW,
    ) as journal:
        record, policy, _ = make_approved_record(
            journal,
            manifest,
            snapshot,
        )

        service = make_service(
            journal,
            policy,
            verifier=verifier,
        )

        authorization = service.authorize(
            approval_record_id=record.record_id,
            manifest=manifest,
            repository_directory=root,
        )

        nested_model = getattr(authorization, model_name)

        object.__setattr__(
            nested_model,
            field_name,
            invalid_value,
        )

        with pytest.raises((TypeError, ValueError)):
            ExecutionAuthorization(
                manifest=authorization.manifest,
                repository_snapshot=authorization.repository_snapshot,
                consumption=authorization.consumption,
            )


def test_execution_authorization_retains_independent_validated_models(
    tmp_path,
):
    root = create_repository(tmp_path)
    verifier = RepositoryVerifier()

    snapshot = verifier.verify(
        root,
        test_paths=("tests/test_example.py",),
    )
    manifest = make_manifest(snapshot)

    with SQLiteAuditJournal(
        tmp_path / "authorization-independent-models.db",
        clock=lambda: NOW,
    ) as journal:
        record, policy, _ = make_approved_record(
            journal,
            manifest,
            snapshot,
        )

        service = make_service(
            journal,
            policy,
            verifier=verifier,
        )

        # Authorize the original manifest before attempting mutation.
        original = service.authorize(
            approval_record_id=record.record_id,
            manifest=manifest,
            repository_directory=root,
        )

        # The service must retain an independent copy of the caller's
        # manifest, even if the caller later bypasses frozen protections.
        assert original.manifest is not manifest

        object.__setattr__(
            manifest,
            "timeout_seconds",
            301,
        )

        assert original.manifest.timeout_seconds == 300

        original_manifest = original.manifest
        original_snapshot = original.repository_snapshot
        original_consumption = original.consumption

        independent = ExecutionAuthorization(
            manifest=original_manifest,
            repository_snapshot=original_snapshot,
            consumption=original_consumption,
        )

        # The constructor must retain validated copies, not aliases.
        assert independent.manifest is not original_manifest
        assert independent.repository_snapshot is not original_snapshot
        assert independent.consumption is not original_consumption

        expected_revision = independent.repository_snapshot.revision
        expected_consumption_id = independent.consumption.consumption_id

        # Simulate mutation of the caller-owned original objects.
        object.__setattr__(
            original_manifest,
            "timeout_seconds",
            301,
        )
        object.__setattr__(
            original_snapshot,
            "revision",
            "f" * 40,
        )
        object.__setattr__(
            original_consumption,
            "consumption_id",
            str(uuid4()),
        )

        # The independently constructed authorization must remain intact.
        assert independent.manifest.timeout_seconds == 300
        assert independent.repository_snapshot.revision == expected_revision
        assert independent.consumption.consumption_id == expected_consumption_id

@pytest.mark.parametrize(
    ("component", "field_name", "replacement"),
    [
        ("manifest", "timeout_seconds", 301),
        ("repository_snapshot", "revision", "f" * 40),
        ("consumption", "manifest_fingerprint", "a" * 64),
    ],
)
def test_execution_authorization_rejects_valid_but_inconsistent_models(
    tmp_path,
    component,
    field_name,
    replacement,
):
    root = create_repository(tmp_path)
    verifier = RepositoryVerifier()

    snapshot = verifier.verify(
        root,
        test_paths=("tests/test_example.py",),
    )
    manifest = make_manifest(snapshot)

    with SQLiteAuditJournal(
        tmp_path / "authorization-inconsistent-models.db",
        clock=lambda: NOW,
    ) as journal:
        record, policy, _ = make_approved_record(
            journal,
            manifest,
            snapshot,
        )

        service = make_service(
            journal,
            policy,
            verifier=verifier,
        )

        # Consume the approval exactly once.
        original = service.authorize(
            approval_record_id=record.record_id,
            manifest=manifest,
            repository_directory=root,
        )

        # Start with the three independently validated models.
        components = {
            "manifest": original.manifest,
            "repository_snapshot": original.repository_snapshot,
            "consumption": original.consumption,
        }

        # Replace one component with a valid model that is inconsistent
        # with the other two components.
        inconsistent_component = replace(
            components[component],
            **{field_name: replacement},
        )
        components[component] = inconsistent_component

        # The authorization contract must reject the inconsistency.
        with pytest.raises(ValueError):
            ExecutionAuthorization(
                manifest=components["manifest"],
                repository_snapshot=components["repository_snapshot"],
                consumption=components["consumption"],
            )

def build_worker_request_inputs(tmp_path):
    """Create a real approved authorization and materialized source snapshot."""

    root = create_repository(tmp_path)

    verifier = RepositoryVerifier()
    repository_snapshot = verifier.verify(
        root,
        test_paths=("tests/test_example.py",),
    )
    manifest = make_manifest(repository_snapshot)

    database_path = tmp_path / "worker-authorization.db"

    with SQLiteAuditJournal(
        database_path,
        clock=lambda: NOW,
    ) as journal:
        record, policy, _provider = make_approved_record(
            journal,
            manifest,
            repository_snapshot,
        )

        service = make_service(
            journal,
            policy,
            verifier=verifier,
        )

        authorization = service.authorize(
            approval_record_id=record.record_id,
            manifest=manifest,
            repository_directory=root,
        )

        snapshot_parent = tmp_path / "worker-snapshots"
        snapshot_parent.mkdir()

        source_snapshot = ExecutionSourceSnapshotBuilder(
            destination_parent=snapshot_parent,
        ).build(authorization.repository_snapshot)

    return authorization, source_snapshot


def test_worker_execution_request_accepts_verified_authorization_and_snapshot(
    tmp_path,
):
    authorization, source_snapshot = build_worker_request_inputs(
        tmp_path,
    )

    request = WorkerExecutionRequest(
        authorization=authorization,
        source_snapshot=source_snapshot,
        environment_profile=ENVIRONMENT_PROFILE,
    )

    assert request.authorization.manifest == authorization.manifest
    assert request.source_snapshot.fingerprint == source_snapshot.fingerprint
    assert request.environment_profile == ENVIRONMENT_PROFILE

    # The request reconstructs its nested contracts instead of retaining
    # the caller's original object references.
    assert request.authorization is not authorization
    assert request.source_snapshot is not source_snapshot
    assert request.environment_profile is not ENVIRONMENT_PROFILE
    assert request.source_snapshot.manifest is not source_snapshot.manifest


def test_worker_execution_request_rejects_unapproved_environment(
    tmp_path,
):
    authorization, source_snapshot = build_worker_request_inputs(
        tmp_path,
    )

    different_environment = replace(
        ENVIRONMENT_PROFILE,
        output_limit_bytes=ENVIRONMENT_PROFILE.output_limit_bytes + 1,
    )

    with pytest.raises(
        ValueError,
        match="does not match the approved manifest",
    ):
        WorkerExecutionRequest(
            authorization=authorization,
            source_snapshot=source_snapshot,
            environment_profile=different_environment,
        )


def test_worker_execution_request_rejects_snapshot_from_another_repository(
    tmp_path,
):
    authorization, _source_snapshot = build_worker_request_inputs(
        tmp_path,
    )

    other_parent = tmp_path / "other"
    other_parent.mkdir()
    other_root = create_repository(other_parent)

    other_verifier = RepositoryVerifier()
    other_repository_snapshot = other_verifier.verify(
        other_root,
        test_paths=("tests/test_example.py",),
    )

    other_snapshot_parent = tmp_path / "other-snapshots"
    other_snapshot_parent.mkdir()

    other_source_snapshot = ExecutionSourceSnapshotBuilder(
        destination_parent=other_snapshot_parent,
    ).build(other_repository_snapshot)

    with pytest.raises(
        ValueError,
        match="does not match the authorized repository",
    ):
        WorkerExecutionRequest(
            authorization=authorization,
            source_snapshot=other_source_snapshot,
            environment_profile=ENVIRONMENT_PROFILE,
        )

def test_worker_execution_request_rejects_missing_approved_test_path(
    tmp_path,
):
    authorization, source_snapshot = build_worker_request_inputs(
        tmp_path,
    )

    original_file = source_snapshot.manifest.files[0]

    replacement_file = ExecutionSnapshotFile(
        relative_path="tests/test_replacement.py",
        git_mode=original_file.git_mode,
        git_object_id=original_file.git_object_id,
        size_bytes=original_file.size_bytes,
        content_sha256=original_file.content_sha256,
    )

    replacement_manifest = ExecutionSnapshotManifest(
        repository_fingerprint=source_snapshot.repository_fingerprint,
        revision=source_snapshot.revision,
        tree=source_snapshot.tree,
        files=(replacement_file,),
        total_size_bytes=source_snapshot.total_size_bytes,
    )

    replacement_snapshot = replace(
        source_snapshot,
        fingerprint=replacement_manifest.fingerprint,
        file_count=1,
        manifest=replacement_manifest,
    )

    with pytest.raises(
        ValueError,
        match="Approved test paths are missing",
    ):
        WorkerExecutionRequest(
            authorization=authorization,
            source_snapshot=replacement_snapshot,
            environment_profile=ENVIRONMENT_PROFILE,
        )