
"""Tests for PRAMAN's controlled execution worker runner."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from framework.execution.worker.models import (
    WorkerExecutionRequest,
    WorkerExecutionResult,
    WorkerExecutionStatus,
)
from framework.execution.worker.runner import WorkerRunner

from tests.test_execution_authorization import (
    ENVIRONMENT_PROFILE,
    build_worker_request_inputs,
)


class FakeExecutionBackend:
    """Deterministic backend for testing runner orchestration."""

    backend_name = "gvisor"
    backend_version = "1.0.0"

    def __init__(self, result=None):
        self.result = result
        self.received_request = None
        self.call_count = 0

    def execute(self, request):
        self.call_count += 1
        self.received_request = request
        return self.result


def make_result(execution_id):
    started_at = datetime(
        2026, 12, 13, 7, 0, tzinfo=timezone.utc
    )

    return WorkerExecutionResult(
        execution_id=execution_id,
        status=WorkerExecutionStatus.PASSED,
        started_at=started_at,
        finished_at=started_at + timedelta(seconds=2),
        duration_ms=2000,
        exit_code=0,
        passed_count=3,
        failed_count=0,
        skipped_count=0,
    )


def build_request(tmp_path):
    authorization, source_snapshot = build_worker_request_inputs(
        tmp_path,
    )

    request = WorkerExecutionRequest(
        authorization=authorization,
        source_snapshot=source_snapshot,
        environment_profile=ENVIRONMENT_PROFILE,
    )

    return request


def test_runner_dispatches_request_and_returns_validated_result(
    tmp_path,
):
    request = build_request(tmp_path)
    execution_id = request.authorization.consumption.execution_id

    backend = FakeExecutionBackend(
        result=make_result(execution_id),
    )

    runner = WorkerRunner(backend)
    result = runner.run(request)

    assert result.execution_id == execution_id
    assert result.status is WorkerExecutionStatus.PASSED
    assert result.passed_count == 3

    assert backend.call_count == 1
    assert backend.received_request is not request


def test_runner_rejects_backend_with_wrong_name(tmp_path):
    request = build_request(tmp_path)

    backend = FakeExecutionBackend(
        result=make_result(
            request.authorization.consumption.execution_id,
        ),
    )
    backend.backend_name = "firecracker"

    runner = WorkerRunner(backend)

    with pytest.raises(
        PermissionError,
        match="does not match the approved profile",
    ):
        runner.run(request)

    assert backend.call_count == 0


def test_runner_rejects_backend_with_wrong_version(tmp_path):
    request = build_request(tmp_path)

    backend = FakeExecutionBackend(
        result=make_result(
            request.authorization.consumption.execution_id,
        ),
    )
    backend.backend_version = "9.9"

    runner = WorkerRunner(backend)

    with pytest.raises(
        PermissionError,
        match="version does not match",
    ):
        runner.run(request)

    assert backend.call_count == 0


def test_runner_rejects_result_for_another_execution(tmp_path):
    request = build_request(tmp_path)

    other_execution_id = (
        "00000000-0000-4000-8000-000000000001"
    )

    backend = FakeExecutionBackend(
        result=make_result(other_execution_id),
    )

    runner = WorkerRunner(backend)

    with pytest.raises(
        PermissionError,
        match="does not match the authorized execution",
    ):
        runner.run(request)

    assert backend.call_count == 1


def test_runner_rejects_backend_returning_wrong_type(tmp_path):
    request = build_request(tmp_path)
    backend = FakeExecutionBackend(result={"status": "passed"})

    runner = WorkerRunner(backend)

    with pytest.raises(
        TypeError,
        match="exact WorkerExecutionResult",
    ):
        runner.run(request)


def test_runner_rejects_backend_returning_none(tmp_path):
    request = build_request(tmp_path)
    backend = FakeExecutionBackend(result=None)

    runner = WorkerRunner(backend)

    with pytest.raises(
        TypeError,
        match="exact WorkerExecutionResult",
    ):
        runner.run(request)


def test_runner_rejects_wrong_request_type():
    backend = FakeExecutionBackend()
    runner = WorkerRunner(backend)

    with pytest.raises(
        TypeError,
        match="exact WorkerExecutionRequest",
    ):
        runner.run(object())


def test_runner_revalidates_backend_result(tmp_path):
    request = build_request(tmp_path)
    execution_id = request.authorization.consumption.execution_id

    invalid_result = make_result(execution_id)

    # Simulate a backend bypassing frozen dataclass protections.
    object.__setattr__(invalid_result, "passed_count", True)

    backend = FakeExecutionBackend(result=invalid_result)
    runner = WorkerRunner(backend)

    with pytest.raises(
        TypeError,
        match="passed_count",
    ):
        runner.run(request)


def test_runner_propagates_backend_failure(tmp_path):
    request = build_request(tmp_path)

    class FailingBackend(FakeExecutionBackend):
        def execute(self, request):
            self.call_count += 1
            raise RuntimeError("backend failure")

    backend = FailingBackend()
    runner = WorkerRunner(backend)

    with pytest.raises(RuntimeError, match="backend failure"):
        runner.run(request)

    assert backend.call_count == 1
