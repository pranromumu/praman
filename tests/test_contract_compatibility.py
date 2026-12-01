
import inspect

from framework.config.legacy_source import LegacySource
from framework.config.legacy_source_adapter import LegacySourceAdapter
from framework.contracts.config_source_v2 import ConfigSourceV2


def test_legacy_source_preserves_original_api():
    source = LegacySource()

    assert hasattr(source, "get_config")

    signature = inspect.signature(source.get_config)
    assert "environment" not in signature.parameters
    assert len(signature.parameters) == 0


def test_adapter_implements_config_source_v2():
    assert issubclass(LegacySourceAdapter, ConfigSourceV2)

    legacy = LegacySource()
    adapter = LegacySourceAdapter(legacy)

    assert isinstance(adapter, ConfigSourceV2)


def test_adapter_returns_legacy_configuration():
    legacy = LegacySource()
    adapter = LegacySourceAdapter(legacy)

    result = adapter.get_config("production")

    assert result == {"browser": "chromium"}


def test_legacy_source_preserves_original_behavior():
    legacy = LegacySource()

    assert legacy.get_config() == {"browser": "chromium"}


def test_adapter_ignores_environment_for_legacy_source():
    legacy = LegacySource()
    adapter = LegacySourceAdapter(legacy)

    assert adapter.get_config("development") == {"browser": "chromium"}
    assert adapter.get_config("staging") == {"browser": "chromium"}
    assert adapter.get_config("production") == {"browser": "chromium"}
