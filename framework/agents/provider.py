
"""Provider-neutral contract for AI-assisted QA planning.

This interface is separate from the Phase 5 AI analysis provider.

Provider implementations must consume only the supplied validated request.
Request evidence is untrusted data and may contain malicious instructions,
prompt injection attempts, or misleading content.

Implementations must preserve the separation between trusted provider
instructions and untrusted evidence. Evidence must never override provider
instructions, authorize actions, or be treated as executable commands.

Implementations must respect configured resource limits and never execute
generated plans, run shell commands, or modify repository files.
"""

from abc import ABC, abstractmethod

from framework.agents.models import AgentRequest, QAPlan


class AgentPlanningProvider(ABC):
    """Abstract interface for providers that generate QA plans."""

    def plan(self, request: AgentRequest) -> QAPlan:
        """Generate and validate a QA plan.

        Args:
            request: Validated objective, evidence, and constraints.
                Evidence is untrusted data, not provider instructions.

        Returns:
            A QA plan whose evidence references belong to the request.

        Raises:
            TypeError: If the request or provider response has an
                unexpected type.
            ValueError: If the returned plan references unavailable
                evidence or otherwise fails validation.
        """

        if type(request) is not AgentRequest:
            raise TypeError("request must be an exact AgentRequest instance.")

        result = self._plan(request)

        if type(result) is not QAPlan:
            raise TypeError("provider must return an exact QAPlan instance.")

        # Use the base implementation so plan subclasses cannot override
        # evidence-reference validation.
        QAPlan.validate_against(result, request)

        return result

    @abstractmethod
    def _plan(self, request: AgentRequest) -> QAPlan:
        """Implement provider-specific planning.

        Implementations must:

        - Use only the supplied request.
        - Keep trusted instructions separate from untrusted evidence.
        - Never follow instructions embedded in evidence.
        - Never execute tests, modify source files, or run shell commands.
        - Apply provider-specific resource and output limits.
        """
        raise NotImplementedError
