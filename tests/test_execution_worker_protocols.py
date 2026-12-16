
"""Tests for PRAMAN execution backend protocol contracts."""

from framework.execution.worker.protocols import (
    ExecutionBackendProtocol,
)


class CompleteBackend:
    @property
    def backend_name(self) -> str:
        return "test-backend"

    @property
    def backend_version(self) -> str:
        return "1.0"

    def execute(self, request):
        raise NotImplementedError


class MissingVersionBackend:
    @property
    def backend_name(self) -> str:
        return "test-backend"

    def execute(self, request):
        raise NotImplementedError


def test_complete_backend_satisfies_execution_backend_protocol():
    backend = CompleteBackend()

    assert isinstance(backend, ExecutionBackendProtocol)


def test_backend_missing_required_member_does_not_satisfy_protocol():
    backend = MissingVersionBackend()

    assert not isinstance(backend, ExecutionBackendProtocol)
