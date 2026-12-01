
from framework.config.capabilities import Refreshable
from framework.config.cli_source import CLISource
from framework.config.env_source import EnvSource
from framework.config.failure_policy import FailurePolicy
from framework.config.fake_source import (
    FakeConfigSource,
    RefreshableFakeSource,
)
from framework.config.resolver import resolve_config
from framework.config.source_spec import SourceSpec
from framework.config.yaml_source import YAMLSource
from framework.contracts.config_source import ConfigSource


def test_config_source_requires_get_config_without_refresh():
    assert callable(getattr(ConfigSource, "get_config", None))
    assert not hasattr(ConfigSource, "refresh")


def test_unrelated_sources_do_not_implement_refreshable():
    assert not issubclass(YAMLSource, Refreshable)
    assert not issubclass(EnvSource, Refreshable)
    assert not issubclass(CLISource, Refreshable)
    assert not issubclass(FakeConfigSource, Refreshable)


def test_refreshable_source_implements_both_interfaces():
    assert issubclass(RefreshableFakeSource, ConfigSource)
    assert issubclass(RefreshableFakeSource, Refreshable)


def test_resolver_processes_refreshable_source_without_refreshing():
    source = RefreshableFakeSource({"browser": "firefox"})
    spec = SourceSpec(
        source=source,
        failure_policy=FailurePolicy.REQUIRED,
    )

    result = resolve_config([spec])

    assert result["browser"] == "firefox"
    assert source.refresh_called is False


def test_consumer_can_discover_and_invoke_refreshable_capability():
    source = RefreshableFakeSource({"browser": "firefox"})

    if isinstance(source, Refreshable):
        source.refresh()

    assert source.refresh_called is True

def test_resolver_accepts_minimal_config_source_implementation():
    class MinimalConfigSource(ConfigSource):
        def get_config(self) -> dict:
            return {"browser": "chromium"}

    source = MinimalConfigSource()
    spec = SourceSpec(
        source=source,
        failure_policy=FailurePolicy.REQUIRED,
    )

    result = resolve_config([spec])

    assert result == {"browser": "chromium"}