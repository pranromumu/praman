
"""Tests for PRAMAN Phase 6.4 approval contracts."""

from dataclasses import FrozenInstanceError, replace
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from framework.agents.models import (
    AgentEvidence,
    AgentRequest,
    QAPlan,
    QAPlanStep,
)
from framework.approval.models import (
    ApprovalDecision,
    ApprovalRecord,
    ApprovalRequest,
    fingerprint_agent_request,
    fingerprint_qa_plan,
)


NOW = datetime(2026, 12, 5, 7, 0, tzinfo=timezone.utc)


def make_request():
    evidence = AgentEvidence(
        evidence_id="repo-001",
        source_type="repository",
        source_path="tests/test_example.py",
        start_line=1,
        end_line=3,
        content="def test_example():\n    assert True\n",
    )

    return AgentRequest(
        objective="Verify example behavior",
        evidence=(evidence,),
        repository_revision="a" * 40,
        constraints=("Do not modify source files.",),
    )


def make_plan():
    step = QAPlanStep(
        step_id="step-1",
        step_type="automated_test",
        title="Run example test",
        description="Verify the example test behavior.",
        rationale="The supplied evidence identifies the test.",
        expected_result="The test passes.",
        priority="high",
        evidence_refs=("repo-001",),
    )

    return QAPlan(
        summary="Verify example behavior.",
        steps=(step,),
        limitations=("Local test execution only.",),
    )


def make_approval_request():
    return ApprovalRequest(
        request_id=str(uuid4()),
        request_fingerprint=fingerprint_agent_request(make_request()),
        plan_fingerprint=fingerprint_qa_plan(make_plan()),
        repository_fingerprint="b" * 64,
        repository_revision="a" * 40,
        execution_manifest_fingerprint="c" * 64,
        policy_version="1.0",
        created_at=NOW,
        expires_at=NOW + timedelta(minutes=15),
    )


def test_request_fingerprint_is_deterministic():
    first = make_request()
    second = make_request()

    assert fingerprint_agent_request(first) == fingerprint_agent_request(second)


def test_request_fingerprint_changes_when_objective_changes():
    original = make_request()
    modified = replace(original, objective="Different objective")

    assert fingerprint_agent_request(original) != fingerprint_agent_request(modified)


def test_request_fingerprint_changes_when_evidence_changes():
    original = make_request()
    evidence = replace(
        original.evidence[0],
        content="def test_example():\n    assert False\n",
    )
    modified = replace(original, evidence=(evidence,))

    assert fingerprint_agent_request(original) != fingerprint_agent_request(modified)


def test_request_fingerprint_rejects_wrong_type():
    with pytest.raises(TypeError):
        fingerprint_agent_request(object())


def test_plan_fingerprint_is_deterministic():
    assert fingerprint_qa_plan(make_plan()) == fingerprint_qa_plan(make_plan())


def test_plan_fingerprint_changes_when_step_changes():
    original = make_plan()
    changed_step = replace(original.steps[0], title="Different test")
    modified = replace(original, steps=(changed_step,))

    assert fingerprint_qa_plan(original) != fingerprint_qa_plan(modified)


def test_plan_fingerprint_rejects_wrong_type():
    with pytest.raises(TypeError):
        fingerprint_qa_plan(object())


def test_approval_request_accepts_valid_values():
    approval = make_approval_request()

    assert approval.repository_revision == "a" * 40
    assert approval.policy_version == "1.0"


@pytest.mark.parametrize(
    "field,value",
    [
        ("request_fingerprint", "invalid"),
        ("plan_fingerprint", "G" * 64),
        ("repository_fingerprint", "short"),
        ("execution_manifest_fingerprint", "x" * 64),
        ("repository_revision", "not-a-commit"),
    ],
)
def test_approval_request_rejects_invalid_fingerprints_and_revision(field, value):
    approval = make_approval_request()

    with pytest.raises(ValueError):
        replace(approval, **{field: value})


def test_approval_request_rejects_naive_datetime():
    with pytest.raises(ValueError, match="timezone-aware"):
        replace(make_approval_request(), created_at=datetime(2026, 12, 5, 7, 0))


def test_approval_request_rejects_non_utc_datetime():
    other_timezone = timezone(timedelta(hours=8))
    with pytest.raises(ValueError, match="UTC"):
        replace(
            make_approval_request(),
            created_at=NOW.astimezone(other_timezone),
        )


def test_approval_request_rejects_expiration_before_creation():
    with pytest.raises(ValueError, match="later"):
        replace(
            make_approval_request(),
            expires_at=NOW,
        )


@pytest.mark.parametrize("decision", ["pending", "cancelled", "", "APPROVED"])
def test_approval_decision_rejects_invalid_decision(decision):
    with pytest.raises(ValueError):
        ApprovalDecision(decision=decision, decided_at=NOW)


@pytest.mark.parametrize("decision", ["approved", "rejected"])
def test_approval_decision_accepts_valid_decision(decision):
    result = ApprovalDecision(decision=decision, decided_at=NOW)

    assert result.decision == decision


def test_approval_decision_rejects_naive_datetime():
    with pytest.raises(ValueError, match="timezone-aware"):
        ApprovalDecision(
            decision="approved",
            decided_at=datetime(2026, 12, 5, 7, 0),
        )


def test_approval_record_accepts_valid_values():
    request = make_approval_request()
    decision = ApprovalDecision(decision="approved", decided_at=NOW)

    record = ApprovalRecord(
        record_id=str(uuid4()),
        approval_request=request,
        decision=decision,
        approver_subject="user-123",
        identity_provider="trusted-provider",
    )

    assert record.decision.decision == "approved"


def test_approval_record_is_immutable():
    record = ApprovalRecord(
        record_id=str(uuid4()),
        approval_request=make_approval_request(),
        decision=ApprovalDecision(decision="rejected", decided_at=NOW),
        approver_subject="user-123",
        identity_provider="trusted-provider",
    )

    with pytest.raises(FrozenInstanceError):
        record.approver_subject = "different-user"


def test_approval_record_rejects_untrusted_object_types():
    with pytest.raises(TypeError):
        ApprovalRecord(
            record_id=str(uuid4()),
            approval_request=object(),
            decision=ApprovalDecision(decision="approved", decided_at=NOW),
            approver_subject="user-123",
            identity_provider="trusted-provider",
        )

def test_request_fingerprint_rejects_mutated_evidence_collection():
    request = make_request()
    object.__setattr__(request, "evidence", list(request.evidence))

    with pytest.raises(ValueError, match="tuple"):
        fingerprint_agent_request(request)


def test_request_fingerprint_rejects_mutated_constraints_collection():
    request = make_request()
    object.__setattr__(request, "constraints", list(request.constraints))

    with pytest.raises(ValueError, match="tuple"):
        fingerprint_agent_request(request)


def test_request_fingerprint_rejects_mutated_nested_evidence():
    request = make_request()
    object.__setattr__(request.evidence[0], "content", None)

    with pytest.raises(ValueError, match="Evidence content must be a string"):
        fingerprint_agent_request(request)


def test_plan_fingerprint_rejects_mutated_steps_collection():
    plan = make_plan()
    object.__setattr__(plan, "steps", list(plan.steps))

    with pytest.raises(ValueError, match="tuple"):
        fingerprint_qa_plan(plan)


def test_plan_fingerprint_rejects_mutated_evidence_references():
    plan = make_plan()
    object.__setattr__(plan.steps[0], "evidence_refs", ["repo-001"])

    with pytest.raises(ValueError, match="tuple"):
        fingerprint_qa_plan(plan)


def test_plan_fingerprint_rejects_mutated_nested_step():
    plan = make_plan()
    object.__setattr__(plan.steps[0], "title", "")

    with pytest.raises(ValueError):
        fingerprint_qa_plan(plan)