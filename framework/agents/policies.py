
"""Security policies for PRAMAN AI Agent capabilities.

All external access permissions are disabled by default.

External AI access, repository evidence transmission, and knowledge
evidence transmission require separate explicit permissions.
"""

from dataclasses import dataclass

from framework.agents.models import AgentEvidence


@dataclass(frozen=True)
class AgentPolicy:
    """Immutable permissions governing external agent operations."""

    allow_external_ai: bool = False
    allow_external_repository_data: bool = False
    allow_external_knowledge_data: bool = False

    def __post_init__(self) -> None:
        """Reject non-boolean permission values."""

        for name in (
            "allow_external_ai",
            "allow_external_repository_data",
            "allow_external_knowledge_data",
        ):
            if type(getattr(self, name)) is not bool:
                raise TypeError(f"{name} must be a boolean.")

    def validate_external_request(
        self,
        evidence: tuple[AgentEvidence, ...],
    ) -> None:
        """Validate permission to transmit evidence to an external AI.

        This method performs policy validation only. It does not contact
        a provider or transmit any data.
        """

        if not isinstance(evidence, tuple):
            raise TypeError("evidence must be a tuple.")

        if not all(type(item) is AgentEvidence for item in evidence):
            raise TypeError(
                "every evidence item must be an exact AgentEvidence instance."
            )

        if not self.allow_external_ai:
            raise PermissionError(
                "External AI access is disabled by agent policy."
            )

        for item in evidence:
            if (
                item.source_type == "repository"
                and not self.allow_external_repository_data
            ):
                raise PermissionError(
                    "External transmission of repository evidence "
                    "is disabled by agent policy."
                )

            if (
                item.source_type == "knowledge"
                and not self.allow_external_knowledge_data
            ):
                raise PermissionError(
                    "External transmission of knowledge evidence "
                    "is disabled by agent policy."
                )
