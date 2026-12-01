
from framework.config.cli_source import CLISource
from framework.config.env_source import EnvSource
from framework.config.failure_policy import FailurePolicy
from framework.config.fake_source import AnotherFakeSource, FakeConfigSource
from framework.config.resolver import resolve_config
from framework.config.source_spec import SourceSpec
from framework.config.yaml_source import YAMLSource
from framework.contracts.config_source import ConfigSource


def test_yaml_source_implements_config_source():
    assert issubclass(YAMLSource, ConfigSource)


def test_environment_source_implements_config_source():
    assert issubclass(EnvSource, ConfigSource)


def test_cli_source_implements_config_source():
    assert issubclass(CLISource, ConfigSource)


def test_fake_source_implements_config_source():
    assert issubclass(FakeConfigSource, ConfigSource)


def test_another_fake_source_implements_config_source():
    assert issubclass(AnotherFakeSource, ConfigSource)


def test_resolver_accepts_different_source_implementations():
    specs_a = [
        SourceSpec(
            source=FakeConfigSource({"browser": "firefox"}),
            failure_policy=FailurePolicy.REQUIRED,
        )
    ]

    specs_b = [
        SourceSpec(
            source=AnotherFakeSource({"browser": "webkit"}),
            failure_policy=FailurePolicy.REQUIRED,
        )
    ]

    result_a = resolve_config(specs_a)
    result_b = resolve_config(specs_b)

    assert result_a["browser"] == "firefox"
    assert result_b["browser"] == "webkit"


def test_config_source_contains_only_required_capability():
    contract_methods = [
        method
        for method in dir(ConfigSource)
        if not method.startswith("_")
    ]

    assert contract_methods == ["get_config"]
