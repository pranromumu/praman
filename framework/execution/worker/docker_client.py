"""Trusted local Docker client construction.

The production factory connects only to the standard Linux Docker Unix
socket. It does not read Docker contexts or DOCKER_HOST configuration.

This module does not prove that Docker or gVisor is secure. It provides
a controlled local connection for PRAMAN's trusted backend wiring.
"""

from __future__ import annotations

import importlib
import sys
from typing import Any


LOCAL_DOCKER_SOCKET = "unix:///var/run/docker.sock"
DOCKER_CLIENT_TIMEOUT_SECONDS = 5


class LocalDockerClient:
    """A Docker client explicitly configured for the local Unix socket."""

    __slots__ = ("_client", "_endpoint")

    def __init__(
        self,
        client: object,
        *,
        endpoint: str,
    ) -> None:
        if endpoint != LOCAL_DOCKER_SOCKET:
            raise ValueError("Only the local Docker Unix socket is permitted.")

        if not callable(getattr(client, "info", None)):
            raise TypeError("Docker client must provide an info method.")

        if not callable(getattr(client, "version", None)):
            raise TypeError("Docker client must provide a version method.")

        self._client = client
        self._endpoint = endpoint

    @property
    def endpoint(self) -> str:
        """Return the fixed endpoint associated with this wrapper."""
        return self._endpoint

    def info(self) -> Any:
        """Return Docker daemon information."""
        return self._client.info()

    def version(self) -> Any:
        """Return Docker daemon version information."""
        return self._client.version()

    def close(self) -> None:
        """Close the underlying Docker client when supported."""
        close = getattr(self._client, "close", None)

        if callable(close):
            close()


def create_local_docker_client() -> LocalDockerClient:
    """Create a Docker SDK client connected only to the local Linux socket.

    The Docker SDK is imported lazily. No Docker context, environment-based
    endpoint, TCP endpoint, or SSH endpoint is consulted.
    """

    if sys.platform != "linux":
        raise RuntimeError(
            "The local Docker backend requires a Linux host."
        )

    try:
        docker_module = importlib.import_module("docker")
    except ImportError as exc:
        raise RuntimeError(
            "The optional Docker SDK is not installed."
        ) from exc

    docker_client_factory = getattr(
        docker_module,
        "DockerClient",
        None,
    )

    if not callable(docker_client_factory):
        raise RuntimeError(
            "The installed Docker SDK does not expose DockerClient."
        )

    try:
        client = docker_client_factory(
            base_url=LOCAL_DOCKER_SOCKET,
            version="auto",
            timeout=DOCKER_CLIENT_TIMEOUT_SECONDS,
        )
    except Exception as exc:
        raise RuntimeError(
            "Unable to create the local Docker client."
        ) from exc

    try:
        return LocalDockerClient(
            client,
            endpoint=LOCAL_DOCKER_SOCKET,
        )
    except (TypeError, ValueError) as exc:
        close = getattr(client, "close", None)

        if callable(close):
            try:
                close()
            except Exception:
                pass

        raise RuntimeError(
            "The Docker SDK returned an invalid client."
        ) from exc