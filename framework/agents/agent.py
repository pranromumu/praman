
"""Local-first orchestration for the PRAMAN AI QA Agent.

The agent supports deterministic local planning and optional provider-backed
planning with explicit external-data permissions.

External provider requests are sanitized before transmission. Provider
evidence references are restored locally before independent validation.

Provider failures are propagated. The agent never silently falls back
from a configured provider to deterministic planning.
"""

from framework.agents.context import AgentContext
from framework.agents.external_data import (
    prepare_external_request,
    restore_local_plan,
)
from framework.agents.models import AgentRequest, QAPlan
from framework.agents.planner import create_qa_plan
from framework.agents.policies import AgentPolicy
from framework.agents.provider import AgentPlanningProvider


class AIQAAgent:
    """Coordinate context validation, security policies, and QA planning."""

    def __init__(
        self,
        policy: AgentPolicy | None = None,
        provider: AgentPlanningProvider | None = None,
    ) -> None:
        """Initialize the agent with optional policy and planning provider.

        Without a provider, the agent uses deterministic local planning.
        A configured provider requires explicit external-data permissions
        and receives only a sanitized request.
        """

        if policy is None:
            policy = AgentPolicy()

        if type(policy) is not AgentPolicy:
            raise TypeError("policy must be an exact AgentPolicy instance.")

        if (
            provider is not None
            and not isinstance(provider, AgentPlanningProvider)
        ):
            raise TypeError(
                "provider must be an AgentPlanningProvider instance."
            )

        self._policy = policy
        self._provider = provider

    def plan(self, context: AgentContext) -> QAPlan:
        """Generate a QA plan using the configured planning mode."""

        if type(context) is not AgentContext:
            raise TypeError("context must be an exact AgentContext instance.")

        if not context.evidence:
            raise ValueError(
                "QA planning requires at least one evidence item."
            )

        original_request = AgentRequest(
            objective=context.objective,
            evidence=context.evidence,
            repository_revision=context.repository_revision,
        )

        if self._provider is None:
            plan = create_qa_plan(context)
        else:
            # Authorization must happen before preparing external data.
            self._policy.validate_external_request(
                original_request.evidence
            )

            # Only the sanitized request is sent to the provider.
            prepared = prepare_external_request(original_request)
            external_plan = self._provider.plan(prepared.request)

            # Restore citations locally. Unknown external IDs are rejected.
            plan = restore_local_plan(external_plan, prepared)

        if type(plan) is not QAPlan:
            raise TypeError("planning must return an exact QAPlan instance.")

        # Invoke the base implementation directly. A plan subclass cannot
        # override this final evidence-reference validation.
        QAPlan.validate_against(plan, original_request)

        return plan

    def validate_external_request(self, context: AgentContext) -> None:
        """Check whether context evidence may be sent to an external AI.

        This method only checks permissions. It does not initialize
        a provider, sanitize data, perform network operations, or transmit
        evidence.
        """

        if type(context) is not AgentContext:
            raise TypeError("context must be an exact AgentContext instance.")

        self._policy.validate_external_request(context.evidence)
