import pytest

from framework.compatibility.policies.version_selection import HighestVersionPolicy
from framework.contracts.config_source_v2 import ConfigSourceV2
from framework.compatibility.registry import CompatibilityRegistry
from framework.compatibility.negotiation import negotiate_contract
from framework.compatibility.v1_to_v2 import V1ToV2Adapter
from framework.compatibility.versioned_source import VersionedSource
from framework.config.legacy_v1_source import LegacyV1Source


class NativeV2Source(ConfigSourceV2):
    def get_config(self, environment: str) -> dict:
        return {"browser": "webkit", "env": environment}


@pytest.fixture
def registry():
    reg = CompatibilityRegistry()
    reg.register_adapter(1, 2, V1ToV2Adapter)
    return reg


def test_1_native_v2_source_is_returned_unchanged(registry):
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


def test_2_v1_source_is_adapted_to_v2(registry):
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


def test_3_no_common_version_fails(registry):
    versioned_source = VersionedSource(
        source=NativeV2Source(),
        source_version=3,
        supported_versions=[3],
    )

    with pytest.raises(
        ValueError,
        match="No mutually supported contract version",
    ):
        negotiate_contract(
            versioned_source,
            [2],
            registry,
            version_policy=HighestVersionPolicy(),
        )

def test_6_native_source_does_not_request_adapter():
    class TrackingRegistry:
        def __init__(self):
            self.called = False

        def get_adapter(self, source_version, target_version):
            self.called = True
            return None

    registry = TrackingRegistry()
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
    assert registry.called is False


def test_7_missing_adapter_raises_clear_error():
    registry = CompatibilityRegistry()
    source = LegacyV1Source()

    versioned_source = VersionedSource(
        source=source,
        source_version=1,
        supported_versions=[1, 2],
    )

    with pytest.raises(
        ValueError,
        match="No adapter registered for conversion from version 1 to 2",
    ):
        negotiate_contract(
            versioned_source,
            [2],
            registry,
            version_policy=HighestVersionPolicy(),
        )


def test_8_negotiation_uses_injected_version_policy(registry):
    class TrackingPolicy:
        def __init__(self):
            self.called = False

        def select_version(
            self,
            client_supported_versions,
            praman_supported_versions,
        ):
            self.called = True
            return 2

    policy = TrackingPolicy()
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
        version_policy=policy,
    )

    assert result is source
    assert policy.called is True


def test_9_adapter_receives_original_source_object():
    received = {}

    class TrackingAdapter(ConfigSourceV2):
        def __init__(self, source):
            received["source"] = source

        def get_config(self, environment: str) -> dict:
            return {}

    class TrackingRegistry:
        def get_adapter(self, source_version, target_version):
            return TrackingAdapter

    source = LegacyV1Source()

    versioned_source = VersionedSource(
        source=source,
        source_version=1,
        supported_versions=[1, 2],
    )

    result = negotiate_contract(
        versioned_source,
        [2],
        TrackingRegistry(),
        version_policy=HighestVersionPolicy(),
    )

    assert isinstance(result, TrackingAdapter)
    assert received["source"] is source