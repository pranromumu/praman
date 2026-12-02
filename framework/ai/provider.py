
from abc import ABC, abstractmethod

from framework.ai.models import AnalysisRequest, AnalysisResponse
from framework.config.ai_settings import AISettings


class AIProvider(ABC):
    """Provider-neutral contract for AI-assisted analysis."""

    def __init__(self, settings: AISettings) -> None:
        """Initialize a provider with validated AI settings."""

        if not isinstance(settings, AISettings):
            raise TypeError(
                "settings must be an AISettings instance."
            )

        if not settings.ENABLED:
            raise ValueError(
                "AI must be enabled before initializing a provider."
            )

        if not settings.ALLOW_EXTERNAL_DATA:
            raise ValueError(
                "External data sharing must be explicitly enabled."
            )

        self._settings = settings

    @property
    def settings(self) -> AISettings:
        """Return the immutable provider configuration."""

        return self._settings

    def analyze(
        self,
        request: AnalysisRequest,
    ) -> AnalysisResponse:
        """Validate a request and enforce the provider response contract."""

        if not isinstance(request, AnalysisRequest):
            raise TypeError(
                "request must be an AnalysisRequest instance."
            )

        response = self._analyze(request)

        if not isinstance(response, AnalysisResponse):
            raise TypeError(
                "Provider implementation must return an "
                "AnalysisResponse instance."
            )

        return response

    @abstractmethod
    def _analyze(
        self,
        request: AnalysisRequest,
    ) -> AnalysisResponse:
        """Implement provider-specific analysis.

        Implementations must:
        - Use only the supplied, filtered analysis request.
        - Respect configured timeout and output limits.
        - Avoid logging credentials or sensitive request content.
        - Never modify client source code or execute generated tests.
        """
        raise NotImplementedError
