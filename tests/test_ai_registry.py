
import pytest

from framework.ai.models import AnalysisResponse
from framework.ai.provider import AIProvider
from framework.ai.registry import ProviderRegistry
from framework.config.ai_settings import AISettings


@pytest.fixture
def enabled_settings():
    return AISettings(
        ENABLED=True,
        PROVIDER="test-provider",
        MODEL="test-model",
        ALLOW_EXTERNAL_DATA=True,
    )


class ExampleProvider(AIProvider):
    def _analyze(self, request):
        return AnalysisResponse.from_dict(
            {
                "observations": [],
                "hypotheses": [],
                "recommended_checks": [],
                "limitations": [],
            },
            request,
        )


class AbstractTestProvider(AIProvider):
    pass


def test_register_valid_provider():
    registry = ProviderRegistry()

    registry.register("test-provider", ExampleProvider)

    assert registry.is_registered("test-provider")


def test_registered_providers_returns_sorted_names():
    registry = ProviderRegistry()

    registry.register("z-provider", ExampleProvider)
    registry.register("a-provider", ExampleProvider)

    assert registry.registered_providers == (
        "a-provider",
        "z-provider",
    )


@pytest.mark.parametrize(
    "name",
    [
        "",
        "OpenAI",
        "123provider",
        "provider name",
        "../provider",
        None,
    ],
)
def test_register_rejects_invalid_provider_names(name):
    registry = ProviderRegistry()

    with pytest.raises(ValueError, match="provider identifier"):
        registry.register(name, ExampleProvider)


def test_register_rejects_non_provider_class():
    registry = ProviderRegistry()

    with pytest.raises(TypeError, match="AIProvider subclass"):
        registry.register("test-provider", object)


def test_register_rejects_abstract_provider():
    registry = ProviderRegistry()

    with pytest.raises(TypeError, match="Abstract provider"):
        registry.register(
            "test-provider",
            AbstractTestProvider,
        )


def test_register_rejects_duplicate_provider():
    registry = ProviderRegistry()

    registry.register("test-provider", ExampleProvider)

    with pytest.raises(ValueError, match="already registered"):
        registry.register("test-provider", ExampleProvider)


def test_create_returns_registered_provider(enabled_settings):
    registry = ProviderRegistry()
    registry.register("test-provider", ExampleProvider)

    provider = registry.create(enabled_settings)

    assert isinstance(provider, ExampleProvider)
    assert provider.settings is enabled_settings


def test_create_rejects_unknown_provider(enabled_settings):
    registry = ProviderRegistry()

    with pytest.raises(ValueError, match="not registered"):
        registry.create(enabled_settings)


def test_create_rejects_invalid_settings_type():
    registry = ProviderRegistry()

    with pytest.raises(TypeError, match="AISettings"):
        registry.create({})


def test_is_registered_rejects_non_string_name():
    registry = ProviderRegistry()

    assert registry.is_registered(None) is False
