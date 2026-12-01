import pytest

from framework.compatibility.composition import build_compatibility_registry
from framework.compatibility.contracts.adapter_lookup import AdapterLookup
from framework.compatibility.negotiation import negotiate_contract
from framework.compatibility.policies.version_selection import HighestVersionPolicy
from framework.compatibility.v1_to_v2 import V1ToV2Adapter
from framework.compatibility.versioned_source import VersionedSource
from framework.config.legacy_v1_source import LegacyV1Source


class FakeAdapter:
    def __init__(self, source):
        self.source = source


class FakeLookup(AdapterLookup):
    def get_adapter(self, source_version: int, target_version: int):
        if (source_version, target_version) == (10, 20):
            return FakeAdapter

        return None


class FakeSource:
    pass


def test_1_negotiation_works_with_concrete_registry():
    registry = build_compatibility_registry()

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


def test_2_negotiation_works_with_independent_lookup():
    fake_lookup = FakeLookup()

    versioned_source = VersionedSource(
        source=FakeSource(),
        source_version=10,
        supported_versions=[10, 20],
    )

    result = negotiate_contract(
        versioned_source,
        [20],
        fake_lookup,
        version_policy=HighestVersionPolicy(),
    )

    assert isinstance(result, FakeAdapter)


def test_3_negotiation_fails_without_mutually_supported_version():
    registry = build_compatibility_registry()

    invalid_source = VersionedSource(
        source=FakeSource(),
        source_version=99,
        supported_versions=[99],
    )

    with pytest.raises(ValueError, match="No mutually supported"):
        negotiate_contract(
            invalid_source,
            [100],
            registry,
            version_policy=HighestVersionPolicy(),
        )
