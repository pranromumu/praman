
from dataclasses import FrozenInstanceError, replace

import pytest

from framework.execution.environment import (
    ExecutionEnvironmentProfile,
    NetworkPolicy,
    fingerprint_execution_environment,
)


def make_profile(**overrides):
    values = {
        "profile_id": "praman-pytest-linux",
        "worker_image_digest": "sha256:" + "a" * 64,
        "python_version": "3.12.10",
        "dependency_fingerprint": "b" * 64,
        "isolation_backend": "gvisor",
        "isolation_backend_version": "1.0.0",
        "network_policy": NetworkPolicy.DENY_ALL,
        "cpu_limit_millis": 2000,
        "memory_limit_bytes": 1024 * 1024 * 1024,
        "process_limit": 64,
        "scratch_limit_bytes": 512 * 1024 * 1024,
        "output_limit_bytes": 4 * 1024 * 1024,
        "read_only_root": True,
    }
    values.update(overrides)
    return ExecutionEnvironmentProfile(**values)


def test_profile_accepts_valid_values():
    profile = make_profile()

    assert profile.profile_id == "praman-pytest-linux"
    assert profile.isolation_backend == "gvisor"
    assert profile.network_policy is NetworkPolicy.DENY_ALL
    assert profile.read_only_root is True


def test_profile_rejects_invalid_profile_id():
    with pytest.raises(ValueError, match="profile_id"):
        make_profile(profile_id="../unsafe")


def test_profile_rejects_invalid_image_digest():
    with pytest.raises(ValueError, match="worker_image_digest"):
        make_profile(worker_image_digest="latest")


def test_profile_rejects_invalid_python_version():
    with pytest.raises(ValueError, match="python_version"):
        make_profile(python_version="3.12")


def test_profile_rejects_invalid_dependency_fingerprint():
    with pytest.raises(ValueError, match="dependency_fingerprint"):
        make_profile(dependency_fingerprint="not-a-fingerprint")


def test_profile_rejects_unsupported_isolation_backend():
    with pytest.raises(ValueError, match="isolation_backend"):
        make_profile(isolation_backend="docker")


def test_profile_accepts_deny_all_network_policy():
    profile = make_profile()

    assert profile.network_policy is NetworkPolicy.DENY_ALL


def test_profile_accepts_loopback_only_network_policy():
    profile = make_profile(
        network_policy=NetworkPolicy.LOOPBACK_ONLY
    )

    assert profile.network_policy is NetworkPolicy.LOOPBACK_ONLY

@pytest.mark.parametrize(
    "value",
    [
        "deny_all",
        "loopback_only",
        None,
        0,
    ],
)
def test_profile_rejects_invalid_network_policy(value):
    with pytest.raises(TypeError, match="network_policy"):
        make_profile(network_policy=value)


def test_profile_rejects_invalid_cpu_limit():
    with pytest.raises(ValueError, match="cpu_limit_millis"):
        make_profile(cpu_limit_millis=0)


def test_profile_rejects_boolean_cpu_limit():
    with pytest.raises(TypeError, match="cpu_limit_millis"):
        make_profile(cpu_limit_millis=True)


def test_profile_rejects_invalid_memory_limit():
    with pytest.raises(ValueError, match="memory_limit_bytes"):
        make_profile(memory_limit_bytes=1)


def test_profile_rejects_invalid_process_limit():
    with pytest.raises(ValueError, match="process_limit"):
        make_profile(process_limit=0)


def test_profile_rejects_invalid_scratch_limit():
    with pytest.raises(ValueError, match="scratch_limit_bytes"):
        make_profile(scratch_limit_bytes=1)


def test_profile_rejects_invalid_output_limit():
    with pytest.raises(ValueError, match="output_limit_bytes"):
        make_profile(output_limit_bytes=1)


def test_profile_rejects_writable_root():
    with pytest.raises(ValueError, match="read-only"):
        make_profile(read_only_root=False)


def test_profile_rejects_non_boolean_read_only_setting():
    with pytest.raises(TypeError, match="read_only_root"):
        make_profile(read_only_root=1)

@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("cpu_limit_millis", 1),
        ("cpu_limit_millis", 64000),
        ("memory_limit_bytes", 128 * 1024 * 1024),
        ("memory_limit_bytes", 64 * 1024 * 1024 * 1024),
        ("process_limit", 1),
        ("process_limit", 256),
        ("scratch_limit_bytes", 16 * 1024 * 1024),
        ("scratch_limit_bytes", 16 * 1024 * 1024 * 1024),
        ("output_limit_bytes", 1024),
        ("output_limit_bytes", 64 * 1024 * 1024),
    ],
)
def test_profile_accepts_resource_limit_boundaries(field, value):
    profile = make_profile(**{field: value})

    assert getattr(profile, field) == value


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("cpu_limit_millis", 0),
        ("cpu_limit_millis", 64001),
        ("memory_limit_bytes", 128 * 1024 * 1024 - 1),
        ("memory_limit_bytes", 64 * 1024 * 1024 * 1024 + 1),
        ("process_limit", 0),
        ("process_limit", 257),
        ("scratch_limit_bytes", 16 * 1024 * 1024 - 1),
        ("scratch_limit_bytes", 16 * 1024 * 1024 * 1024 + 1),
        ("output_limit_bytes", 1023),
        ("output_limit_bytes", 64 * 1024 * 1024 + 1),
    ],
)
def test_profile_rejects_resource_limits_outside_boundaries(
    field,
    value,
):
    with pytest.raises(ValueError, match=field):
        make_profile(**{field: value})


def test_profile_is_immutable():
    profile = make_profile()

    with pytest.raises(FrozenInstanceError):
        profile.process_limit = 10


def test_identical_profiles_have_identical_fingerprints():
    first = make_profile()
    second = make_profile()

    assert (
        fingerprint_execution_environment(first)
        == fingerprint_execution_environment(second)
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("profile_id", "praman-pytest-linux-v2"),
        ("worker_image_digest", "sha256:" + "c" * 64),
        ("python_version", "3.13.1"),
        ("dependency_fingerprint", "d" * 64),
        ("isolation_backend_version", "1.1.0"),
        ("isolation_backend", "firecracker"),
        ("cpu_limit_millis", 3000),
        ("memory_limit_bytes", 2 * 1024 * 1024 * 1024),
        ("process_limit", 32),
        ("scratch_limit_bytes", 1024 * 1024 * 1024),
        ("output_limit_bytes", 8 * 1024 * 1024),
        ("network_policy", NetworkPolicy.LOOPBACK_ONLY),
    ],
)
def test_security_setting_changes_environment_fingerprint(field, value):
    original = make_profile()
    changed = replace(original, **{field: value})

    assert (
        fingerprint_execution_environment(original)
        != fingerprint_execution_environment(changed)
    )


def test_fingerprint_requires_exact_profile_type():
    with pytest.raises(TypeError, match="ExecutionEnvironmentProfile"):
        fingerprint_execution_environment(object())

@pytest.mark.parametrize(
    "field,value,error",
    [
        ("network_policy", "loopback_only", TypeError),
        ("read_only_root", False, ValueError),
    ],
)
def test_fingerprint_revalidates_profile_after_frozen_model_bypass(
    field,
    value,
    error,
):
    profile = make_profile()

    object.__setattr__(profile, field, value)

    with pytest.raises(error):
        fingerprint_execution_environment(profile)
