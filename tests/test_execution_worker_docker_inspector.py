
"""Tests for the Docker SDK runtime inspection adapter."""

from dataclasses import FrozenInstanceError

import pytest

from framework.execution.worker.docker_client import (
    LOCAL_DOCKER_SOCKET,
    LocalDockerClient,
)
from framework.execution.worker.docker_inspector import (
    DockerSDKRuntimeInspector,
    HostGVisorRuntimeEvidence,
)


DEFAULT_RUNTIME_PATH = "/usr/bin/runsc"


def make_docker_info(**overrides):
    values = {
        "ID": "daemon-test-001",
        "Runtimes": {
            "runc": {"path": "/usr/bin/runc"},
            "runsc": {"path": DEFAULT_RUNTIME_PATH},
        },
    }
    values.update(overrides)
    return values


def make_version_info(**overrides):
    values = {
        "ApiVersion": "1.45",
        "Version": "28.0.0",
    }
    values.update(overrides)
    return values


_UNSET = object()


class FakeDockerClient:
    def __init__(
        self,
        info=_UNSET,
        version=_UNSET,
        error=None,
    ):
        self.info_result = (
            make_docker_info() if info is _UNSET else info
        )
        self.version_result = (
            make_version_info() if version is _UNSET else version
        )
        self.error = error
        self.info_calls = 0
        self.version_calls = 0

    def info(self):
        self.info_calls += 1

        if self.error is not None:
            raise self.error

        return self.info_result

    def version(self):
        self.version_calls += 1

        if self.error is not None:
            raise self.error

        return self.version_result


class FakeHostInspector:
    def __init__(
        self,
        evidence=None,
        error=None,
        *,
        gvisor_version="1.0.0",
    ):
        self.evidence = evidence
        self.gvisor_version = gvisor_version
        self.error = error
        self.calls = 0
        self.daemon_ids = []
        self.runtime_paths = []

    def inspect(self, docker_daemon_id, runtime_path):
        self.calls += 1
        self.daemon_ids.append(docker_daemon_id)
        self.runtime_paths.append(runtime_path)

        if self.error is not None:
            raise self.error

        if self.evidence is not None:
            return self.evidence

        return HostGVisorRuntimeEvidence(
            docker_daemon_id=docker_daemon_id,
            runtime_path=runtime_path,
            gvisor_version=self.gvisor_version,
        )


def make_local_docker_client(client=None):
    if client is None:
        client = FakeDockerClient()

    return LocalDockerClient(
        client,
        endpoint=LOCAL_DOCKER_SOCKET,
    )


def make_inspector(docker=None, host=None):
    if docker is None:
        docker = FakeDockerClient()

    if host is None:
        host = FakeHostInspector()

    return (
        DockerSDKRuntimeInspector(
            make_local_docker_client(docker),
            host,
        ),
        docker,
        host,
    )


def test_docker_adapter_collects_valid_runtime_evidence():
    inspector, docker, host = make_inspector()

    evidence = inspector.inspect()

    assert evidence.docker_daemon_id == "daemon-test-001"
    assert evidence.docker_api_version == "1.45"
    assert evidence.registered_runtimes == ("runc", "runsc")
    assert evidence.runtime_path == DEFAULT_RUNTIME_PATH
    assert evidence.gvisor_version == "1.0.0"

    assert docker.info_calls == 1
    assert docker.version_calls == 1
    assert host.calls == 1
    assert host.daemon_ids == ["daemon-test-001"]
    assert host.runtime_paths == [DEFAULT_RUNTIME_PATH]


def test_docker_adapter_accepts_matching_host_evidence():
    docker = FakeDockerClient()
    host = FakeHostInspector(
        evidence=HostGVisorRuntimeEvidence(
            docker_daemon_id="daemon-test-001",
            runtime_path=DEFAULT_RUNTIME_PATH,
            gvisor_version="release-20261116.0",
        )
    )

    inspector, _, _ = make_inspector(docker, host)

    evidence = inspector.inspect()

    assert evidence.gvisor_version == "release-20261116.0"
    assert evidence.runtime_path == DEFAULT_RUNTIME_PATH


def test_docker_adapter_rejects_mismatched_daemon_identity():
    docker = FakeDockerClient()
    host = FakeHostInspector(
        evidence=HostGVisorRuntimeEvidence(
            docker_daemon_id="different-daemon",
            runtime_path=DEFAULT_RUNTIME_PATH,
            gvisor_version="1.0.0",
        )
    )

    inspector, _, _ = make_inspector(docker, host)

    with pytest.raises(RuntimeError, match="different daemons"):
        inspector.inspect()


def test_docker_adapter_rejects_mismatched_runtime_path():
    docker = FakeDockerClient()
    host = FakeHostInspector(
        evidence=HostGVisorRuntimeEvidence(
            docker_daemon_id="daemon-test-001",
            runtime_path="/opt/other/runsc",
            gvisor_version="1.0.0",
        )
    )

    inspector, _, _ = make_inspector(docker, host)

    with pytest.raises(RuntimeError):
        inspector.inspect()


def test_docker_adapter_rejects_missing_runsc_registration():
    docker = FakeDockerClient(
        info=make_docker_info(
            Runtimes={"runc": {"path": "/usr/bin/runc"}}
        )
    )
    inspector, _, host = make_inspector(docker)

    with pytest.raises(RuntimeError, match="runsc"):
        inspector.inspect()

    assert host.calls == 0


@pytest.mark.parametrize(
    "runtime_config",
    [
        None,
        [],
        "invalid",
        {},
        {"path": "runsc"},
        {"path": "../runsc"},
        {"path": "/usr/bin/../runsc"},
        {"path": "//usr/bin/runsc"},
        {"path": "/usr/bin/runsc", "runtimeArgs": ["--debug"]},
        {"path": "/usr/bin/runsc", "runtimeArgs": "invalid"},
    ],
)
def test_docker_adapter_rejects_invalid_runsc_configuration(
    runtime_config,
):
    docker = FakeDockerClient(
        info=make_docker_info(
            Runtimes={
                "runc": {"path": "/usr/bin/runc"},
                "runsc": runtime_config,
            }
        )
    )
    inspector, _, host = make_inspector(docker)

    with pytest.raises(RuntimeError):
        inspector.inspect()

    assert host.calls == 0


@pytest.mark.parametrize(
    "info",
    [
        None,
        [],
        "invalid",
        {"ID": "daemon-test-001"},
        {"ID": "", "Runtimes": {"runsc": {}}},
        {"ID": "../invalid", "Runtimes": {"runsc": {}}},
        {"ID": "daemon-test-001", "Runtimes": None},
        {"ID": "daemon-test-001", "Runtimes": {}},
    ],
)
def test_docker_adapter_rejects_invalid_daemon_info(info):
    docker = FakeDockerClient(info=info)
    inspector, _, host = make_inspector(docker)

    with pytest.raises(RuntimeError):
        inspector.inspect()

    assert host.calls == 0


@pytest.mark.parametrize(
    "version",
    [
        None,
        [],
        "invalid",
        {},
        {"ApiVersion": ""},
        {"ApiVersion": "v1.45"},
        {"ApiVersion": "1.x"},
    ],
)
def test_docker_adapter_rejects_invalid_version_info(version):
    docker = FakeDockerClient(version=version)
    inspector, _, host = make_inspector(docker)

    with pytest.raises(RuntimeError):
        inspector.inspect()

    assert host.calls == 0


def test_docker_adapter_sanitizes_docker_client_errors():
    docker = FakeDockerClient(
        error=OSError("private socket path and credentials")
    )
    inspector, _, host = make_inspector(docker)

    with pytest.raises(
        RuntimeError,
        match="Docker daemon inspection failed",
    ) as captured:
        inspector.inspect()

    assert "private socket path" not in str(captured.value)
    assert "credentials" not in str(captured.value)
    assert host.calls == 0


def test_docker_adapter_sanitizes_host_inspector_errors():
    docker = FakeDockerClient()
    host = FakeHostInspector(
        error=OSError("private host path and credentials")
    )
    inspector, _, _ = make_inspector(docker, host)

    with pytest.raises(
        RuntimeError,
        match="Trusted host runtime inspection failed",
    ) as captured:
        inspector.inspect()

    assert "private host path" not in str(captured.value)
    assert "credentials" not in str(captured.value)


def test_docker_adapter_rejects_invalid_host_evidence_type():
    host = FakeHostInspector(evidence=object())
    inspector, _, _ = make_inspector(host=host)

    with pytest.raises(RuntimeError, match="invalid evidence"):
        inspector.inspect()


def test_docker_adapter_revalidates_mutated_host_evidence():
    evidence = HostGVisorRuntimeEvidence(
        docker_daemon_id="daemon-test-001",
        runtime_path=DEFAULT_RUNTIME_PATH,
        gvisor_version="1.0.0",
    )
    object.__setattr__(evidence, "gvisor_version", "../invalid")

    host = FakeHostInspector(evidence=evidence)
    inspector, _, _ = make_inspector(host=host)

    with pytest.raises(RuntimeError, match="invalid evidence"):
        inspector.inspect()


def test_docker_adapter_rejects_mutated_host_runtime_path():
    evidence = HostGVisorRuntimeEvidence(
        docker_daemon_id="daemon-test-001",
        runtime_path=DEFAULT_RUNTIME_PATH,
        gvisor_version="1.0.0",
    )
    object.__setattr__(evidence, "runtime_path", "../runsc")

    host = FakeHostInspector(evidence=evidence)
    inspector, _, _ = make_inspector(host=host)

    with pytest.raises(RuntimeError, match="invalid evidence"):
        inspector.inspect()


def test_host_evidence_is_immutable():
    evidence = HostGVisorRuntimeEvidence(
        docker_daemon_id="daemon-test-001",
        runtime_path=DEFAULT_RUNTIME_PATH,
        gvisor_version="1.0.0",
    )

    with pytest.raises(FrozenInstanceError):
        evidence.gvisor_version = "2.0.0"


@pytest.mark.parametrize(
    "daemon_id,runtime_path,version,error",
    [
        ("", DEFAULT_RUNTIME_PATH, "1.0.0", ValueError),
        (None, DEFAULT_RUNTIME_PATH, "1.0.0", TypeError),
        ("daemon-test-001", "", "1.0.0", ValueError),
        ("daemon-test-001", None, "1.0.0", TypeError),
        ("daemon-test-001", "runsc", "1.0.0", ValueError),
        ("daemon-test-001", "/usr/bin/../runsc", "1.0.0", ValueError),
        ("daemon-test-001", DEFAULT_RUNTIME_PATH, "", ValueError),
        ("daemon-test-001", DEFAULT_RUNTIME_PATH, None, TypeError),
        ("daemon-test-001", DEFAULT_RUNTIME_PATH, "../invalid", ValueError),
    ],
)
def test_host_evidence_rejects_invalid_fields(
    daemon_id,
    runtime_path,
    version,
    error,
):
    with pytest.raises(error):
        HostGVisorRuntimeEvidence(
            docker_daemon_id=daemon_id,
            runtime_path=runtime_path,
            gvisor_version=version,
        )


def test_docker_adapter_rejects_arbitrary_client():
    with pytest.raises(TypeError, match="LocalDockerClient"):
        DockerSDKRuntimeInspector(
            FakeDockerClient(),
            FakeHostInspector(),
        )


def test_docker_adapter_rejects_invalid_local_endpoint():
    client = make_local_docker_client()

    object.__setattr__(
        client,
        "_endpoint",
        "tcp://remote.example:2375",
    )

    with pytest.raises(ValueError, match="local Unix socket"):
        DockerSDKRuntimeInspector(
            client,
            FakeHostInspector(),
        )


def test_local_docker_client_rejects_remote_endpoint():
    with pytest.raises(
        ValueError,
        match="Only the local Docker Unix socket",
    ):
        LocalDockerClient(
            FakeDockerClient(),
            endpoint="tcp://remote.example:2375",
        )


def test_local_docker_client_rejects_client_without_info_method():
    with pytest.raises(TypeError, match="info method"):
        LocalDockerClient(
            object(),
            endpoint=LOCAL_DOCKER_SOCKET,
        )


def test_local_docker_client_rejects_client_without_version_method():
    class IncompleteDockerClient:
        def info(self):
            return make_docker_info()

    with pytest.raises(TypeError, match="version method"):
        LocalDockerClient(
            IncompleteDockerClient(),
            endpoint=LOCAL_DOCKER_SOCKET,
        )


def test_docker_adapter_rejects_host_inspector_without_inspect_method():
    with pytest.raises(TypeError, match="inspect method"):
        DockerSDKRuntimeInspector(
            make_local_docker_client(),
            object(),
        )