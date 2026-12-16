
"""Tests for PRAMAN Docker/gVisor runtime verification."""

from dataclasses import FrozenInstanceError

import pytest

from framework.execution.environment import (
    ExecutionEnvironmentProfile,
    NetworkPolicy,
)
from framework.execution.worker.runtime import (
    DockerGVisorRuntimeEvidence,
    DockerGVisorRuntimeVerifier,
    DockerRuntimeUnavailableError,
    GVisorRuntimeUnavailableError,
    GVisorVersionMismatchError,
    RuntimeVerificationError,
    RuntimeVerificationResult,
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


def make_evidence(**overrides):
    values = {
        "docker_daemon_id": "daemon-test-001",
        "docker_api_version": "1.45",
        "registered_runtimes": ("runc", "runsc"),
        "runtime_path": "/usr/bin/runsc",
        "gvisor_version": "1.0.0",
    }
    values.update(overrides)
    return DockerGVisorRuntimeEvidence(**values)


class FakeInspector:
    def __init__(self, evidence=None, error=None):
        self.evidence = evidence
        self.error = error
        self.calls = 0

    def inspect(self):
        self.calls += 1

        if self.error is not None:
            raise self.error

        return self.evidence


def test_valid_runtime_evidence_matches_approved_profile():
    inspector = FakeInspector(make_evidence())
    verifier = DockerGVisorRuntimeVerifier(inspector)

    result = verifier.verify(make_profile())

    assert result == RuntimeVerificationResult(
        docker_daemon_id="daemon-test-001",
        docker_api_version="1.45",
        runtime_name="runsc",
        runtime_version="1.0.0",
    )
    assert inspector.calls == 1


def test_runtime_verification_result_rejects_invalid_fields():
    valid = {
        "docker_daemon_id": "daemon-test-001",
        "docker_api_version": "1.45",
        "runtime_name": "runsc",
        "runtime_version": "1.0.0",
    }

    invalid_cases = [
        ("docker_daemon_id", "", ValueError),
        ("docker_daemon_id", None, TypeError),
        ("docker_api_version", "invalid", ValueError),
        ("docker_api_version", True, TypeError),
        ("runtime_name", "runc", ValueError),
        ("runtime_name", None, TypeError),
        ("runtime_version", "", ValueError),
        ("runtime_version", None, TypeError),
    ]

    for field, value, error in invalid_cases:
        values = dict(valid)
        values[field] = value

        with pytest.raises(error):
            RuntimeVerificationResult(**values)


def test_runtime_verification_result_is_immutable():
    result = RuntimeVerificationResult(
        docker_daemon_id="daemon-test-001",
        docker_api_version="1.45",
        runtime_name="runsc",
        runtime_version="1.0.0",
    )

    with pytest.raises(FrozenInstanceError):
        result.runtime_version = "2.0.0"


def test_runtime_verifier_accepts_gvisor_release_identifier():
    version = "release-20261116.0"
    inspector = FakeInspector(
        make_evidence(gvisor_version=version)
    )
    verifier = DockerGVisorRuntimeVerifier(inspector)

    result = verifier.verify(
        make_profile(isolation_backend_version=version)
    )

    assert result.runtime_version == version


def test_missing_runsc_runtime_is_rejected():
    inspector = FakeInspector(
        make_evidence(registered_runtimes=("runc",))
    )
    verifier = DockerGVisorRuntimeVerifier(inspector)

    with pytest.raises(GVisorRuntimeUnavailableError):
        verifier.verify(make_profile())


def test_gvisor_version_mismatch_is_rejected():
    inspector = FakeInspector(
        make_evidence(gvisor_version="2.0.0")
    )
    verifier = DockerGVisorRuntimeVerifier(inspector)

    with pytest.raises(GVisorVersionMismatchError):
        verifier.verify(make_profile())


def test_docker_inspection_failure_is_sanitized():
    inspector = FakeInspector(
        error=OSError("sensitive connection details")
    )
    verifier = DockerGVisorRuntimeVerifier(inspector)

    with pytest.raises(
        DockerRuntimeUnavailableError,
        match="inspection failed",
    ) as captured:
        verifier.verify(make_profile())

    assert "sensitive connection details" not in str(captured.value)


def test_runtime_verification_error_from_inspector_is_sanitized():
    inspector = FakeInspector(
        error=GVisorRuntimeUnavailableError(
            "private host path and runtime details"
        )
    )
    verifier = DockerGVisorRuntimeVerifier(inspector)

    with pytest.raises(DockerRuntimeUnavailableError) as captured:
        verifier.verify(make_profile())

    assert "private host path" not in str(captured.value)
    assert "runtime details" not in str(captured.value)


def test_inspector_returning_wrong_type_is_rejected():
    inspector = FakeInspector(evidence=object())
    verifier = DockerGVisorRuntimeVerifier(inspector)

    with pytest.raises(
        RuntimeVerificationError,
        match="invalid evidence",
    ):
        verifier.verify(make_profile())


@pytest.mark.parametrize(
    "field,value,error",
    [
        ("docker_daemon_id", "", ValueError),
        ("docker_api_version", "invalid", ValueError),
        ("registered_runtimes", [], TypeError),
        ("registered_runtimes", (), ValueError),
        ("registered_runtimes", ("runsc", "runsc"), ValueError),
        ("registered_runtimes", ("../runsc",), ValueError),
        ("runtime_path", "", ValueError),
        ("runtime_path", None, TypeError),
        ("runtime_path", "runsc", ValueError),
        ("runtime_path", "usr/bin/runsc", ValueError),
        ("runtime_path", "//usr/bin/runsc", ValueError),
        ("runtime_path", "/usr/../bin/runsc", ValueError),
        ("runtime_path", "/usr//bin/runsc", ValueError),
        ("runtime_path", "/usr/bin/./runsc", ValueError),
        ("runtime_path", "/usr/bin/../runsc", ValueError),
        ("runtime_path", "/usr/bin\\runsc", ValueError),
        ("runtime_path", "/usr/bin/runsc\x00", ValueError),
        ("runtime_path", "/usr/bin/runsc;evil", ValueError),
        ("gvisor_version", "", ValueError),
        ("gvisor_version", None, TypeError),
    ],
)
def test_runtime_evidence_rejects_invalid_fields(
    field,
    value,
    error,
):
    with pytest.raises(error):
        make_evidence(**{field: value})


@pytest.mark.parametrize(
    "path",
    [
        "/runsc",
        "/usr/bin/runsc",
        "/opt/gvisor/bin/runsc",
        "/usr/local/lib/gvisor/runsc",
    ],
)
def test_runtime_evidence_accepts_absolute_linux_runtime_paths(path):
    evidence = make_evidence(runtime_path=path)

    assert evidence.runtime_path == path


def test_runtime_evidence_is_immutable():
    evidence = make_evidence()

    with pytest.raises(FrozenInstanceError):
        evidence.gvisor_version = "2.0.0"


def test_verifier_revalidates_mutated_evidence():
    evidence = make_evidence()
    object.__setattr__(evidence, "gvisor_version", "../untrusted")
    inspector = FakeInspector(evidence=evidence)
    verifier = DockerGVisorRuntimeVerifier(inspector)

    with pytest.raises(
        RuntimeVerificationError,
        match="invalid evidence",
    ):
        verifier.verify(make_profile())


def test_verifier_revalidates_mutated_runtime_path():
    evidence = make_evidence()
    object.__setattr__(evidence, "runtime_path", "runsc")
    inspector = FakeInspector(evidence=evidence)
    verifier = DockerGVisorRuntimeVerifier(inspector)

    with pytest.raises(
        RuntimeVerificationError,
        match="invalid evidence",
    ):
        verifier.verify(make_profile())


def test_verifier_rejects_firecracker_profile():
    inspector = FakeInspector(make_evidence())
    verifier = DockerGVisorRuntimeVerifier(inspector)
    profile = make_profile(isolation_backend="firecracker")

    with pytest.raises(
        RuntimeVerificationError,
        match="only the gvisor backend",
    ):
        verifier.verify(profile)

    assert inspector.calls == 0


def test_verifier_rejects_invalid_profile_type():
    inspector = FakeInspector(make_evidence())
    verifier = DockerGVisorRuntimeVerifier(inspector)

    with pytest.raises(TypeError, match="ExecutionEnvironmentProfile"):
        verifier.verify(object())


def test_verifier_revalidates_mutated_profile():
    profile = make_profile()
    object.__setattr__(profile, "read_only_root", False)

    inspector = FakeInspector(make_evidence())
    verifier = DockerGVisorRuntimeVerifier(inspector)

    with pytest.raises(ValueError, match="read-only"):
        verifier.verify(profile)

    assert inspector.calls == 0


def test_verifier_rejects_inspector_without_inspect_method():
    with pytest.raises(TypeError, match="inspect method"):
        DockerGVisorRuntimeVerifier(object())


def test_inspector_failure_does_not_expose_raw_exception():
    inspector = FakeInspector(
        error=RuntimeError("private host path and credentials")
    )
    verifier = DockerGVisorRuntimeVerifier(inspector)

    with pytest.raises(DockerRuntimeUnavailableError) as captured:
        verifier.verify(make_profile())

    assert "private host path" not in str(captured.value)
    assert "credentials" not in str(captured.value)