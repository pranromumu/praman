
"""Adversarial tests for PRAMAN approval policies."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from framework.approval.identity import AuthenticatedPrincipal
from framework.approval.models import (
    ApprovalDecision,
    ApprovalRecord,
    ApprovalRequest,
    fingerprint_agent_request,
    fingerprint_qa_plan,
)
from framework.approval.policies import ApprovalPolicy
from framework.agents.models import AgentEvidence, AgentRequest, QAPlan, QAPlanStep


NOW = datetime(2026, 12, 5, 7, 0, tzinfo=timezone.utc)


class FakeIdentityProvider:
    @property
    def provider_name(self):
        return "test-provider"

    def authenticate(self):
        return make_principal()


def make_principal(
    provider="test-provider",
    authenticated_at=None,
    expires_at=None,
):
    return AuthenticatedPrincipal(
        subject="user-123",
        provider=provider,
        assertion_id="assertion-001",
        authenticated_at=authenticated_at or NOW - timedelta(minutes=1),
        expires_at=expires_at or NOW + timedelta(minutes=10),
    )


def make_approval_request():
    evidence = AgentEvidence(
        evidence_id="repo-001",
        source_type="repository",
        source_path="tests/test_example.py",
        start_line=1,
        end_line=2,
        content="def test_example():\n    assert True\n",
    )
    request = AgentRequest(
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
        request_fingerprint=fingerprint_agent_request(request),
        plan_fingerprint=fingerprint_qa_plan(plan),
        repository_fingerprint="b" * 64,
        repository_revision="a" * 40,
        execution_manifest_fingerprint="c" * 64,
        policy_version="1.0",
        created_at=NOW - timedelta(minutes=2),
        expires_at=NOW + timedelta(minutes=13),
    )


def make_policy(**overrides):
    values = {
        "version": "1.0",
        "max_request_lifetime_seconds": 900,
        "allowed_identity_providers": ("test-provider",),
        "require_rejection_reason": True,
    }
    values.update(overrides)
    return ApprovalPolicy(**values)


def test_default_policy_denies_all_identity_providers():
    policy = ApprovalPolicy()

    with pytest.raises(PermissionError, match="No trusted identity"):
        policy.validate_principal(
            make_principal(),
            FakeIdentityProvider(),
            NOW,
        )


def test_policy_accepts_valid_request():
    make_policy().validate_request(make_approval_request(), NOW)


def test_policy_rejects_wrong_request_type():
    with pytest.raises(TypeError):
        make_policy().validate_request(object(), NOW)


def test_policy_rejects_wrong_policy_version():
    request = make_approval_request()
    policy = make_policy(version="2.0")

    with pytest.raises(PermissionError, match="version"):
        policy.validate_request(request, NOW)


def test_policy_rejects_expired_request():
    request = make_approval_request()
    request = ApprovalRequest(
        request_id=request.request_id,
        request_fingerprint=request.request_fingerprint,
        plan_fingerprint=request.plan_fingerprint,
        repository_fingerprint=request.repository_fingerprint,
        repository_revision=request.repository_revision,
        execution_manifest_fingerprint=request.execution_manifest_fingerprint,
        policy_version=request.policy_version,
        created_at=NOW - timedelta(minutes=20),
        expires_at=NOW,
    )

    with pytest.raises(PermissionError, match="expired"):
        make_policy().validate_request(request, NOW)


def test_policy_rejects_future_request_creation_time():
    request = make_approval_request()
    request = ApprovalRequest(
        request_id=request.request_id,
        request_fingerprint=request.request_fingerprint,
        plan_fingerprint=request.plan_fingerprint,
        repository_fingerprint=request.repository_fingerprint,
        repository_revision=request.repository_revision,
        execution_manifest_fingerprint=request.execution_manifest_fingerprint,
        policy_version=request.policy_version,
        created_at=NOW + timedelta(minutes=1),
        expires_at=NOW + timedelta(minutes=10),
    )

    with pytest.raises(PermissionError, match="future"):
        make_policy().validate_request(request, NOW)


def test_policy_rejects_excessive_request_lifetime():
    request = make_approval_request()
    policy = make_policy(max_request_lifetime_seconds=60)

    with pytest.raises(PermissionError, match="maximum"):
        policy.validate_request(request, NOW)


def test_policy_accepts_allowlisted_identity_provider():
    make_policy().validate_principal(
        make_principal(),
        FakeIdentityProvider(),
        NOW,
    )


def test_policy_rejects_unallowlisted_identity_provider():
    policy = make_policy(allowed_identity_providers=("other-provider",))

    with pytest.raises(PermissionError, match="not allowlisted"):
        policy.validate_principal(
            make_principal(),
            FakeIdentityProvider(),
            NOW,
        )


def test_policy_rejects_provider_principal_mismatch():
    with pytest.raises(PermissionError, match="does not match"):
        make_policy().validate_principal(
            make_principal(provider="other-provider"),
            FakeIdentityProvider(),
            NOW,
        )


def test_policy_rejects_expired_principal():
    principal = make_principal(
        expires_at=NOW - timedelta(seconds=1),
    )

    with pytest.raises(PermissionError, match="expired"):
        make_policy().validate_principal(
            principal,
            FakeIdentityProvider(),
            NOW,
        )


def test_policy_rejects_principal_not_yet_valid():
    principal = make_principal(
        authenticated_at=NOW + timedelta(minutes=1),
        expires_at=NOW + timedelta(minutes=10),
    )

    with pytest.raises(PermissionError, match="not yet valid"):
        make_policy().validate_principal(
            principal,
            FakeIdentityProvider(),
            NOW,
        )


def test_policy_rejects_wrong_principal_type():
    with pytest.raises(TypeError):
        make_policy().validate_principal(
            object(),
            FakeIdentityProvider(),
            NOW,
        )


def test_policy_rejects_wrong_provider_type():
    with pytest.raises(TypeError):
        make_policy().validate_principal(
            make_principal(),
            object(),
            NOW,
        )


def test_policy_accepts_approved_decision():
    request = make_approval_request()
    decision = ApprovalDecision("approved", NOW)

    make_policy().validate_decision(request, decision, NOW)


def test_policy_accepts_rejection_with_reason():
    request = make_approval_request()
    decision = ApprovalDecision(
        "rejected",
        NOW,
        reason="The proposed test scope is too broad.",
    )

    make_policy().validate_decision(request, decision, NOW)


def test_policy_rejects_rejection_without_required_reason():
    request = make_approval_request()
    decision = ApprovalDecision("rejected", NOW)

    with pytest.raises(PermissionError, match="reason is required"):
        make_policy().validate_decision(request, decision, NOW)


def test_policy_can_allow_rejection_without_reason():
    request = make_approval_request()
    decision = ApprovalDecision("rejected", NOW)

    policy = make_policy(require_rejection_reason=False)
    policy.validate_decision(request, decision, NOW)


def test_policy_rejects_decision_before_request_creation():
    request = make_approval_request()
    decision = ApprovalDecision(
        "approved",
        request.created_at - timedelta(seconds=1),
    )

    with pytest.raises(PermissionError, match="before"):
        make_policy().validate_decision(request, decision, NOW)


def test_policy_rejects_decision_after_request_expiration():
    request = make_approval_request()
    decision = ApprovalDecision(
        "approved",
        request.expires_at,
    )

    evaluation_time = request.expires_at + timedelta(seconds=1)

    with pytest.raises(PermissionError, match="expired"):
        make_policy().validate_decision(
            request,
            decision,
            evaluation_time,
        )


def test_policy_rejects_future_decision():
    request = make_approval_request()
    decision = ApprovalDecision(
        "approved",
        NOW + timedelta(minutes=1),
    )

    with pytest.raises(PermissionError, match="future"):
        make_policy().validate_decision(request, decision, NOW)


def test_policy_rejects_naive_current_time():
    with pytest.raises(ValueError, match="timezone-aware"):
        make_policy().validate_request(
            make_approval_request(),
            datetime(2026, 12, 5, 7, 0),
        )


def test_policy_validates_approval_record():
    request = make_approval_request()
    decision = ApprovalDecision("approved", NOW)
    record = ApprovalRecord(
        record_id=str(uuid4()),
        approval_request=request,
        decision=decision,
        approver_subject="user-123",
        identity_provider="test-provider",
    )

    make_policy().validate_record(record, NOW)



def test_policy_rejects_record_with_decision_after_expiration():
    request = make_approval_request()

    decision = ApprovalDecision(
        "approved",
        request.expires_at,
    )

    record = ApprovalRecord(
        record_id=str(uuid4()),
        approval_request=request,
        decision=decision,
        approver_subject="user-123",
        identity_provider="test-provider",
    )

    evaluation_time = request.expires_at + timedelta(seconds=1)

    with pytest.raises(PermissionError, match="expired"):
        make_policy().validate_record(
            record,
            evaluation_time,
        )

def test_policy_rejects_wrong_record_type():
    with pytest.raises(TypeError):
        make_policy().validate_record(object(), NOW)


def test_policy_accepts_valid_historical_record_after_expiration():
    request = make_approval_request()

    decision = ApprovalDecision(
        "approved",
        NOW,
    )

    record = ApprovalRecord(
        record_id=str(uuid4()),
        approval_request=request,
        decision=decision,
        approver_subject="user-123",
        identity_provider="test-provider",
    )

    historical_validation_time = (
        request.expires_at + timedelta(days=30)
    )

    make_policy().validate_record(
        record,
        historical_validation_time,
    )

def test_policy_rejects_mutated_request():
    request = make_approval_request()
    object.__setattr__(request, "request_fingerprint", "invalid")

    with pytest.raises(ValueError):
        make_policy().validate_request(request, NOW)


def test_policy_rejects_mutated_decision():
    request = make_approval_request()
    decision = ApprovalDecision("approved", NOW)

    object.__setattr__(decision, "decision", "pending")

    with pytest.raises(ValueError):
        make_policy().validate_decision(request, decision, NOW)


def test_policy_rejects_mutated_request_in_decision_validation():
    request = make_approval_request()
    decision = ApprovalDecision("approved", NOW)

    object.__setattr__(request, "policy_version", "")

    with pytest.raises(ValueError):
        make_policy().validate_decision(request, decision, NOW)


def test_policy_rejects_mutated_nested_record():
    request = make_approval_request()
    decision = ApprovalDecision("approved", NOW)

    record = ApprovalRecord(
        record_id=str(uuid4()),
        approval_request=request,
        decision=decision,
        approver_subject="user-123",
        identity_provider="test-provider",
    )

    object.__setattr__(record, "decision", object())

    with pytest.raises(TypeError):
        make_policy().validate_record(record, NOW)


def test_policy_rejects_mutated_execution_approval():
    request = make_approval_request()
    decision = ApprovalDecision("approved", NOW)

    record = ApprovalRecord(
        record_id=str(uuid4()),
        approval_request=request,
        decision=decision,
        approver_subject="user-123",
        identity_provider="test-provider",
    )

    object.__setattr__(record, "approver_subject", "")

    with pytest.raises(ValueError):
        make_policy().validate_execution_approval(record, NOW)


def test_policy_accepts_valid_execution_approval():
    request = make_approval_request()
    decision = ApprovalDecision("approved", NOW)

    record = ApprovalRecord(
        record_id=str(uuid4()),
        approval_request=request,
        decision=decision,
        approver_subject="user-123",
        identity_provider="test-provider",
    )

    make_policy().validate_execution_approval(record, NOW)


def test_policy_rejects_rejected_execution_approval():
    request = make_approval_request()
    decision = ApprovalDecision(
        "rejected",
        NOW,
        reason="The proposed test scope is too broad.",
    )

    record = ApprovalRecord(
        record_id=str(uuid4()),
        approval_request=request,
        decision=decision,
        approver_subject="user-123",
        identity_provider="test-provider",
    )

    with pytest.raises(
        PermissionError,
        match="Rejected approval records",
    ):
        make_policy().validate_execution_approval(record, NOW)


def test_policy_rejects_expired_execution_approval():
    request = make_approval_request()
    decision = ApprovalDecision("approved", NOW)

    record = ApprovalRecord(
        record_id=str(uuid4()),
        approval_request=request,
        decision=decision,
        approver_subject="user-123",
        identity_provider="test-provider",
    )

    evaluation_time = request.expires_at + timedelta(seconds=1)

    with pytest.raises(
        PermissionError,
        match="expired",
    ):
        make_policy().validate_execution_approval(
            record,
            evaluation_time,
        )