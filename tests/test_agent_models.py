
"""Tests for immutable and validated AI QA agent data contracts."""

from dataclasses import FrozenInstanceError

import pytest

from framework.agents.models import (
    MAX_EVIDENCE_CONTENT_BYTES,
    AgentEvidence,
    AgentRequest,
    QAPlan,
    QAPlanStep,
)


def make_evidence(
    evidence_id="knowledge:abc123",
    source_type="knowledge",
    source_path="docs/qa-strategy.md",
    start_line=1,
    end_line=5,
    content="Verify authentication behavior.",
):
    return AgentEvidence(
        evidence_id=evidence_id,
        source_type=source_type,
        source_path=source_path,
        start_line=start_line,
        end_line=end_line,
        content=content,
    )


def make_request(evidence=None):
    if evidence is None:
        evidence = (make_evidence(),)

    return AgentRequest(
        objective="Review authentication behavior.",
        evidence=evidence,
    )


def make_step(
    evidence_refs=("knowledge:abc123",),
    step_id="step-1",
):
    return QAPlanStep(
        step_id=step_id,
        step_type="manual_test",
        title="Verify authentication",
        description="Check valid and invalid login attempts.",
        rationale="Authentication behavior must be verified.",
        expected_result="Valid credentials authenticate successfully.",
        priority="high",
        evidence_refs=evidence_refs,
    )


def make_plan(steps=None):
    if steps is None:
        steps = (make_step(),)

    return QAPlan(
        summary="Verify authentication behavior.",
        steps=steps,
    )


class TestAgentEvidence:
    def test_accepts_valid_knowledge_evidence(self):
        evidence = make_evidence()

        assert evidence.source_type == "knowledge"
        assert evidence.source_path == "docs/qa-strategy.md"
        assert evidence.start_line == 1
        assert evidence.end_line == 5

    def test_accepts_valid_repository_evidence(self):
        evidence = make_evidence(
            evidence_id="repository:src-auth",
            source_type="repository",
            source_path="framework/auth.py",
        )

        assert evidence.source_type == "repository"

    @pytest.mark.parametrize(
        "evidence_id",
        [
            "",
            " ",
            "invalid identifier",
            "../outside",
            "a" * 129,
        ],
    )
    def test_rejects_invalid_evidence_id(self, evidence_id):
        with pytest.raises(ValueError):
            make_evidence(evidence_id=evidence_id)

    @pytest.mark.parametrize(
        "source_type",
        [
            "",
            "unknown",
            "test_report",
            None,
        ],
    )
    def test_rejects_unsupported_source_type(self, source_type):
        with pytest.raises(ValueError):
            make_evidence(source_type=source_type)

    @pytest.mark.parametrize(
        "source_path",
        [
            "",
            "../outside.py",
            "docs/../outside.py",
            "/absolute/path.py",
            "C:/outside.py",
            "docs\\outside.py",
            "docs/file.py:stream",
            "docs/\x00file.py",
        ],
    )
    def test_rejects_invalid_source_paths(self, source_path):
        with pytest.raises(ValueError):
            make_evidence(source_path=source_path)

    @pytest.mark.parametrize(
        ("start_line", "end_line"),
        [
            (0, 1),
            (-1, 1),
            (5, 4),
            (True, 1),
            (1, False),
            ("1", 2),
        ],
    )
    def test_rejects_invalid_line_ranges(self, start_line, end_line):
        with pytest.raises(ValueError):
            make_evidence(
                start_line=start_line,
                end_line=end_line,
            )

    def test_rejects_non_string_content(self):
        with pytest.raises(ValueError):
            make_evidence(content=None)

    def test_rejects_oversized_content(self):
        content = "x" * (MAX_EVIDENCE_CONTENT_BYTES + 1)

        with pytest.raises(ValueError):
            make_evidence(content=content)

    def test_rejects_invalid_unicode_content(self):
        with pytest.raises(ValueError):
            make_evidence(content="\ud800")

    def test_evidence_is_immutable(self):
        evidence = make_evidence()

        with pytest.raises(FrozenInstanceError):
            evidence.content = "Changed"


class TestAgentRequest:
    def test_accepts_valid_request(self):
        request = make_request()

        assert request.objective == "Review authentication behavior."
        assert len(request.evidence) == 1
        assert request.repository_revision is None

    def test_accepts_repository_revision_and_constraints(self):
        request = AgentRequest(
            objective="Review authentication.",
            evidence=(make_evidence(),),
            repository_revision="a" * 40,
            constraints=("Do not modify source files.",),
        )

        assert request.repository_revision == "a" * 40
        assert request.constraints == (
            "Do not modify source files.",
        )

    def test_rejects_empty_objective(self):
        with pytest.raises(ValueError):
            AgentRequest(
                objective=" ",
                evidence=(),
            )

    def test_rejects_oversized_objective(self):
        with pytest.raises(ValueError):
            AgentRequest(
                objective="x" * 2_001,
                evidence=(),
            )

    def test_rejects_non_tuple_evidence(self):
        with pytest.raises(ValueError):
            AgentRequest(
                objective="Review authentication.",
                evidence=[make_evidence()],
            )

    def test_rejects_non_evidence_items(self):
        with pytest.raises(ValueError):
            make_request(evidence=("not evidence",))

    def test_rejects_duplicate_evidence_ids(self):
        first = make_evidence()
        second = make_evidence(
            source_path="docs/other.md",
        )

        with pytest.raises(ValueError, match="Duplicate evidence ID"):
            make_request(evidence=(first, second))

    def test_rejects_too_many_evidence_items(self):
        evidence = tuple(
            make_evidence(
                evidence_id=f"evidence-{index}",
            )
            for index in range(51)
        )

        with pytest.raises(ValueError):
            make_request(evidence=evidence)


    def test_rejects_excessive_total_evidence_content(self):
        content = "x" * 15_000

        evidence = tuple(
            make_evidence(
                evidence_id=f"evidence-{index}",
                source_path=f"docs/file-{index}.md",
                content=content,
            )
            for index in range(9)
        )

        with pytest.raises(ValueError, match="Total evidence"):
            make_request(evidence=evidence)

    def test_rejects_invalid_repository_revision(self):
        with pytest.raises(ValueError):
            AgentRequest(
                objective="Review authentication.",
                evidence=(),
                repository_revision=" ",
            )

    def test_rejects_non_tuple_constraints(self):
        with pytest.raises(ValueError):
            AgentRequest(
                objective="Review authentication.",
                evidence=(),
                constraints=["Do not execute commands."],
            )

    def test_rejects_too_many_constraints(self):
        with pytest.raises(ValueError):
            AgentRequest(
                objective="Review authentication.",
                evidence=(),
                constraints=tuple(
                    f"Constraint {index}"
                    for index in range(21)
                ),
            )

    def test_rejects_empty_constraint(self):
        with pytest.raises(ValueError):
            AgentRequest(
                objective="Review authentication.",
                evidence=(),
                constraints=("",),
            )

    def test_request_is_immutable(self):
        request = make_request()

        with pytest.raises(FrozenInstanceError):
            request.objective = "Changed"

    def test_rejects_agent_evidence_subclass(self):
        class DerivedAgentEvidence(AgentEvidence):
            pass

        evidence = DerivedAgentEvidence(
            evidence_id="knowledge:abc123",
            source_type="knowledge",
            source_path="docs/qa-strategy.md",
            start_line=1,
            end_line=5,
            content="Verify authentication behavior.",
        )

        with pytest.raises(
            ValueError,
            match="exact AgentEvidence instance",
        ):
            make_request(evidence=(evidence,))

class TestQAPlanStep:
    def test_accepts_valid_step(self):
        step = make_step()

        assert step.step_id == "step-1"
        assert step.step_type == "manual_test"
        assert step.priority == "high"
        assert step.evidence_refs == ("knowledge:abc123",)

    @pytest.mark.parametrize(
        "step_id",
        [
            "",
            "1",
            "step-0",
            "step-01",
            "step-one",
            "step-1 extra",
        ],
    )
    def test_rejects_invalid_step_id(self, step_id):
        with pytest.raises(ValueError):
            make_step(step_id=step_id)

    @pytest.mark.parametrize(
        "step_type",
        [
            "",
            "shell_command",
            "source_modification",
            "arbitrary_execution",
        ],
    )
    def test_rejects_unsupported_step_type(self, step_type):
        step = make_step()

        with pytest.raises(ValueError):
            QAPlanStep(
                step_id=step.step_id,
                step_type=step_type,
                title=step.title,
                description=step.description,
                rationale=step.rationale,
                expected_result=step.expected_result,
                priority=step.priority,
                evidence_refs=step.evidence_refs,
            )

    @pytest.mark.parametrize(
        "priority",
        [
            "",
            "critical",
            "urgent",
            "unknown",
        ],
    )
    def test_rejects_unsupported_priority(self, priority):
        step = make_step()

        with pytest.raises(ValueError):
            QAPlanStep(
                step_id=step.step_id,
                step_type=step.step_type,
                title=step.title,
                description=step.description,
                rationale=step.rationale,
                expected_result=step.expected_result,
                priority=priority,
                evidence_refs=step.evidence_refs,
            )

    def test_rejects_empty_evidence_references(self):
        with pytest.raises(ValueError):
            make_step(evidence_refs=())

    def test_rejects_duplicate_evidence_references(self):
        with pytest.raises(ValueError):
            make_step(
                evidence_refs=(
                    "knowledge:abc123",
                    "knowledge:abc123",
                )
            )

    def test_rejects_invalid_evidence_reference(self):
        with pytest.raises(ValueError):
            make_step(evidence_refs=("invalid reference",))

    def test_rejects_non_tuple_evidence_references(self):
        with pytest.raises(ValueError):
            make_step(evidence_refs=["knowledge:abc123"])

    def test_step_is_immutable(self):
        step = make_step()

        with pytest.raises(FrozenInstanceError):
            step.title = "Changed"
    def test_rejects_qa_plan_step_subclass(self):
        class DerivedQAPlanStep(QAPlanStep):
            pass

        step = DerivedQAPlanStep(
            step_id="step-1",
            step_type="manual_test",
            title="Verify authentication",
            description="Check valid and invalid login attempts.",
            rationale="Authentication behavior must be verified.",
            expected_result="Valid credentials authenticate successfully.",
            priority="high",
            evidence_refs=("knowledge:abc123",),
        )

        with pytest.raises(
            ValueError,
            match="exact QAPlanStep instance",
        ):
            make_plan(steps=(step,))


class TestQAPlan:
    def test_accepts_valid_plan(self):
        plan = make_plan()

        assert len(plan.steps) == 1
        assert plan.limitations == ()

    def test_accepts_plan_with_limitations(self):
        plan = QAPlan(
            summary="Review authentication.",
            steps=(make_step(),),
            limitations=("No live environment was supplied.",),
        )

        assert len(plan.limitations) == 1

    def test_rejects_empty_summary(self):
        with pytest.raises(ValueError):
            QAPlan(summary=" ", steps=())

    def test_rejects_non_tuple_steps(self):
        with pytest.raises(ValueError):
            QAPlan(
                summary="Review authentication.",
                steps=[make_step()],
            )

    def test_rejects_non_step_items(self):
        with pytest.raises(ValueError):
            QAPlan(
                summary="Review authentication.",
                steps=("not a step",),
            )

    def test_rejects_duplicate_step_ids(self):
        with pytest.raises(ValueError, match="Duplicate plan step ID"):
            make_plan(
                steps=(
                    make_step(step_id="step-1"),
                    make_step(step_id="step-1"),
                )
            )

    def test_rejects_too_many_steps(self):
        steps = tuple(
            make_step(
                step_id=f"step-{index}",
            )
            for index in range(1, 22)
        )

        with pytest.raises(ValueError):
            make_plan(steps=steps)

    def test_rejects_non_tuple_limitations(self):
        with pytest.raises(ValueError):
            QAPlan(
                summary="Review authentication.",
                steps=(),
                limitations=["No environment supplied."],
            )

    def test_rejects_empty_limitation(self):
        with pytest.raises(ValueError):
            QAPlan(
                summary="Review authentication.",
                steps=(),
                limitations=("",),
            )

    def test_plan_is_immutable(self):
        plan = make_plan()

        with pytest.raises(FrozenInstanceError):
            plan.summary = "Changed"

    def test_accepts_plan_referencing_supplied_evidence(self):
        request = make_request()
        plan = make_plan()

        plan.validate_against(request)

    def test_rejects_plan_referencing_unknown_evidence(self):
        request = make_request()

        plan = make_plan(
            steps=(
                make_step(
                    evidence_refs=("knowledge:not-supplied",),
                ),
            )
        )

        with pytest.raises(ValueError, match="not supplied"):
            plan.validate_against(request)

    def test_rejects_non_request_validation_argument(self):
        plan = make_plan()

        with pytest.raises(TypeError):
            plan.validate_against("not a request")

    def test_accepts_empty_plan_without_steps(self):
        plan = QAPlan(
            summary="Insufficient evidence to propose QA activities.",
            steps=(),
            limitations=("No relevant evidence was supplied.",),
        )

        plan.validate_against(make_request())

    def test_rejects_agent_request_subclass_during_validation(self):
        class DerivedAgentRequest(AgentRequest):
            pass

        request = DerivedAgentRequest(
            objective="Review authentication behavior.",
            evidence=(make_evidence(),),
        )

        plan = make_plan()

        with pytest.raises(
            TypeError,
            match="exact AgentRequest instance",
        ):
            plan.validate_against(request)