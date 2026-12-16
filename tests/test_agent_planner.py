
"""Tests for the deterministic PRAMAN AI QA planner."""

from dataclasses import FrozenInstanceError

import pytest

from framework.agents.context import AgentContext
from framework.agents.models import AgentEvidence, MAX_PLAN_STEPS
from framework.agents.planner import create_qa_plan


def make_evidence(
    evidence_id="repository:example",
    source_type="repository",
    source_path="src/example.py",
    content="def example():\n    return True",
    start_line=1,
    end_line=2,
):
    """Create a valid evidence item for planner tests."""

    return AgentEvidence(
        evidence_id=evidence_id,
        source_type=source_type,
        source_path=source_path,
        start_line=start_line,
        end_line=end_line,
        content=content,
    )


def make_context(
    evidence=None,
    objective="Verify the example behaviour.",
):
    """Create a valid agent context."""

    if evidence is None:
        evidence = (make_evidence(),)

    return AgentContext(
        objective=objective,
        evidence=tuple(evidence),
    )


def test_create_qa_plan_returns_valid_plan():
    context = make_context()

    plan = create_qa_plan(context)

    assert plan.summary
    assert len(plan.steps) == 1
    assert plan.steps[0].step_id == "step-1"
    assert plan.steps[0].step_type == "inspection"
    assert plan.steps[0].priority == "high"
    assert plan.limitations


def test_every_plan_step_references_existing_evidence():
    evidence = (
        make_evidence(
            evidence_id="repository:source",
            source_path="src/service.py",
        ),
        make_evidence(
            evidence_id="knowledge:security",
            source_type="knowledge",
            source_path="docs/security.md",
            content="Authentication and authorization requirements.",
        ),
    )

    context = make_context(evidence=evidence)
    plan = create_qa_plan(context)

    available_ids = {item.evidence_id for item in context.evidence}

    for step in plan.steps:
        assert step.evidence_refs
        assert set(step.evidence_refs).issubset(available_ids)


@pytest.mark.parametrize(
    ("evidence", "expected_type", "expected_priority"),
    [
        (
            make_evidence(source_path="tests/test_login.py"),
            "inspection",
            "high",
        ),
        (
            make_evidence(
                source_path="src/service.py",
                content="def authenticate():\n    pass",
            ),
            "inspection",
            "high",
        ),
        (
            make_evidence(
                evidence_id="knowledge:security",
                source_type="knowledge",
                source_path="docs/security.md",
                content="Authentication and authorization controls.",
            ),
            "manual_test",
            "high",
        ),
        (
            make_evidence(
                evidence_id="knowledge:regression",
                source_type="knowledge",
                source_path="docs/compatibility.md",
                content="Check backward compatibility.",
            ),
            "regression_test",
            "medium",
        ),
        (
            make_evidence(
                evidence_id="knowledge:general",
                source_type="knowledge",
                source_path="docs/general.md",
                content="General application behaviour.",
            ),
            "manual_test",
            "medium",
        ),
    ],
)
def test_planner_classifies_evidence(
    evidence,
    expected_type,
    expected_priority,
):
    plan = create_qa_plan(make_context(evidence=(evidence,)))

    assert plan.steps[0].step_type == expected_type
    assert plan.steps[0].priority == expected_priority


def test_planner_handles_maximum_objective_length():
    objective = "A" * 2_000
    context = make_context(objective=objective)

    plan = create_qa_plan(context)

    assert len(plan.summary) <= 2_000
    assert len(plan.steps) == 1


def test_planner_handles_long_source_paths():
    long_path = ("a" * 300) + "/example.py"

    evidence = make_evidence(
        source_path=long_path,
    )

    plan = create_qa_plan(make_context(evidence=(evidence,)))

    assert len(plan.steps) == 1
    assert len(plan.steps[0].title) <= 160
    assert len(plan.steps[0].rationale) <= 1_000
    assert plan.steps[0].evidence_refs == (evidence.evidence_id,)


def test_planner_respects_maximum_plan_step_count():
    evidence = tuple(
        make_evidence(
            evidence_id=f"repository:file-{index}",
            source_path=f"src/module_{index}.py",
        )
        for index in range(1, 51)
    )

    plan = create_qa_plan(make_context(evidence=evidence))

    assert MAX_PLAN_STEPS == 20
    assert len(plan.steps) == MAX_PLAN_STEPS
    assert plan.steps[0].step_id == "step-1"
    assert plan.steps[-1].step_id == "step-20"
    assert any(
        "maximum supported number" in limitation
        for limitation in plan.limitations
    )


def test_planner_rejects_invalid_context_type():
    with pytest.raises(TypeError, match="AgentContext"):
        create_qa_plan("not an agent context")


def test_planner_rejects_context_without_evidence():
    context = make_context(evidence=())

    with pytest.raises(ValueError, match="at least one evidence"):
        create_qa_plan(context)


def test_plan_and_steps_are_immutable():
    plan = create_qa_plan(make_context())

    with pytest.raises(FrozenInstanceError):
        plan.summary = "Changed summary"

    with pytest.raises(FrozenInstanceError):
        plan.steps[0].title = "Changed title"


def test_planning_does_not_modify_source_files(tmp_path):
    source_file = tmp_path / "example.py"
    original_content = "def example():\n    return True\n"
    source_file.write_text(original_content, encoding="utf-8")

    evidence = make_evidence(
        source_path="src/example.py",
        content=original_content,
    )

    plan = create_qa_plan(make_context(evidence=(evidence,)))

    assert plan.steps
    assert source_file.read_text(encoding="utf-8") == original_content
