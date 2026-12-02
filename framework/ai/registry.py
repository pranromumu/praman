
import inspect
import re

from framework.ai.provider import AIProvider
from framework.config.ai_settings import AISettings


_PROVIDER_NAME_PATTERN = re.compile(r"[a-z][a-z0-9_-]*")


class ProviderRegistry:
    """Registry for explicitly supported AI provider implementations."""

    def __init__(self) -> None:
        self._providers: dict[str, type[AIProvider]] = {}

    def register(
        self,
        name: str,
        provider_class: type[AIProvider],
    ) -> None:
        """Register a concrete provider implementation."""

        if (
            not isinstance(name, str)
            or not _PROVIDER_NAME_PATTERN.fullmatch(name)
        ):
            raise ValueError(
                "Provider name must be a lowercase provider identifier."
            )

        if not isinstance(provider_class, type) or not issubclass(
            provider_class,
            AIProvider,
        ):
            raise TypeError(
                "provider_class must be an AIProvider subclass."
            )

        if inspect.isabstract(provider_class):
            raise TypeError(
                "Abstract provider classes cannot be registered."
            )

        if name in self._providers:
            raise ValueError(
                f"Provider '{name}' is already registered."
            )

        self._providers[name] = provider_class

    def create(self, settings: AISettings) -> AIProvider:
        """Validate settings and create the selected provider."""

        if not isinstance(settings, AISettings):
            raise TypeError(
                "settings must be an AISettings instance."
            )

        settings.validate()

        provider_name = settings.PROVIDER

        if provider_name not in self._providers:
            raise ValueError(
                f"AI provider '{provider_name}' is not registered. "
                "Only explicitly registered providers are supported."
            )

        provider_class = self._providers[provider_name]

        return provider_class(settings)

    def is_registered(self, name: str) -> bool:
        """Return whether a provider identifier is registered."""

        if not isinstance(name, str):
            return False

        return name in self._providers

    @property
    def registered_providers(self) -> tuple[str, ...]:
        """Return registered provider identifiers without exposing internals."""

        return tuple(sorted(self._providers))