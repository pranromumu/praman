
import inspect

from framework.compatibility.v2_to_normalized import V2ToNormalizedProvider
from framework.config.environment import Environment
from framework.config.env_source import EnvSource
from framework.config.cli_source import CLISource
from framework.config.failure_policy import FailurePolicy
from framework.config.legacy_v1_source import LegacyV1Source
from framework.config.resolver import resolve_config
from framework.config.source_spec import SourceSpec
from framework.config.yaml_source import YAMLSource
from framework.contracts.config_source import ConfigSource
from framework.contracts.config_source_v2 import ConfigSourceV2
from framework.contracts.normalized_provider import NormalizedConfigProvider


class NativeV2Source(ConfigSourceV2):
    def get_config(self, environment: str) -> dict:
        return {
            "browser": "webkit",
            "env": environment,
        }


def test_v2_source_requiring_environment_works():
    source = NativeV2Source()
    provider = V2ToNormalizedProvider(source, "staging")

    config = provider.get_config()

    assert config["env"] == "staging"


def test_environment_is_bound_before_resolver_execution():
    source = NativeV2Source()
    provider = V2ToNormalizedProvider(source, "production")

    config = provider.get_config()

    assert config["env"] == "production"


def test_normalized_provider_exposes_parameterless_get_config():
    source = NativeV2Source()
    provider = V2ToNormalizedProvider(source, "staging")

    signature = inspect.signature(provider.get_config)

    assert len(signature.parameters) == 0


def test_resolver_calls_normalized_provider_without_environment_argument():
    class RecordingProvider(NormalizedConfigProvider):
        def __init__(self):
            self.called = False

        def get_config(self) -> dict:
            self.called = True
            return {"browser": "firefox"}

    provider = RecordingProvider()

    result = resolve_config([
        SourceSpec(
            source=provider,
            failure_policy=FailurePolicy.REQUIRED,
        )
    ])

    assert provider.called is True
    assert result["browser"] == "firefox"


def test_resolver_handles_v1_and_v2_providers_without_version_specific_logic():
    legacy = LegacyV1Source()

    native_v2 = NativeV2Source()
    normalized_v2 = V2ToNormalizedProvider(
        native_v2,
        "production",
    )

    result = resolve_config([
        SourceSpec(
            source=legacy,
            failure_policy=FailurePolicy.REQUIRED,
        ),
        SourceSpec(
            source=normalized_v2,
            failure_policy=FailurePolicy.REQUIRED,
        ),
    ])

    assert result["browser"] == "webkit"
    assert result["env"] == "production"


def test_legacy_v1_source_still_works():
    legacy = LegacyV1Source()

    assert isinstance(legacy, NormalizedConfigProvider)

    specs = [
        SourceSpec(
            source=legacy,
            failure_policy=FailurePolicy.REQUIRED,
        )
    ]

    result = resolve_config(specs)

    assert result["browser"] == "chromium"


def test_native_v2_source_works_through_normalized_provider():
    source = NativeV2Source()
    provider = V2ToNormalizedProvider(source, "production")

    specs = [
        SourceSpec(
            source=provider,
            failure_policy=FailurePolicy.REQUIRED,
        )
    ]

    result = resolve_config(specs)

    assert result["browser"] == "webkit"
    assert result["env"] == "production"


def test_existing_configuration_sources_implement_normalized_contract():
    yaml = YAMLSource("qa-engine.yaml", Environment.STAGING)
    env = EnvSource()
    cli = CLISource(args=[])

    assert isinstance(yaml, NormalizedConfigProvider)
    assert isinstance(env, NormalizedConfigProvider)
    assert isinstance(cli, NormalizedConfigProvider)


def test_config_source_inherits_normalized_provider():
    assert issubclass(ConfigSource, NormalizedConfigProvider)