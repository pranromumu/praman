
import pytest

from framework.config.composition import resolve_praman_config
from framework.compatibility.composition import build_version_policy_factory
from framework.compatibility.registry import CompatibilityRegistry
from framework.compatibility.v1_to_v2 import V1ToV2Adapter
from framework.compatibility.versioned_source import VersionedSource
from framework.config.legacy_v1_source import LegacyV1Source


@pytest.fixture
def registry():
    reg = CompatibilityRegistry()

    # Version 2 uses the original V1-to-V2 adapter.
    reg.register_adapter(1, 2, V1ToV2Adapter)

    # Version 3 returns a distinct configuration to verify selection.
    class FakeV3Adapter(V1ToV2Adapter):
        def get_config(self, environment):
            return {
                "browser": "firefox"
            }

    reg.register_adapter(1, 3, FakeV3Adapter)

    return reg


@pytest.fixture
def factory():
    return build_version_policy_factory()


def test_1_default_policy_is_highest(registry, factory):
    # Mutual versions: {2, 3}. Default policy should select version 3.
    versioned_source = VersionedSource(
        source=LegacyV1Source(),
        source_version=1,
        supported_versions=[1, 2, 3],
    )

    result = resolve_praman_config(
        versioned_source=versioned_source,
        praman_supported_versions=[2, 3],
        environment="prod",
        registry=registry,
        policy_factory=factory,
    )

    assert result["browser"] == "firefox"


def test_2_lowest_policy_from_config(registry, factory):
    # Mutual versions: {2, 3}. Lowest policy should select version 2.
    versioned_source = VersionedSource(
        source=LegacyV1Source(),
        source_version=1,
        supported_versions=[1, 2, 3],
    )

    result = resolve_praman_config(
        versioned_source=versioned_source,
        praman_supported_versions=[2, 3],
        environment="prod",
        registry=registry,
        policy_factory=factory,
        version_policy_name="lowest",
    )

    assert result["browser"] == "chromium"


def test_3_invalid_policy_name_rejected(registry, factory):
    versioned_source = VersionedSource(
        source=LegacyV1Source(),
        source_version=1,
        supported_versions=[1, 2],
    )

    with pytest.raises(
        ValueError,
        match="Unknown policy name: 'middle'",
    ):
        resolve_praman_config(
            versioned_source=versioned_source,
            praman_supported_versions=[2],
            environment="prod",
            registry=registry,
            policy_factory=factory,
            version_policy_name="middle",
        )


def test_4_settings_load_version_policy():
    from framework.config.settings import Settings

    config = {
        "base_url": "http://test.com",
        "headless": True,
        "timeout": 1000,
    }

    # Default policy is highest.
    settings = Settings.from_config(config)
    assert settings.VERSION_POLICY == "highest"

    # Policy can be overridden through configuration.
    config["version_policy"] = "lowest"
    settings = Settings.from_config(config)
    assert settings.VERSION_POLICY == "lowest"
