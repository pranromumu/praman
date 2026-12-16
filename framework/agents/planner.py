
"""Deterministic, evidence-driven QA planning for the PRAMAN AI QA Agent.

The planner produces recommendations only. It never executes tests,
modifies source files, invokes shell commands, or contacts providers.
"""

from framework.agents.context import AgentContext
from framework.agents.models import (
    AgentRequest,
    MAX_PLAN_LIMITATIONS,
    MAX_PLAN_STEPS,
    QAPlan,
    QAPlanStep,
)


def _validate_context(context: AgentContext) -> None:
    """Validate the planner input."""

    if type(context) is not AgentContext:
        raise TypeError("context must be an exact AgentContext instance.")

    if not context.evidence:
        raise ValueError(
            "QA planning requires at least one evidence item."
        )


def _classify_evidence(evidence) -> tuple[str, str]:
    """Return a recommended step type and priority."""

    content = evidence.content.casefold()
    path = evidence.source_path.casefold()

    if evidence.source_type == "repository":
        if path.startswith("tests/") or "/tests/" in path:
            return "inspection", "high"

        if any(
            marker in content
            for marker in (
                "def ",
                "class ",
                "async def ",
                "pytest",
                "playwright",
            )
        ):
            return "inspection", "high"

        return "manual_test", "medium"

    if any(
        marker in content
        for marker in (
            "security",
            "authentication",
            "authorization",
            "credential",
            "permission",
        )
    ):
        return "manual_test", "high"

    if any(
        marker in content
        for marker in (
            "regression",
            "backward compatibility",
            "existing behavior",
        )
    ):
        return "regression_test", "medium"

    return "manual_test", "medium"


def create_qa_plan(context: AgentContext) -> QAPlan:
    """Create a deterministic QA plan from validated evidence.

    Each generated step references the evidence item that supports it.

    This is a recommendation engine, not a test executor. Its output
    must be reviewed and approved before any consequential action.
    """

    _validate_context(context)

    steps = []

    for index, evidence in enumerate(context.evidence, start=1):
        if len(steps) >= MAX_PLAN_STEPS:
            break

        step_type, priority = _classify_evidence(evidence)

        title = f"Review {evidence.source_path}"[:160]

        description = (
            "Review the supplied evidence and determine whether "
            "the described behavior is correctly covered."
        )

        rationale = (
            f"This recommendation is based on "
            f"{evidence.source_type} evidence from "
            f"{evidence.source_path}, lines "
            f"{evidence.start_line}-{evidence.end_line}."
        )[:1_000]

        expected_result = (
            "The reviewer confirms the relevant behavior, identifies "
            "any missing coverage, and records supporting observations."
        )

        steps.append(
            QAPlanStep(
                step_id=f"step-{index}",
                step_type=step_type,
                title=title,
                description=description,
                rationale=rationale,
                expected_result=expected_result,
                priority=priority,
                evidence_refs=(evidence.evidence_id,),
            )
        )

    summary = (
        f"Generated {len(steps)} QA recommendation(s) "
        f"for the objective: {context.objective}"
    )[:2_000]

    limitations = [
        "The plan is generated using deterministic rules, not an AI model.",
        "Recommendations are based only on supplied evidence.",
        "No tests are executed and no source files are modified.",
        "A human reviewer must validate recommendations before execution.",
    ]

    if len(context.evidence) > MAX_PLAN_STEPS:
        limitations.append(
            "The plan was limited to the maximum supported number of steps."
        )

    limitations = limitations[:MAX_PLAN_LIMITATIONS]

    plan = QAPlan(
        summary=summary,
        steps=tuple(steps),
        limitations=tuple(limitations),
    )

    request = AgentRequest(
        objective=context.objective,
        evidence=context.evidence,
        repository_revision=context.repository_revision,
    )

    plan.validate_against(request)

    return plan
