
"""Tests for PRAMAN AI QA Agent orchestration."""

from unittest.mock import patch

import pytest

from framework.agents.agent import AIQAAgent
from framework.agents.context import AgentContext
from framework.agents.models import AgentEvidence, QAPlan
from framework.agents.policies import AgentPolicy
from framework.agents.provider import AgentPlanningProvider


def make_evidence(
    evidence_id="repository:example",
    source_type="repository",
    source_path="src/example.py",
    content="def example():\n    return True",
):
    """Create valid evidence for agent tests."""

    return AgentEvidence(
        evidence_id=evidence_id,
        source_type=source_type,
        source_path=source_path,
        start_line=1,
        end_line=2,
        content=content,
    )


def make_context(
    evidence=None,
    objective="Verify example behaviour.",
    repository_revision=None,
):
    """Create a valid agent context."""

    if evidence is None:
        evidence = (make_evidence(),)

    return AgentContext(
        objective=objective,
        evidence=tuple(evidence),
        repository_revision=repository_revision,
    )


def test_agent_generates_qa_plan():
    agent = AIQAAgent()
    context = make_context()

    plan = agent.plan(context)

    assert isinstance(plan, QAPlan)
    assert plan.summary
    assert plan.steps
    assert plan.steps[0].evidence_refs == ("repository:example",)


def test_agent_preserves_repository_revision():
    agent = AIQAAgent()
    context = make_context(repository_revision="revision-abc123")

    plan = agent.plan(context)

    assert isinstance(plan, QAPlan)
    assert plan.steps


def test_agent_supports_multiple_evidence_items():
    evidence = (
        make_evidence(
            evidence_id="repository:source",
            source_path="src/service.py",
        ),
        make_evidence(
            evidence_id="knowledge:requirements",
            source_type="knowledge",
            source_path="docs/requirements.md",
            content="The service must preserve existing behaviour.",
        ),
    )

    agent = AIQAAgent()
    plan = agent.plan(make_context(evidence=evidence))

    available_ids = {item.evidence_id for item in evidence}

    assert len(plan.steps) == 2

    for step in plan.steps:
        assert set(step.evidence_refs).issubset(available_ids)


def test_agent_rejects_invalid_context_type():
    agent = AIQAAgent()

    with pytest.raises(TypeError, match="AgentContext"):
        agent.plan("invalid context")


def test_agent_rejects_context_without_evidence():
    agent = AIQAAgent()
    context = make_context(evidence=())

    with pytest.raises(ValueError, match="at least one evidence"):
        agent.plan(context)



def test_agent_validates_plan_against_request():
    agent = AIQAAgent()
    context = make_context()

    from framework.agents.models import QAPlanStep

    invalid_step = QAPlanStep(
        step_id="step-1",
        step_type="manual_test",
        title="Verify missing evidence",
        description="Review the referenced evidence.",
        rationale="This step deliberately references unavailable evidence.",
        expected_result="The invalid reference is rejected.",
        priority="medium",
        evidence_refs=("knowledge:missing",),
    )

    invalid_plan = QAPlan(
        summary="Invalid plan.",
        steps=(invalid_step,),
        limitations=(),
    )

    with patch(
        "framework.agents.agent.create_qa_plan",
        return_value=invalid_plan,
    ):
        with pytest.raises(ValueError, match="evidence"):
            agent.plan(context)


def test_agent_does_not_modify_source_files(tmp_path):
    source_file = tmp_path / "example.py"
    original_content = "def example():\n    return True\n"
    source_file.write_text(original_content, encoding="utf-8")

    evidence = make_evidence(content=original_content)
    context = make_context(evidence=(evidence,))

    agent = AIQAAgent()
    plan = agent.plan(context)

    assert plan.steps
    assert source_file.read_text(encoding="utf-8") == original_content


def test_agent_does_not_invoke_external_planner_provider():
    agent = AIQAAgent()
    context = make_context()

    with patch(
        "framework.agents.agent.create_qa_plan",
        wraps=__import__(
            "framework.agents.planner",
            fromlist=["create_qa_plan"],
        ).create_qa_plan,
    ) as planner:
        agent.plan(context)

    planner.assert_called_once_with(context)


def test_agent_uses_default_deny_policy():
    agent = AIQAAgent()

    with pytest.raises(
        PermissionError,
        match="External AI access",
    ):
        agent.validate_external_request(make_context())


def test_agent_allows_local_planning_with_default_policy():
    agent = AIQAAgent()

    plan = agent.plan(make_context())

    assert isinstance(plan, QAPlan)
    assert plan.steps


def test_agent_accepts_explicit_policy():
    policy = AgentPolicy(
        allow_external_ai=True,
        allow_external_repository_data=True,
    )

    agent = AIQAAgent(policy=policy)

    agent.validate_external_request(make_context())


def test_agent_rejects_repository_transmission_without_permission():
    policy = AgentPolicy(allow_external_ai=True)
    agent = AIQAAgent(policy=policy)

    with pytest.raises(
        PermissionError,
        match="repository evidence",
    ):
        agent.validate_external_request(make_context())


def test_agent_rejects_knowledge_transmission_without_permission():
    policy = AgentPolicy(allow_external_ai=True)
    agent = AIQAAgent(policy=policy)

    evidence = make_evidence(
        evidence_id="knowledge:requirements",
        source_type="knowledge",
        source_path="docs/requirements.md",
    )

    context = make_context(evidence=(evidence,))

    with pytest.raises(
        PermissionError,
        match="knowledge evidence",
    ):
        agent.validate_external_request(context)


def test_agent_rejects_invalid_policy_type():
    with pytest.raises(TypeError, match="AgentPolicy"):
        AIQAAgent(policy="allow everything")


def test_agent_rejects_invalid_context_for_external_validation():
    agent = AIQAAgent()

    with pytest.raises(TypeError, match="AgentContext"):
        agent.validate_external_request("invalid context")


class RecordingPlanningProvider(AgentPlanningProvider):
    """Provider that records whether it was called."""

    def __init__(self):
        self.call_count = 0
        self.received_request = None

    def _plan(self, request):
        self.call_count += 1
        self.received_request = request

        evidence = request.evidence[0]

        from framework.agents.models import QAPlanStep

        return QAPlan(
            summary="Provider-generated test plan.",
            steps=(
                QAPlanStep(
                    step_id="step-1",
                    step_type="manual_test",
                    title="Review supplied evidence",
                    description="Review the supplied evidence.",
                    rationale="This recommendation uses supplied evidence.",
                    expected_result="The reviewer confirms expected behaviour.",
                    priority="medium",
                    evidence_refs=(evidence.evidence_id,),
                ),
            ),
            limitations=("Generated by a recording test provider.",),
        )


def test_agent_uses_local_planner_when_no_provider_is_configured():
    agent = AIQAAgent()

    plan = agent.plan(make_context())

    assert isinstance(plan, QAPlan)
    assert plan.steps
    assert any(
        "deterministic rules" in limitation
        for limitation in plan.limitations
    )



def test_agent_rejects_provider_request_before_provider_is_called():
    provider = RecordingPlanningProvider()
    agent = AIQAAgent(provider=provider)

    with pytest.raises(PermissionError, match="External AI access"):
        agent.plan(make_context())

    assert provider.call_count == 0
    assert provider.received_request is None


def test_agent_calls_provider_when_all_permissions_are_enabled():
    provider = RecordingPlanningProvider()

    policy = AgentPolicy(
        allow_external_ai=True,
        allow_external_repository_data=True,
    )

    agent = AIQAAgent(
        policy=policy,
        provider=provider,
    )

    context = make_context()
    plan = agent.plan(context)

    assert isinstance(plan, QAPlan)
    assert provider.call_count == 1
    assert plan.steps[0].evidence_refs == ("repository:example",)
    assert provider.received_request.objective == context.objective
    assert (
        provider.received_request.evidence[0].evidence_id
        == "external-evidence-0001"
    )
    assert (
        provider.received_request.evidence[0].source_path
        == "external/repository/source-0001"
    )
    assert (
        provider.received_request.evidence[0].content
        == context.evidence[0].content
    )


def test_agent_does_not_call_provider_when_knowledge_permission_is_denied():
    provider = RecordingPlanningProvider()

    policy = AgentPolicy(
        allow_external_ai=True,
        allow_external_repository_data=True,
    )

    agent = AIQAAgent(
        policy=policy,
        provider=provider,
    )

    evidence = make_evidence(
        evidence_id="knowledge:requirements",
        source_type="knowledge",
        source_path="docs/requirements.md",
    )

    context = make_context(evidence=(evidence,))

    with pytest.raises(PermissionError, match="knowledge evidence"):
        agent.plan(context)

    assert provider.call_count == 0


def test_agent_propagates_provider_failure_without_local_fallback():
    class FailingProvider(AgentPlanningProvider):
        def _plan(self, request):
            raise RuntimeError("Provider unavailable.")

    agent = AIQAAgent(
        policy=AgentPolicy(
            allow_external_ai=True,
            allow_external_repository_data=True,
        ),
        provider=FailingProvider(),
    )

    with pytest.raises(RuntimeError, match="Provider unavailable"):
        agent.plan(make_context())



def test_agent_rejects_invalid_provider_type():
    with pytest.raises(TypeError, match="AgentPlanningProvider"):
        AIQAAgent(provider=object())


def test_agent_does_not_transmit_repository_revision_to_provider():
    provider = RecordingPlanningProvider()

    policy = AgentPolicy(
        allow_external_ai=True,
        allow_external_repository_data=True,
    )

    agent = AIQAAgent(
        policy=policy,
        provider=provider,
    )

    context = make_context(
        repository_revision="revision-abc123",
    )

    agent.plan(context)

    assert context.repository_revision == "revision-abc123"
    assert provider.received_request is not None
    assert provider.received_request.repository_revision is None
    assert provider.received_request.objective == context.objective
    assert (
        provider.received_request.evidence[0].evidence_id
        == "external-evidence-0001"
    )
    assert (
        provider.received_request.evidence[0].source_path
        == "external/repository/source-0001"
    )

def test_agent_rejects_invalid_plan_from_provider_override():
    class BypassingProvider(AgentPlanningProvider):
        """Simulate a provider that bypasses base-class validation."""

        def _plan(self, request):
            raise AssertionError("_plan should not be called.")

        def plan(self, request):
            from framework.agents.models import QAPlanStep

            return QAPlan(
                summary="Invalid provider plan.",
                steps=(
                    QAPlanStep(
                        step_id="step-1",
                        step_type="manual_test",
                        title="Reference missing evidence",
                        description="This plan uses unavailable evidence.",
                        rationale="Testing the agent's independent validation.",
                        expected_result="The agent rejects the invalid reference.",
                        priority="high",
                        evidence_refs=("repository:missing",),
                    ),
                ),
            )

    agent = AIQAAgent(
        policy=AgentPolicy(
            allow_external_ai=True,
            allow_external_repository_data=True,
        ),
        provider=BypassingProvider(),
    )

    with pytest.raises(ValueError, match="evidence"):
        agent.plan(make_context())