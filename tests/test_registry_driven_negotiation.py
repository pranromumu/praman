import pytest

from framework.compatibility.contracts.adapter_lookup import AdapterLookup
from framework.compatibility.negotiation import negotiate_contract
from framework.compatibility.policies.version_selection import HighestVersionPolicy
from framework.compatibility.registry import CompatibilityRegistry
from framework.compatibility.v1_to_v2 import V1ToV2Adapter
from framework.compatibility.versioned_source import VersionedSource
from framework.config.legacy_v1_source import LegacyV1Source
from framework.contracts.config_source_v2 import ConfigSourceV2


class NativeV2Source(ConfigSourceV2):
    def get_config(self, environment: str = None) -> dict:
        return {
            "browser": "webkit",
            "env": environment,
        }


class FakeAdapter:
    def __init__(self, source):
        self.source = source

    def get_config(self, environment: str) -> dict:
        return {"adapted": True}


@pytest.fixture
def registry():
    reg = CompatibilityRegistry()
    reg.register_adapter(1, 2, V1ToV2Adapter)
    return reg


def test_1_same_version_returns_source(registry):
    source = NativeV2Source()

    versioned_source = VersionedSource(
        source=source,
        source_version=2,
        supported_versions=[2],
    )

    result = negotiate_contract(
        versioned_source,
        [2],
        registry,
        version_policy=HighestVersionPolicy(),
    )

    assert result is source


def test_2_direct_adapter_is_loaded_from_registry(registry):
    versioned_source = VersionedSource(
        source=LegacyV1Source(),
        source_version=1,
        supported_versions=[1, 2],
    )

    result = negotiate_contract(
        versioned_source,
        [2],
        registry,
        version_policy=HighestVersionPolicy(),
    )

    assert isinstance(result, V1ToV2Adapter)
    assert isinstance(result, ConfigSourceV2)


def test_3_missing_adapter_fails(registry):
    versioned_source = VersionedSource(
        source=LegacyV1Source(),
        source_version=1,
        supported_versions=[1, 3],
    )

    with pytest.raises(
        ValueError,
        match="Adaptation failed: No adapter registered",
    ):
        negotiate_contract(
            versioned_source,
            [3],
            registry,
            version_policy=HighestVersionPolicy(),
        )


def test_4_fake_registered_adapter_works(registry):
    registry.register_adapter(10, 20, FakeAdapter)

    class FakeSource:
        pass

    versioned_source = VersionedSource(
        source=FakeSource(),
        source_version=10,
        supported_versions=[10, 20],
    )

    result = negotiate_contract(
        versioned_source,
        [20],
        registry,
        version_policy=HighestVersionPolicy(),
    )

    assert isinstance(result, FakeAdapter)


def test_5_negotiation_uses_adapter_lookup_contract():
    class RecordingLookup(AdapterLookup):
        def __init__(self):
            self.requested_transition = None

        def get_adapter(self, source_version, target_version):
            self.requested_transition = (source_version, target_version)
            return FakeAdapter

    source = object()
    lookup = RecordingLookup()

    versioned_source = VersionedSource(
        source=source,
        source_version=10,
        supported_versions=[10, 20],
    )

    result = negotiate_contract(
        versioned_source,
        [20],
        lookup,
        version_policy=HighestVersionPolicy(),
    )

    assert isinstance(result, FakeAdapter)
    assert result.source is source
    assert lookup.requested_transition == (10, 20)
