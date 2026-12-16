
"""Tests for PRAMAN execution authorization contracts."""

from dataclasses import FrozenInstanceError
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from framework.execution.models import ApprovalConsumption
from framework.execution.models import (
    ApprovalConsumption,
    ExecutionManifest,
)


NOW = datetime(2026, 12, 6, 7, 0, tzinfo=timezone.utc)


def make_consumption():
    return ApprovalConsumption(
        approval_record_id=str(uuid4()),
        consumption_id=str(uuid4()),
        execution_id=str(uuid4()),
        consumed_at=NOW,
        manifest_fingerprint="a" * 64,
        repository_fingerprint="b" * 64,
        repository_revision="c" * 40,
        audit_event_id=str(uuid4()),
    )


def test_consumption_accepts_valid_values():
    consumption = make_consumption()

    assert consumption.consumed_at == NOW
    assert consumption.manifest_fingerprint == "a" * 64
    assert consumption.repository_fingerprint == "b" * 64
    assert consumption.repository_revision == "c" * 40


def test_consumption_accepts_full_sha256_git_revision():
    consumption = make_consumption()

    updated = ApprovalConsumption(
        approval_record_id=consumption.approval_record_id,
        consumption_id=consumption.consumption_id,
        execution_id=consumption.execution_id,
        consumed_at=consumption.consumed_at,
        manifest_fingerprint=consumption.manifest_fingerprint,
        repository_fingerprint=consumption.repository_fingerprint,
        repository_revision="d" * 64,
        audit_event_id=consumption.audit_event_id,
    )

    assert updated.repository_revision == "d" * 64


@pytest.mark.parametrize(
    "field",
    [
        "approval_record_id",
        "consumption_id",
        "execution_id",
        "audit_event_id",
    ],
)
def test_consumption_rejects_invalid_uuid(field):
    values = {
        "approval_record_id": str(uuid4()),
        "consumption_id": str(uuid4()),
        "execution_id": str(uuid4()),
        "consumed_at": NOW,
        "manifest_fingerprint": "a" * 64,
        "repository_fingerprint": "b" * 64,
        "repository_revision": "c" * 40,
        "audit_event_id": str(uuid4()),
    }
    values[field] = "not-a-uuid"

    with pytest.raises(ValueError):
        ApprovalConsumption(**values)


@pytest.mark.parametrize(
    "field",
    [
        "manifest_fingerprint",
        "repository_fingerprint",
    ],
)
@pytest.mark.parametrize(
    "value",
    [
        "short",
        "G" * 64,
        "a" * 63,
        "a" * 65,
    ],
)
def test_consumption_rejects_invalid_fingerprints(field, value):
    consumption = make_consumption()

    with pytest.raises(ValueError):
        ApprovalConsumption(
            approval_record_id=consumption.approval_record_id,
            consumption_id=consumption.consumption_id,
            execution_id=consumption.execution_id,
            consumed_at=consumption.consumed_at,
            manifest_fingerprint=(
                value if field == "manifest_fingerprint"
                else consumption.manifest_fingerprint
            ),
            repository_fingerprint=(
                value if field == "repository_fingerprint"
                else consumption.repository_fingerprint
            ),
            repository_revision=consumption.repository_revision,
            audit_event_id=consumption.audit_event_id,
        )


@pytest.mark.parametrize(
    "revision",
    [
        "short",
        "A" * 40,
        "a" * 39,
        "a" * 41,
        "a" * 64 + "b",
    ],
)
def test_consumption_rejects_invalid_git_revision(revision):
    consumption = make_consumption()

    with pytest.raises(ValueError):
        ApprovalConsumption(
            approval_record_id=consumption.approval_record_id,
            consumption_id=consumption.consumption_id,
            execution_id=consumption.execution_id,
            consumed_at=consumption.consumed_at,
            manifest_fingerprint=consumption.manifest_fingerprint,
            repository_fingerprint=consumption.repository_fingerprint,
            repository_revision=revision,
            audit_event_id=consumption.audit_event_id,
        )


def test_consumption_rejects_naive_datetime():
    consumption = make_consumption()

    with pytest.raises(ValueError, match="timezone-aware"):
        ApprovalConsumption(
            approval_record_id=consumption.approval_record_id,
            consumption_id=consumption.consumption_id,
            execution_id=consumption.execution_id,
            consumed_at=datetime(2026, 12, 6, 7, 0),
            manifest_fingerprint=consumption.manifest_fingerprint,
            repository_fingerprint=consumption.repository_fingerprint,
            repository_revision=consumption.repository_revision,
            audit_event_id=consumption.audit_event_id,
        )


def test_consumption_rejects_non_utc_datetime():
    consumption = make_consumption()
    non_utc = NOW.astimezone(timezone(timedelta(hours=8)))

    with pytest.raises(ValueError, match="UTC"):
        ApprovalConsumption(
            approval_record_id=consumption.approval_record_id,
            consumption_id=consumption.consumption_id,
            execution_id=consumption.execution_id,
            consumed_at=non_utc,
            manifest_fingerprint=consumption.manifest_fingerprint,
            repository_fingerprint=consumption.repository_fingerprint,
            repository_revision=consumption.repository_revision,
            audit_event_id=consumption.audit_event_id,
        )


def test_consumption_is_immutable():
    consumption = make_consumption()

    with pytest.raises(FrozenInstanceError):
        consumption.execution_id = str(uuid4())


def test_consumption_rejects_non_string_identifiers():
    consumption = make_consumption()

    with pytest.raises(TypeError):
        ApprovalConsumption(
            approval_record_id=123,
            consumption_id=consumption.consumption_id,
            execution_id=consumption.execution_id,
            consumed_at=consumption.consumed_at,
            manifest_fingerprint=consumption.manifest_fingerprint,
            repository_fingerprint=consumption.repository_fingerprint,
            repository_revision=consumption.repository_revision,
            audit_event_id=consumption.audit_event_id,
        )

def make_manifest(**overrides):
    values = {
        "profile": "pytest",
        "test_paths": (
            "tests/test_approval.py",
            "tests/test_execution.py",
        ),
        "timeout_seconds": 300,
        "repository_fingerprint": "a" * 64,
        "repository_revision": "b" * 40,
        "environment_fingerprint": "d" * 64,
        "policy_version": "1.0",
    }
    values.update(overrides)
    return ExecutionManifest(**values)


def test_manifest_accepts_valid_values():
    manifest = make_manifest()

    assert manifest.profile == "pytest"
    assert manifest.test_paths == (
        "tests/test_approval.py",
        "tests/test_execution.py",
    )
    assert manifest.timeout_seconds == 300
    assert manifest.policy_version == "1.0"


def test_manifest_accepts_full_sha256_git_revision():
    manifest = make_manifest(repository_revision="c" * 64)

    assert manifest.repository_revision == "c" * 64


@pytest.mark.parametrize(
    "profile",
    [
        "",
        "shell",
        "powershell",
        "python",
        "PYTEST",
    ],
)
def test_manifest_rejects_unsupported_profile(profile):
    with pytest.raises(ValueError, match="profile"):
        make_manifest(profile=profile)


def test_manifest_rejects_non_string_profile():
    with pytest.raises(TypeError, match="profile"):
        make_manifest(profile=123)


@pytest.mark.parametrize(
    "paths",
    [
        (),
        ("tests/test_one.py", "tests/test_one.py"),
        ("tests/test_two.py", "tests/test_one.py"),
        ("test_one.py",),
        ("../tests/test_one.py",),
        ("tests/../test_one.py",),
        ("tests\\test_one.py",),
        ("C:/tests/test_one.py",),
        ("/tests/test_one.py",),
        ("tests/test_one.txt",),
        ("tests/test_one.py; arbitrary-command",),
    ],
)
def test_manifest_rejects_invalid_test_paths(paths):
    with pytest.raises(ValueError):
        make_manifest(test_paths=paths)


@pytest.mark.parametrize(
    "paths",
    [
        ["tests/test_one.py"],
        "tests/test_one.py",
        (123,),
    ],
)
def test_manifest_rejects_invalid_test_path_types(paths):
    with pytest.raises((TypeError, ValueError)):
        make_manifest(test_paths=paths)


def test_manifest_rejects_more_than_100_test_paths():
    paths = tuple(
        f"tests/test_{index:03}.py"
        for index in range(101)
    )

    with pytest.raises(ValueError, match="100"):
        make_manifest(test_paths=paths)


@pytest.mark.parametrize(
    "timeout",
    [
        0,
        -1,
        3601,
    ],
)
def test_manifest_rejects_out_of_range_timeout(timeout):
    with pytest.raises(ValueError, match="timeout_seconds"):
        make_manifest(timeout_seconds=timeout)


@pytest.mark.parametrize(
    "timeout",
    [
        True,
        False,
        1.5,
        "300",
        None,
    ],
)
def test_manifest_rejects_non_integer_timeout(timeout):
    with pytest.raises(TypeError, match="timeout_seconds"):
        make_manifest(timeout_seconds=timeout)


@pytest.mark.parametrize(
    "fingerprint",
    [
        "short",
        "G" * 64,
        "a" * 63,
        "a" * 65,
    ],
)
def test_manifest_rejects_invalid_repository_fingerprint(fingerprint):
    with pytest.raises(ValueError, match="repository_fingerprint"):
        make_manifest(repository_fingerprint=fingerprint)


@pytest.mark.parametrize(
    "revision",
    [
        "short",
        "A" * 40,
        "a" * 39,
        "a" * 41,
        "a" * 64 + "b",
    ],
)
def test_manifest_rejects_invalid_repository_revision(revision):
    with pytest.raises(ValueError, match="repository_revision"):
        make_manifest(repository_revision=revision)

@pytest.mark.parametrize(
    "fingerprint",
    [
        "short",
        "G" * 64,
        "d" * 63,
        "d" * 65,
    ],
)
def test_manifest_rejects_invalid_environment_fingerprint(fingerprint):
    with pytest.raises(ValueError, match="environment_fingerprint"):
        make_manifest(environment_fingerprint=fingerprint)


@pytest.mark.parametrize(
    "version",
    [
        "",
        " ",
        "../1.0",
        "version with spaces",
        "x" * 65,
    ],
)
def test_manifest_rejects_invalid_policy_version(version):
    with pytest.raises(ValueError, match="policy_version"):
        make_manifest(policy_version=version)


def test_manifest_rejects_non_string_policy_version():
    with pytest.raises(TypeError, match="policy_version"):
        make_manifest(policy_version=1)


def test_manifest_is_immutable():
    manifest = make_manifest()

    with pytest.raises(FrozenInstanceError):
        manifest.timeout_seconds = 600
