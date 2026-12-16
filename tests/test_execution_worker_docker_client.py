
"""Tests for trusted local Docker client construction."""

import pytest

from framework.execution.worker import docker_client


class FakeSDKClient:
    def __init__(self):
        self.close_calls = 0

    def info(self):
        return {"ID": "daemon-test-001"}

    def version(self):
        return {"ApiVersion": "1.45"}

    def close(self):
        self.close_calls += 1


class FakeDockerModule:
    def __init__(self, client=None, error=None):
        self.client = client
        self.error = error
        self.calls = []

    def DockerClient(self, **kwargs):
        self.calls.append(kwargs)

        if self.error is not None:
            raise self.error

        return self.client


def test_factory_uses_explicit_local_socket_and_bounded_timeout(
    monkeypatch,
):
    fake_client = FakeSDKClient()
    fake_module = FakeDockerModule(client=fake_client)

    monkeypatch.setattr(docker_client.sys, "platform", "linux")
    monkeypatch.setattr(
        docker_client.importlib,
        "import_module",
        lambda name: fake_module,
    )

    result = docker_client.create_local_docker_client()

    assert type(result) is docker_client.LocalDockerClient
    assert result.endpoint == docker_client.LOCAL_DOCKER_SOCKET

    assert fake_module.calls == [
        {
            "base_url": "unix:///var/run/docker.sock",
            "version": "auto",
            "timeout": 5,
        }
    ]


def test_factory_returns_working_local_client_wrapper(monkeypatch):
    fake_client = FakeSDKClient()
    fake_module = FakeDockerModule(client=fake_client)

    monkeypatch.setattr(docker_client.sys, "platform", "linux")
    monkeypatch.setattr(
        docker_client.importlib,
        "import_module",
        lambda name: fake_module,
    )

    result = docker_client.create_local_docker_client()

    assert result.info() == {"ID": "daemon-test-001"}
    assert result.version() == {"ApiVersion": "1.45"}


def test_factory_does_not_import_sdk_on_non_linux_platform(
    monkeypatch,
):
    import_calls = []

    def unexpected_import(name):
        import_calls.append(name)
        raise AssertionError("Docker SDK import must not occur.")

    monkeypatch.setattr(docker_client.sys, "platform", "win32")
    monkeypatch.setattr(
        docker_client.importlib,
        "import_module",
        unexpected_import,
    )

    with pytest.raises(RuntimeError, match="requires a Linux host"):
        docker_client.create_local_docker_client()

    assert import_calls == []


def test_factory_rejects_missing_docker_sdk(monkeypatch):
    monkeypatch.setattr(docker_client.sys, "platform", "linux")

    def missing_sdk(name):
        raise ModuleNotFoundError("docker SDK is unavailable")

    monkeypatch.setattr(
        docker_client.importlib,
        "import_module",
        missing_sdk,
    )

    with pytest.raises(
        RuntimeError,
        match="optional Docker SDK is not installed",
    ):
        docker_client.create_local_docker_client()


def test_factory_rejects_sdk_without_docker_client_factory(
    monkeypatch,
):
    class IncompleteDockerModule:
        pass

    monkeypatch.setattr(docker_client.sys, "platform", "linux")
    monkeypatch.setattr(
        docker_client.importlib,
        "import_module",
        lambda name: IncompleteDockerModule(),
    )

    with pytest.raises(
        RuntimeError,
        match="does not expose DockerClient",
    ):
        docker_client.create_local_docker_client()


def test_factory_sanitizes_sdk_initialization_errors(monkeypatch):
    fake_module = FakeDockerModule(
        error=OSError("private socket path and credentials")
    )

    monkeypatch.setattr(docker_client.sys, "platform", "linux")
    monkeypatch.setattr(
        docker_client.importlib,
        "import_module",
        lambda name: fake_module,
    )

    with pytest.raises(
        RuntimeError,
        match="Unable to create the local Docker client",
    ) as captured:
        docker_client.create_local_docker_client()

    assert "private socket path" not in str(captured.value)
    assert "credentials" not in str(captured.value)


def test_factory_rejects_invalid_sdk_client_and_closes_it(
    monkeypatch,
):
    class InvalidSDKClient:
        def __init__(self):
            self.close_calls = 0

        def close(self):
            self.close_calls += 1

    invalid_client = InvalidSDKClient()
    fake_module = FakeDockerModule(client=invalid_client)

    monkeypatch.setattr(docker_client.sys, "platform", "linux")
    monkeypatch.setattr(
        docker_client.importlib,
        "import_module",
        lambda name: fake_module,
    )

    with pytest.raises(
        RuntimeError,
        match="Docker SDK returned an invalid client",
    ):
        docker_client.create_local_docker_client()

    assert invalid_client.close_calls == 1


def test_factory_rejects_sdk_client_without_close_method(
    monkeypatch,
):
    class InvalidSDKClient:
        pass

    fake_module = FakeDockerModule(client=InvalidSDKClient())

    monkeypatch.setattr(docker_client.sys, "platform", "linux")
    monkeypatch.setattr(
        docker_client.importlib,
        "import_module",
        lambda name: fake_module,
    )

    with pytest.raises(
        RuntimeError,
        match="Docker SDK returned an invalid client",
    ):
        docker_client.create_local_docker_client()


def test_local_client_close_delegates_to_sdk_client():
    fake_client = FakeSDKClient()

    local_client = docker_client.LocalDockerClient(
        fake_client,
        endpoint=docker_client.LOCAL_DOCKER_SOCKET,
    )

    local_client.close()

    assert fake_client.close_calls == 1


def test_local_client_close_supports_client_without_close_method():
    class ClientWithoutClose:
        def info(self):
            return {}

        def version(self):
            return {}

    local_client = docker_client.LocalDockerClient(
        ClientWithoutClose(),
        endpoint=docker_client.LOCAL_DOCKER_SOCKET,
    )

    local_client.close()
