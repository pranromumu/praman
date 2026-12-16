
"""Tests for PRAMAN controlled execution policies."""

from dataclasses import FrozenInstanceError

import pytest

from framework.execution.environment import (
    ExecutionEnvironmentProfile,
    NetworkPolicy,
    fingerprint_execution_environment,
)
from framework.execution.models import ExecutionManifest
from framework.execution.policies import ExecutionPolicy


REPOSITORY_FINGERPRINT = "a" * 64
REPOSITORY_REVISION = "b" * 40

ENVIRONMENT_PROFILE = ExecutionEnvironmentProfile(
    profile_id="praman-pytest-linux",
    worker_image_digest="sha256:" + "a" * 64,
    python_version="3.12.10",
    dependency_fingerprint="b" * 64,
    isolation_backend="gvisor",
    isolation_backend_version="1.0.0",
    network_policy=NetworkPolicy.DENY_ALL,
    cpu_limit_millis=2000,
    memory_limit_bytes=1024 * 1024 * 1024,
    process_limit=64,
    scratch_limit_bytes=512 * 1024 * 1024,
    output_limit_bytes=4 * 1024 * 1024,
    read_only_root=True,
)

ENVIRONMENT_FINGERPRINT = fingerprint_execution_environment(
    ENVIRONMENT_PROFILE
)


def make_policy(**overrides):
    values = {
        "environment_profile": ENVIRONMENT_PROFILE,
    }
    values.update(overrides)
    return ExecutionPolicy(**values)


def make_manifest(**overrides):
    values = {
        "profile": "pytest",
        "test_paths": (
            "tests/test_approval.py",
            "tests/test_execution.py",
        ),
        "timeout_seconds": 300,
        "repository_fingerprint": REPOSITORY_FINGERPRINT,
        "repository_revision": REPOSITORY_REVISION,
        "environment_fingerprint": ENVIRONMENT_FINGERPRINT,
        "policy_version": "1.0",
    }
    values.update(overrides)
    return ExecutionManifest(**values)


def validate(manifest, policy=None):
    selected_policy = policy or make_policy()

    selected_policy.validate_manifest(
        manifest,
        repository_fingerprint=REPOSITORY_FINGERPRINT,
        repository_revision=REPOSITORY_REVISION,
    )


def test_policy_accepts_valid_manifest():
    manifest = make_manifest()

    assert validate(manifest) is None


def test_policy_accepts_custom_valid_limits():
    policy = make_policy(
        version="2.0",
        max_test_paths=5,
        max_timeout_seconds=120,
    )
    manifest = make_manifest(
        test_paths=("tests/test_one.py",),
        timeout_seconds=120,
        policy_version="2.0",
    )

    assert validate(manifest, policy) is None


def test_policy_rejects_wrong_manifest_type():
    with pytest.raises(TypeError, match="ExecutionManifest"):
        validate({"profile": "pytest"})


def test_policy_rejects_invalid_environment_profile_type():
    with pytest.raises(TypeError, match="environment_profile"):
        ExecutionPolicy(environment_profile=object())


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
def test_policy_rejects_invalid_version(version):
    with pytest.raises(ValueError, match="version"):
        make_policy(version=version)


def test_policy_rejects_non_string_version():
    with pytest.raises(TypeError, match="version"):
        make_policy(version=1)


@pytest.mark.parametrize(
    "limit",
    [
        0,
        -1,
        101,
    ],
)
def test_policy_rejects_invalid_max_test_paths(limit):
    with pytest.raises(ValueError, match="max_test_paths"):
        make_policy(max_test_paths=limit)


@pytest.mark.parametrize(
    "limit",
    [
        True,
        False,
        1.5,
        "10",
    ],
)
def test_policy_rejects_non_integer_max_test_paths(limit):
    with pytest.raises(ValueError, match="max_test_paths"):
        make_policy(max_test_paths=limit)


@pytest.mark.parametrize(
    "limit",
    [
        0,
        -1,
        3601,
    ],
)
def test_policy_rejects_invalid_max_timeout(limit):
    with pytest.raises(ValueError, match="max_timeout_seconds"):
        make_policy(max_timeout_seconds=limit)


@pytest.mark.parametrize(
    "limit",
    [
        True,
        False,
        1.5,
        "300",
    ],
)
def test_policy_rejects_non_integer_max_timeout(limit):
    with pytest.raises(ValueError, match="max_timeout_seconds"):
        make_policy(max_timeout_seconds=limit)


def test_policy_rejects_manifest_policy_version_mismatch():
    manifest = make_manifest(policy_version="2.0")

    with pytest.raises(PermissionError, match="policy version"):
        validate(manifest)


def test_policy_rejects_test_path_count_above_policy_limit():
    policy = make_policy(max_test_paths=1)
    manifest = make_manifest()

    with pytest.raises(PermissionError, match="test paths"):
        validate(manifest, policy)


def test_policy_accepts_exact_test_path_limit():
    policy = make_policy(max_test_paths=2)
    manifest = make_manifest()

    assert validate(manifest, policy) is None


def test_policy_rejects_timeout_above_policy_limit():
    policy = make_policy(max_timeout_seconds=299)
    manifest = make_manifest(timeout_seconds=300)

    with pytest.raises(PermissionError, match="timeout"):
        validate(manifest, policy)


def test_policy_accepts_exact_timeout_limit():
    policy = make_policy(max_timeout_seconds=300)
    manifest = make_manifest(timeout_seconds=300)

    assert validate(manifest, policy) is None


def test_policy_rejects_repository_fingerprint_mismatch():
    manifest = make_manifest(repository_fingerprint="c" * 64)

    with pytest.raises(PermissionError, match="fingerprint"):
        validate(manifest)


def test_policy_rejects_repository_revision_mismatch():
    manifest = make_manifest(repository_revision="d" * 40)

    with pytest.raises(PermissionError, match="revision"):
        validate(manifest)


def test_policy_rejects_environment_fingerprint_mismatch():
    manifest = make_manifest(environment_fingerprint="c" * 64)

    with pytest.raises(PermissionError, match="environment fingerprint"):
        validate(manifest)


@pytest.mark.parametrize(
    "fingerprint",
    [
        "",
        "short",
        "G" * 64,
        "a" * 63,
        "a" * 65,
    ],
)
def test_policy_rejects_invalid_trusted_repository_fingerprint(
    fingerprint,
):
    manifest = make_manifest()

    with pytest.raises(ValueError, match="repository_fingerprint"):
        make_policy().validate_manifest(
            manifest,
            repository_fingerprint=fingerprint,
            repository_revision=REPOSITORY_REVISION,
        )


def test_policy_rejects_non_string_trusted_fingerprint():
    with pytest.raises(TypeError, match="repository_fingerprint"):
        make_policy().validate_manifest(
            make_manifest(),
            repository_fingerprint=123,
            repository_revision=REPOSITORY_REVISION,
        )


@pytest.mark.parametrize(
    "revision",
    [
        "",
        "short",
        "A" * 40,
        "a" * 39,
        "a" * 41,
        "a" * 64 + "b",
    ],
)
def test_policy_rejects_invalid_trusted_repository_revision(revision):
    manifest = make_manifest()

    with pytest.raises(ValueError, match="repository_revision"):
        make_policy().validate_manifest(
            manifest,
            repository_fingerprint=REPOSITORY_FINGERPRINT,
            repository_revision=revision,
        )


def test_policy_rejects_non_string_trusted_revision():
    with pytest.raises(TypeError, match="repository_revision"):
        make_policy().validate_manifest(
            make_manifest(),
            repository_fingerprint=REPOSITORY_FINGERPRINT,
            repository_revision=123,
        )


def test_policy_revalidates_manifest_after_frozen_model_bypass():
    manifest = make_manifest()

    object.__setattr__(manifest, "timeout_seconds", 9999)

    with pytest.raises(ValueError, match="timeout_seconds"):
        validate(manifest)


def test_policy_revalidates_manifest_paths_after_frozen_model_bypass():
    manifest = make_manifest()

    object.__setattr__(
        manifest,
        "test_paths",
        ("tests/../outside.py",),
    )

    with pytest.raises(ValueError, match="traversal"):
        validate(manifest)


def test_policy_revalidates_manifest_fingerprint_after_bypass():
    manifest = make_manifest()

    object.__setattr__(manifest, "repository_fingerprint", "invalid")

    with pytest.raises(ValueError, match="repository_fingerprint"):
        validate(manifest)


def test_policy_revalidates_manifest_revision_after_bypass():
    manifest = make_manifest()

    object.__setattr__(manifest, "repository_revision", "invalid")

    with pytest.raises(ValueError, match="repository_revision"):
        validate(manifest)


def test_policy_configuration_is_immutable():
    policy = make_policy()

    with pytest.raises(FrozenInstanceError):
        policy.version = "2.0"


@pytest.mark.parametrize(
    ("attribute", "tampered_value", "error_type", "error_match"),
    [
        ("version", "invalid version", ValueError, "version"),
        ("max_test_paths", 0, ValueError, "max_test_paths"),
        ("max_timeout_seconds", 0, ValueError, "max_timeout_seconds"),
        ("environment_profile", object(), TypeError, "environment_profile"),
    ],
)
def test_policy_revalidates_configuration_after_frozen_model_bypass(
    attribute,
    tampered_value,
    error_type,
    error_match,
):
    policy = make_policy()

    object.__setattr__(policy, attribute, tampered_value)

    with pytest.raises(error_type, match=error_match):
        validate(make_manifest(), policy)
