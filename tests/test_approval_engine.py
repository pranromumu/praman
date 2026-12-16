
"""Adversarial tests for PRAMAN human approval engine."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from framework.agents.models import (
    AgentEvidence,
    AgentRequest,
    QAPlan,
    QAPlanStep,
)
from framework.approval.engine import ApprovalEngine
from framework.approval.identity import AuthenticatedPrincipal
from framework.approval.models import (
    ApprovalDecision,
    ApprovalRequest,
    fingerprint_agent_request,
    fingerprint_qa_plan,
)
from framework.approval.policies import ApprovalPolicy


NOW = datetime(2026, 12, 5, 7, 0, tzinfo=timezone.utc)


class FakeIdentityProvider:
    def __init__(self, principal=None, error=None):
        self._principal = (
            principal if principal is not None else make_principal()
        )
        self._error = error
        self.calls = 0

    @property
    def provider_name(self):
        return "test-provider"

    def authenticate(self):
        self.calls += 1

        if self._error is not None:
            raise self._error

        return self._principal


def make_principal(
    provider="test-provider",
    authenticated_at=None,
    expires_at=None,
):
    return AuthenticatedPrincipal(
        subject="user-123",
        provider=provider,
        assertion_id="assertion-001",
        authenticated_at=(
            authenticated_at
            if authenticated_at is not None
            else NOW - timedelta(minutes=1)
        ),
        expires_at=(
            expires_at
            if expires_at is not None
            else NOW + timedelta(minutes=10)
        ),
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


def make_policy(**overrides):
    values = {
        "version": "1.0",
        "max_request_lifetime_seconds": 900,
        "allowed_identity_providers": ("test-provider",),
        "require_rejection_reason": True,
    }
    values.update(overrides)
    return ApprovalPolicy(**values)


def make_engine(provider=None, policy=None, clock=None):
    return ApprovalEngine(
        policy=policy if policy is not None else make_policy(),
        identity_provider=(
            provider if provider is not None else FakeIdentityProvider()
        ),
        clock=clock if clock is not None else lambda: NOW,
    )


def test_engine_creates_approved_record():
    provider = FakeIdentityProvider()
    engine = make_engine(provider)

    record = engine.submit_decision(
        make_request(),
        "approved",
    )

    assert record.decision.decision == "approved"
    assert record.decision.decided_at == NOW
    assert record.approver_subject == "user-123"
    assert record.identity_provider == "test-provider"
    assert isinstance(record.decision, ApprovalDecision)
    assert provider.calls == 1


def test_engine_creates_rejected_record_with_reason():
    engine = make_engine()

    record = engine.submit_decision(
        make_request(),
        "rejected",
        "The test scope is too broad.",
    )

    assert record.decision.decision == "rejected"
    assert record.decision.reason == "The test scope is too broad."
    assert record.decision.decided_at == NOW


def test_engine_rejects_wrong_request_type():
    provider = FakeIdentityProvider()
    engine = make_engine(provider)

    with pytest.raises(TypeError, match="ApprovalRequest"):
        engine.submit_decision(object(), "approved")

    assert provider.calls == 0


def test_engine_rejects_wrong_decision_type():
    provider = FakeIdentityProvider()
    engine = make_engine(provider)

    with pytest.raises(TypeError, match="decision must be a string"):
        engine.submit_decision(make_request(), object())

    assert provider.calls == 0


def test_engine_rejects_wrong_reason_type():
    provider = FakeIdentityProvider()
    engine = make_engine(provider)

    with pytest.raises(TypeError, match="reason must be a string"):
        engine.submit_decision(make_request(), "rejected", object())

    assert provider.calls == 0


def test_engine_does_not_authenticate_expired_request():
    provider = FakeIdentityProvider()
    engine = make_engine(provider)
    request = make_request()

    expired_request = ApprovalRequest(
        request_id=request.request_id,
        request_fingerprint=request.request_fingerprint,
        plan_fingerprint=request.plan_fingerprint,
        repository_fingerprint=request.repository_fingerprint,
        repository_revision=request.repository_revision,
        execution_manifest_fingerprint=(
            request.execution_manifest_fingerprint
        ),
        policy_version=request.policy_version,
        created_at=request.created_at,
        expires_at=NOW - timedelta(seconds=1),
    )

    with pytest.raises(PermissionError, match="expired"):
        engine.submit_decision(expired_request, "approved")

    assert provider.calls == 0


def test_engine_rechecks_request_after_authentication():
    provider = FakeIdentityProvider()

    clock_values = iter(
        [
            NOW,
            NOW + timedelta(minutes=14),
        ]
    )

    engine = make_engine(
        provider,
        clock=lambda: next(clock_values),
    )

    with pytest.raises(PermissionError, match="expired"):
        engine.submit_decision(make_request(), "approved")

    assert provider.calls == 1


def test_engine_propagates_authentication_failure():
    provider = FakeIdentityProvider(
        error=PermissionError("Authentication denied.")
    )
    engine = make_engine(provider)

    with pytest.raises(PermissionError, match="Authentication denied"):
        engine.submit_decision(make_request(), "approved")

    assert provider.calls == 1


def test_engine_rejects_provider_returning_wrong_type():
    provider = FakeIdentityProvider(principal=object())
    engine = make_engine(provider)

    with pytest.raises(TypeError, match="AuthenticatedPrincipal"):
        engine.submit_decision(make_request(), "approved")


def test_engine_rejects_expired_identity():
    provider = FakeIdentityProvider(
        principal=make_principal(
            expires_at=NOW - timedelta(seconds=1),
        )
    )
    engine = make_engine(provider)

    with pytest.raises(PermissionError, match="expired"):
        engine.submit_decision(make_request(), "approved")


def test_engine_rejects_identity_not_yet_valid():
    provider = FakeIdentityProvider(
        principal=make_principal(
            authenticated_at=NOW + timedelta(minutes=1),
            expires_at=NOW + timedelta(minutes=10),
        )
    )
    engine = make_engine(provider)

    with pytest.raises(PermissionError, match="not yet valid"):
        engine.submit_decision(make_request(), "approved")


def test_engine_rejects_untrusted_identity_provider():
    policy = make_policy(allowed_identity_providers=())
    provider = FakeIdentityProvider()
    engine = make_engine(provider, policy)

    with pytest.raises(PermissionError, match="No trusted identity"):
        engine.submit_decision(make_request(), "approved")


def test_engine_rejects_provider_principal_mismatch():
    provider = FakeIdentityProvider(
        principal=make_principal(provider="other-provider")
    )
    engine = make_engine(provider)

    with pytest.raises(PermissionError, match="does not match"):
        engine.submit_decision(make_request(), "approved")


def test_engine_rejects_rejection_without_reason():
    engine = make_engine()

    with pytest.raises(PermissionError, match="reason is required"):
        engine.submit_decision(make_request(), "rejected")


def test_engine_rejects_invalid_decision_value():
    engine = make_engine()

    with pytest.raises(ValueError):
        engine.submit_decision(make_request(), "maybe")


def test_engine_does_not_accept_caller_supplied_principal():
    engine = make_engine()

    with pytest.raises(TypeError):
        engine.submit_decision(
            make_request(),
            "approved",
            "",
            make_principal(),
        )


def test_engine_does_not_accept_caller_supplied_timestamp():
    engine = make_engine()

    with pytest.raises(TypeError, match="reason must be a string"):
        engine.submit_decision(
            make_request(),
            "approved",
            NOW - timedelta(days=30),
        )


def test_engine_rejects_naive_clock_time():
    provider = FakeIdentityProvider()
    engine = make_engine(
        provider,
        clock=lambda: datetime(2026, 12, 5, 7, 0),
    )

    with pytest.raises(ValueError, match="timezone-aware"):
        engine.submit_decision(make_request(), "approved")

    assert provider.calls == 0


def test_engine_rejects_non_callable_clock():
    with pytest.raises(TypeError, match="clock must be callable"):
        ApprovalEngine(
            policy=make_policy(),
            identity_provider=FakeIdentityProvider(),
            clock=NOW,
        )


def test_engine_rejects_invalid_policy_type():
    with pytest.raises(TypeError, match="ApprovalPolicy"):
        ApprovalEngine(
            policy=object(),
            identity_provider=FakeIdentityProvider(),
        )


def test_engine_rejects_invalid_identity_provider():
    with pytest.raises(TypeError, match="IdentityProvider"):
        ApprovalEngine(
            policy=make_policy(),
            identity_provider=object(),
        )

def test_engine_rejects_mutated_request_before_authentication():
    provider = FakeIdentityProvider()
    engine = make_engine(provider)
    request = make_request()

    object.__setattr__(request, "request_fingerprint", "")

    with pytest.raises((TypeError, ValueError)):
        engine.submit_decision(request, "approved")

    assert provider.calls == 0