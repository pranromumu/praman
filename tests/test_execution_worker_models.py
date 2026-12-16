
"""Tests for PRAMAN worker execution data contracts."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from framework.execution.worker.models import (
    MAX_DURATION_MS,
    MAX_TEST_COUNT,
    WorkerExecutionResult,
    WorkerExecutionStatus,
)


STARTED_AT = datetime(2026, 12, 13, 9, 0, tzinfo=timezone.utc)
FINISHED_AT = STARTED_AT + timedelta(seconds=2)


def make_result(**overrides):
    values = {
        "execution_id": str(uuid4()),
        "status": WorkerExecutionStatus.PASSED,
        "started_at": STARTED_AT,
        "finished_at": FINISHED_AT,
        "duration_ms": 2000,
        "exit_code": 0,
        "passed_count": 1,
        "failed_count": 0,
        "skipped_count": 0,
        "error_code": None,
    }
    values.update(overrides)
    return WorkerExecutionResult(**values)


def test_valid_passed_result_is_accepted():
    result = make_result()

    assert result.status is WorkerExecutionStatus.PASSED
    assert result.exit_code == 0
    assert result.passed_count == 1


def test_valid_failed_result_is_accepted():
    result = make_result(
        status=WorkerExecutionStatus.FAILED,
        exit_code=1,
        passed_count=2,
        failed_count=1,
    )

    assert result.status is WorkerExecutionStatus.FAILED
    assert result.failed_count == 1


@pytest.mark.parametrize(
    "status",
    [
        WorkerExecutionStatus.TIMED_OUT,
        WorkerExecutionStatus.INFRASTRUCTURE_FAILED,
        WorkerExecutionStatus.SECURITY_FAILED,
        WorkerExecutionStatus.CANCELLED,
    ],
)
def test_non_passed_infrastructure_outcomes_are_accepted(status):
    result = make_result(
        status=status,
        exit_code=None,
        error_code="worker_failure",
    )

    assert result.status is status
    assert result.exit_code is None


def test_execution_id_must_be_a_uuid():
    with pytest.raises(ValueError, match="valid UUID"):
        make_result(execution_id="not-a-uuid")


def test_execution_id_must_use_canonical_lowercase_format():
    with pytest.raises(ValueError, match="canonical lowercase"):
        make_result(execution_id=str(uuid4()).upper())


def test_status_must_be_exact_enum_type():
    with pytest.raises(TypeError, match="WorkerExecutionStatus"):
        make_result(status="passed")


def test_started_at_must_be_timezone_aware():
    with pytest.raises(ValueError, match="timezone-aware"):
        make_result(started_at=datetime(2026, 12, 13, 9, 0))


def test_timestamps_must_use_utc():
    non_utc = datetime(
        2026, 12, 13, 17, 0,
        tzinfo=timezone(timedelta(hours=8)),
    )

    with pytest.raises(ValueError, match="must use UTC"):
        make_result(started_at=non_utc)


def test_finished_at_must_not_precede_started_at():
    with pytest.raises(ValueError, match="earlier"):
        make_result(
            started_at=FINISHED_AT,
            finished_at=STARTED_AT,
        )


def test_duration_must_be_an_integer():
    with pytest.raises(TypeError, match="integer"):
        make_result(duration_ms=True)


@pytest.mark.parametrize(
    "duration",
    [-1, MAX_DURATION_MS + 1],
)
def test_duration_must_stay_within_bounds(duration):
    with pytest.raises(ValueError, match="duration_ms"):
        make_result(duration_ms=duration)


def test_exit_code_must_be_within_byte_range():
    with pytest.raises(ValueError, match="between 0 and 255"):
        make_result(exit_code=256)


def test_exit_code_rejects_boolean():
    with pytest.raises(TypeError, match="integer or None"):
        make_result(exit_code=True)


@pytest.mark.parametrize(
    "field",
    ["passed_count", "failed_count", "skipped_count"],
)
def test_test_counts_reject_boolean(field):
    with pytest.raises(TypeError, match="must be an integer"):
        make_result(**{field: True})


@pytest.mark.parametrize(
    "field",
    ["passed_count", "failed_count", "skipped_count"],
)
def test_test_counts_must_stay_within_bounds(field):
    with pytest.raises(ValueError, match="must be between 0 and"):
        make_result(**{field: MAX_TEST_COUNT + 1})


def test_combined_test_counts_must_stay_within_bounds():
    with pytest.raises(ValueError, match="Combined test counts"):
        make_result(
            passed_count=MAX_TEST_COUNT,
            failed_count=1,
        )


def test_passed_result_requires_zero_exit_code():
    with pytest.raises(ValueError, match="exit_code 0"):
        make_result(exit_code=1)


def test_passed_result_cannot_contain_failed_tests():
    with pytest.raises(ValueError, match="cannot report failed"):
        make_result(failed_count=1)


def test_passed_result_cannot_contain_error_code():
    with pytest.raises(ValueError, match="cannot have an error_code"):
        make_result(error_code="worker_failure")


def test_non_passed_result_cannot_have_zero_exit_code():
    with pytest.raises(ValueError, match="cannot have exit_code 0"):
        make_result(
            status=WorkerExecutionStatus.FAILED,
            exit_code=0,
        )


def test_error_code_must_be_a_lowercase_identifier():
    with pytest.raises(ValueError, match="lowercase identifier"):
        make_result(
            status=WorkerExecutionStatus.FAILED,
            exit_code=1,
            error_code="Worker Failure",
        )

def test_error_code_rejects_non_string_values():
    with pytest.raises(TypeError, match="string or None"):
        make_result(
            status=WorkerExecutionStatus.FAILED,
            exit_code=1,
            error_code=123,
        )


def test_result_is_immutable():
    result = make_result()

    with pytest.raises(AttributeError):
        result.duration_ms = 3000
