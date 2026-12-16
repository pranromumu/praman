
"""End-to-end integration test for the PRAMAN Phase 6 workflow."""

import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest

from framework.agents.agent import AIQAAgent
from framework.agents.context import (
    build_agent_context,
)
from framework.agents.models import AgentRequest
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
    ExecutionAuthorization,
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
from framework.execution.snapshot import (
    ExecutionSourceSnapshotBuilder,
)
from framework.knowledge.pipeline import search_knowledge
from framework.repository.inspection import inspect_repository_file


NOW = datetime(2026, 12, 12, 7, 0, tzinfo=timezone.utc)

TEST_PATH = "tests/test_example.py"

TEST_CONTENT = (
    "def test_example():\n"
    "    assert True\n"
)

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


class FakeIdentityProvider:
    """Deterministic identity provider for the integration test."""

    provider_name = "test-provider"

    def __init__(self):
        self.calls = 0

    def authenticate(self):
        self.calls += 1

        return AuthenticatedPrincipal(
            subject="phase6-test-approver",
            provider=self.provider_name,
            assertion_id=str(uuid4()),
            authenticated_at=NOW - timedelta(minutes=1),
            expires_at=NOW + timedelta(minutes=10),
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


def read_git_blob(
    directory: Path,
    revision: str,
    relative_path: str,
) -> str:
    result = subprocess.run(
        [
            "git",
            "-C",
            str(directory),
            "show",
            f"{revision}:{relative_path}",
        ],
        capture_output=True,
        check=True,
        text=True,
        timeout=10,
        shell=False,
    )
    return result.stdout


def create_repository(tmp_path: Path) -> Path:
    root = tmp_path / "repository"
    root.mkdir()

    run_git(root, "init")
    run_git(root, "config", "user.name", "PRAMAN Tests")
    run_git(root, "config", "user.email", "tests@example.invalid")

    tests_directory = root / "tests"
    tests_directory.mkdir()

    (tests_directory / "test_example.py").write_bytes(
    TEST_CONTENT.encode("utf-8")
    )
    run_git(root, "add", ".")
    run_git(root, "commit", "-m", "Initial test commit")

    return root


def make_approval_policy() -> ApprovalPolicy:
    return ApprovalPolicy(
        version="1.0",
        max_request_lifetime_seconds=900,
        allowed_identity_providers=("test-provider",),
        require_rejection_reason=True,
    )


def make_execution_service(
    journal: SQLiteAuditJournal,
    approval_policy: ApprovalPolicy,
    verifier: RepositoryVerifier,
) -> ExecutionAuthorizationService:
    return ExecutionAuthorizationService(
        repository_verifier=verifier,
        execution_policy=ExecutionPolicy(
            environment_profile=ENVIRONMENT_PROFILE,
        ),
        approval_policy=approval_policy,
        audit_journal=journal,
        clock=lambda: NOW,
    )


def test_complete_phase6_agent_approval_authorization_workflow(
    tmp_path,
):
    # 1. Create and verify a clean Git repository.
    root = create_repository(tmp_path)

    verifier = RepositoryVerifier()

    snapshot = verifier.verify(
        root,
        test_paths=(TEST_PATH,),
    )

    # 2. Inspect the actual repository file.
    inspection = inspect_repository_file(
        root,
        TEST_PATH,
    )

    assert inspection.content == TEST_CONTENT

    # The inspected content must match the exact Git blob
    # belonging to the verified revision.
    committed_content = read_git_blob(
        root,
        snapshot.revision,
        TEST_PATH,
    )

    assert inspection.content == committed_content

    # Reject any repository identity change during inspection.
    verifier.reverify(
        snapshot,
        test_paths=(TEST_PATH,),
    )

    # 3. Build real agent evidence and context.
    objective = "Verify the committed example test."

    context = build_agent_context(
        objective=objective,
        repository_inspections=(inspection,),
        repository_revision=snapshot.revision,
    )

    assert context.evidence
    assert context.evidence[0].source_path == TEST_PATH
    assert context.evidence[0].content == committed_content
    assert context.repository_revision == snapshot.revision

    # 4. Generate a plan through the real local AIQAAgent.
    agent = AIQAAgent()
    plan = agent.plan(context)

    assert plan.steps

    available_evidence_ids = {
        evidence.evidence_id
        for evidence in context.evidence
    }

    for step in plan.steps:
        assert set(step.evidence_refs).issubset(
            available_evidence_ids
        )

    # Reconstruct the exact request AIQAAgent validated internally.
    agent_request = AgentRequest(
        objective=context.objective,
        evidence=context.evidence,
        repository_revision=context.repository_revision,
    )

    # 5. Bind the real request and plan to an execution manifest.
    manifest = ExecutionManifest(
        profile="pytest",
        test_paths=(TEST_PATH,),
        timeout_seconds=300,
        repository_fingerprint=snapshot.fingerprint,
        repository_revision=snapshot.revision,
        environment_fingerprint=ENVIRONMENT_FINGERPRINT,
        policy_version="1.0",
    )

    approval_request = ApprovalRequest(
        request_id=str(uuid4()),
        request_fingerprint=fingerprint_agent_request(
            agent_request
        ),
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

    # 6. Obtain approval through the real approval and audit engines.
    database_path = tmp_path / "phase6-workflow.db"
    approval_policy = make_approval_policy()
    identity_provider = FakeIdentityProvider()

    approval_engine = ApprovalEngine(
        policy=approval_policy,
        identity_provider=identity_provider,
        clock=lambda: NOW,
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
            approval_request,
            "approved",
        )

        assert record.decision.decision == "approved"
        assert identity_provider.calls == 1
        assert journal.verify() is True

        # 7. Consume the persisted approval through real authorization.
        service = make_execution_service(
            journal,
            approval_policy,
            verifier,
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

        # 8. Materialize the exact authorized repository snapshot.
        snapshot_parent = tmp_path / "execution-snapshots"
        snapshot_parent.mkdir()

        snapshot_builder = ExecutionSourceSnapshotBuilder(
            destination_parent=snapshot_parent,
        )

        source_snapshot = snapshot_builder.build(
            authorization.repository_snapshot
        )

        assert (
            source_snapshot.repository_fingerprint
            == snapshot.fingerprint
        )

        assert source_snapshot.revision == snapshot.revision
        assert source_snapshot.tree == snapshot.tree

        materialized_test = (
            Path(source_snapshot.snapshot_directory)
            / TEST_PATH
        )

        assert materialized_test.read_text(
            encoding="utf-8"
        ) == committed_content

        assert (
            source_snapshot.manifest.repository_fingerprint
            == snapshot.fingerprint
        )

        assert journal.verify() is True

    # 9. Reopen SQLite and prove that approval consumption persists.
    with SQLiteAuditJournal(
        database_path,
        clock=lambda: NOW,
    ) as reopened_journal:
        reopened_service = make_execution_service(
            reopened_journal,
            approval_policy,
            verifier,
        )

        with pytest.raises(
            PermissionError,
            match="consumed",
        ):
            reopened_service.authorize(
                approval_record_id=record.record_id,
                manifest=manifest,
                repository_directory=root,
            )

        assert identity_provider.calls == 1
        assert reopened_journal.verify() is True


def test_knowledge_retrieval_flows_into_agent_plan(tmp_path):
    """Verify real knowledge retrieval influences deterministic QA planning."""

    # 1. Create a real knowledge document.
    knowledge_directory = tmp_path / "knowledge"
    knowledge_directory.mkdir()

    document_path = knowledge_directory / "authentication.md"

    document_content = (
        "# Authentication security requirements\n"
        "\n"
        "Authentication must reject invalid credentials.\n"
        "Authorization must prevent users from accessing "
        "resources without permission.\n"
    )

    document_path.write_text(
        document_content,
        encoding="utf-8",
    )

    # 2. Retrieve relevant knowledge through the real pipeline.
    search_result = search_knowledge(
        root_directory=knowledge_directory,
        file_paths=["authentication.md"],
        query="authentication security credentials authorization",
    )

    assert search_result.document_count == 1
    assert search_result.results

    retrieved = search_result.results[0]

    assert retrieved.chunk.source_path == "authentication.md"
    assert "authentication" in retrieved.chunk.content.casefold()

    # 3. Convert retrieved knowledge into real agent evidence.
    context = build_agent_context(
        objective="Review authentication and authorization security.",
        knowledge_results=(retrieved,),
    )

    assert len(context.evidence) == 1

    evidence = context.evidence[0]

    assert evidence.source_type == "knowledge"
    assert evidence.source_path == "authentication.md"
    assert evidence.evidence_id == (
        f"knowledge:{retrieved.chunk.chunk_id}"
    )

    # 4. Generate a plan using the real deterministic agent.
    plan = AIQAAgent().plan(context)

    assert len(plan.steps) == 1

    step = plan.steps[0]

    # 5. Verify actual evidence-driven classification.
    assert step.step_type == "manual_test"
    assert step.priority == "high"

    # 6. Verify that the recommendation retains its evidence reference.
    assert step.evidence_refs == (evidence.evidence_id,)

    assert "authentication.md" in step.title
    assert "knowledge evidence" in step.rationale