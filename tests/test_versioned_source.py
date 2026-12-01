import pytest
from dataclasses import FrozenInstanceError

from framework.compatibility.versioned_source import VersionedSource


class FakeSource:
    pass


def test_1_stores_source_correctly():
    source = FakeSource()
    vs = VersionedSource(source=source, source_version=1, supported_versions=[1])

    assert vs.source is source


def test_2_stores_source_version_correctly():
    vs = VersionedSource(source=FakeSource(), source_version=2, supported_versions=[2])

    assert vs.source_version == 2


def test_3_stores_supported_versions_correctly():
    vs = VersionedSource(
        source=FakeSource(),
        source_version=1,
        supported_versions=[1, 2, 3],
    )

    assert vs.supported_versions == [1, 2, 3]


def test_4_frozen_true_prevents_mutation():
    vs = VersionedSource(source=FakeSource(), source_version=1, supported_versions=[1])

    with pytest.raises(FrozenInstanceError):
        vs.source_version = 2


def test_5_supported_versions_are_defensively_copied():
    original_versions = [1, 2]

    vs = VersionedSource(
        source=FakeSource(),
        source_version=1,
        supported_versions=original_versions,
    )

    original_versions.append(3)

    assert vs.supported_versions == [1, 2]


def test_6_rejects_invalid_source_version_type():
    with pytest.raises(ValueError, match="source_version must be an integer"):
        VersionedSource(
            source=FakeSource(),
            source_version=True,
            supported_versions=[1, 2],
        )


def test_7_rejects_empty_supported_versions():
    with pytest.raises(ValueError, match="supported_versions must be a non-empty list"):
        VersionedSource(
            source=FakeSource(),
            source_version=1,
            supported_versions=[],
        )


def test_8_rejects_non_list_supported_versions():
    with pytest.raises(ValueError, match="supported_versions must be a non-empty list"):
        VersionedSource(
            source=FakeSource(),
            source_version=1,
            supported_versions=(1, 2),
        )


def test_9_rejects_invalid_supported_version_type():
    with pytest.raises(ValueError, match="Invalid supported version type"):
        VersionedSource(
            source=FakeSource(),
            source_version=1,
            supported_versions=[1, True, 2],
        )


def test_10_rejects_source_version_not_in_supported_versions():
    with pytest.raises(ValueError, match="source_version must be included"):
        VersionedSource(
            source=FakeSource(),
            source_version=1,
            supported_versions=[2, 3],
        )


def test_11_allows_duplicate_supported_versions():
    vs = VersionedSource(
        source=FakeSource(),
        source_version=1,
        supported_versions=[1, 2, 2, 3],
    )

    assert vs.supported_versions == [1, 2, 2, 3]
