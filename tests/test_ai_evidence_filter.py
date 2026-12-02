
"""Tests for privacy-first AI evidence filtering."""

from copy import deepcopy

import pytest

from framework.ai.evidence_filter import (
    _filter_event,
    build_ai_evidence,
)
from framework.config.ai_settings import AISettings


def _settings(**overrides):
    values = {
        "ENABLED": True,
        "MODEL": "gpt-test-model",
        "ALLOW_EXTERNAL_DATA": True,
        "MAX_EVIDENCE_EVENTS": 20,
    }
    values.update(overrides)
    return AISettings(**values)


def _report(tests):
    return {
        "summary": {
            "total": 999,
            "passed": 999,
            "failed": 999,
            "skipped": 999,
        },
        "exit_status": 1,
        "metadata": {"secret": "metadata-secret"},
        "tests": tests,
    }


def _failed_test(**overrides):
    result = {
        "test_id": "private-test-id",
        "outcome": "failed",
        "duration_seconds": 1.23456,
        "failure_details": "private traceback",
        "failure_message": "private failure message",
        "screenshot_path": "private-screenshot.png",
        "evidence": {
            "events": [],
            "dropped_events": 0,
        },
    }
    result.update(overrides)
    return result


def test_settings_must_be_ai_settings_instance():
    with pytest.raises(TypeError):
        build_ai_evidence(_report([]), settings=None)


def test_ai_disabled_rejects_evidence_building():
    settings = AISettings()

    with pytest.raises(ValueError, match="disabled"):
        build_ai_evidence(_report([]), settings)


def test_external_data_sharing_must_be_explicitly_enabled():
    with pytest.raises(ValueError):
        AISettings(
            ENABLED=True,
            MODEL="gpt-test-model",
            ALLOW_EXTERNAL_DATA=False,
        )


def test_report_root_must_be_dictionary():
    with pytest.raises(ValueError, match="dictionary"):
        build_ai_evidence([], _settings())


def test_report_must_contain_tests_list():
    with pytest.raises(ValueError, match="tests"):
        build_ai_evidence({"tests": "invalid"}, _settings())


def test_only_failed_tests_are_included():
    report = _report([
        {"outcome": "passed"},
        {"outcome": "skipped"},
        _failed_test(),
    ])

    result = build_ai_evidence(report, _settings())

    assert result["failed_test_count"] == 1
    assert len(result["failed_tests"]) == 1
    assert result["failed_tests"][0]["outcome"] == "failed"


def test_summary_is_recomputed_from_recognized_test_outcomes():
    report = _report([
        {"outcome": "passed"},
        {"outcome": "failed"},
        {"outcome": "skipped"},
        {"outcome": "unknown"},
        {"outcome": ["failed"]},
        "malformed-test",
    ])

    result = build_ai_evidence(report, _settings())

    assert result["summary"] == {
        "total": 3,
        "passed": 1,
        "failed": 1,
        "skipped": 1,
    }


def test_sensitive_report_fields_are_excluded():
    report = _report([
        _failed_test(
            test_id="SENSITIVE_TEST_ID_123",
            failure_details="SENSITIVE_TRACEBACK_456",
            failure_message="SENSITIVE_FAILURE_789",
            screenshot_path="SENSITIVE_SCREENSHOT_012",
            environment={"secret": "SENSITIVE_ENV_345"},
            url="https://private.example/path",
            evidence={
                "events": [{
                    "source": "api",
                    "event": "request_failed",
                    "url": "https://private.example/?token=SENSITIVE_URL_678",
                    "message": "SENSITIVE_EVENT_MESSAGE_901",
                    "timestamp": "SENSITIVE_TIMESTAMP_234",
                    "method": "POST",
                    "error_type": "ConnectionError",
                }],
                "dropped_events": 0,
            },
        )
    ])

    result = build_ai_evidence(report, _settings())
    serialized = repr(result)

    forbidden_values = [
        "SENSITIVE_TEST_ID_123",
        "SENSITIVE_TRACEBACK_456",
        "SENSITIVE_FAILURE_789",
        "SENSITIVE_SCREENSHOT_012",
        "SENSITIVE_ENV_345",
        "SENSITIVE_URL_678",
        "SENSITIVE_EVENT_MESSAGE_901",
        "SENSITIVE_TIMESTAMP_234",
        "private.example",
    ]

    for value in forbidden_values:
        assert value not in serialized

    assert result["failed_tests"] == [{
        "outcome": "failed",
        "duration_seconds": 1.235,
        "evidence": [{
            "source": "api",
            "event": "request_failed",
            "method": "POST",
            "error_type": "ConnectionError",
        }],
        "evidence_dropped_events": 0,
    }]


@pytest.mark.parametrize(
    ("event", "expected"),
    [
        (
            {
                "source": "browser",
                "event": "console",
                "error_type": "error",
                "message": "private message",
                "url": "https://private.example",
            },
            {
                "source": "browser",
                "event": "console",
                "error_type": "error",
            },
        ),
        (
            {
                "source": "browser",
                "event": "page_error",
                "error_type": "TypeError",
                "message": "private message",
            },
            {
                "source": "browser",
                "event": "page_error",
                "error_type": "TypeError",
            },
        ),
        (
            {
                "source": "browser",
                "event": "request_failed",
                "method": "get",
                "url": "https://private.example",
                "message": "private message",
            },
            {
                "source": "browser",
                "event": "request_failed",
                "method": "GET",
            },
        ),
        (
            {
                "source": "browser",
                "event": "http_error",
                "method": "post",
                "status": 503,
                "url": "https://private.example",
            },
            {
                "source": "browser",
                "event": "http_error",
                "method": "POST",
                "status": 503,
            },
        ),
        (
            {
                "source": "api",
                "event": "request_failed",
                "method": "GET",
                "duration_ms": 12.3456,
                "error_type": "TimeoutError",
                "message": "private message",
            },
            {
                "source": "api",
                "event": "request_failed",
                "method": "GET",
                "duration_ms": 12.346,
                "error_type": "TimeoutError",
            },
        ),
        (
            {
                "source": "api",
                "event": "response",
                "method": "GET",
                "status": 200,
                "duration_ms": 4.5678,
                "url": "https://private.example",
            },
            {
                "source": "api",
                "event": "response",
                "method": "GET",
                "status": 200,
                "duration_ms": 4.568,
            },
        ),
    ],
)
def test_known_events_keep_only_approved_fields(event, expected):
    assert _filter_event(event) == expected


@pytest.mark.parametrize(
    "event",
    [
        None,
        "not-an-event",
        [],
        {},
        {"source": [], "event": "console"},
        {"source": "browser", "event": []},
        {"source": "unknown", "event": "console"},
        {"source": "browser", "event": "unknown"},
        {"source": "api", "event": "console"},
        {"source": "unknown", "event": "unknown"},
    ],
)
def test_invalid_or_unknown_events_are_rejected(event):
    assert _filter_event(event) is None


@pytest.mark.parametrize(
    "error_type",
    [
        None,
        {},
        [],
        "warning message",
        "123Error",
        "Error!",
        "A" * 65,
    ],
)
def test_console_events_reject_invalid_error_types(error_type):
    event = {
        "source": "browser",
        "event": "console",
        "error_type": error_type,
    }

    assert _filter_event(event) is None


def test_console_events_accept_only_warning_or_error():
    for error_type in ("warning", "error"):
        result = _filter_event({
            "source": "browser",
            "event": "console",
            "error_type": error_type,
        })
        assert result["error_type"] == error_type

    assert _filter_event({
        "source": "browser",
        "event": "console",
        "error_type": "info",
    }) is None


def test_error_type_must_be_bounded_identifier():
    result = _filter_event({
        "source": "api",
        "event": "request_failed",
        "error_type": "ConnectionError",
    })

    assert result["error_type"] == "ConnectionError"

    result = _filter_event({
        "source": "api",
        "event": "request_failed",
        "error_type": "private error message",
    })

    assert "error_type" not in result


def test_only_valid_http_methods_are_included():
    event = {
        "source": "api",
        "event": "response",
        "method": "TRACE",
        "status": 200,
    }

    result = _filter_event(event)

    assert "method" not in result
    assert result["status"] == 200


@pytest.mark.parametrize(
    "status",
    [True, False, 99, 600, -1, "200", None],
)
def test_invalid_http_status_is_excluded(status):
    result = _filter_event({
        "source": "api",
        "event": "response",
        "status": status,
    })

    assert "status" not in result


@pytest.mark.parametrize(
    "duration",
    [True, False, -1, float("nan"), float("inf"), "12", None],
)
def test_invalid_event_duration_is_excluded(duration):
    result = _filter_event({
        "source": "api",
        "event": "response",
        "duration_ms": duration,
    })

    assert "duration_ms" not in result


@pytest.mark.parametrize(
    "duration",
    [True, False, -1, float("nan"), float("inf"), "12", None],
)
def test_invalid_test_duration_is_excluded(duration):
    result = build_ai_evidence(
        _report([_failed_test(duration_seconds=duration)]),
        _settings(),
    )

    assert "duration_seconds" not in result["failed_tests"][0]


def test_boolean_duration_and_status_are_not_accepted():
    result = _filter_event({
        "source": "api",
        "event": "response",
        "duration_ms": True,
        "status": True,
    })

    assert "duration_ms" not in result
    assert "status" not in result


def test_evidence_event_limit_is_global_across_failed_tests():
    report = _report([
        _failed_test(evidence={
            "events": [
                {"source": "api", "event": "response", "status": 200},
                {"source": "api", "event": "response", "status": 201},
            ],
            "dropped_events": 0,
        }),
        _failed_test(evidence={
            "events": [
                {"source": "api", "event": "response", "status": 202},
                {"source": "api", "event": "response", "status": 203},
            ],
            "dropped_events": 0,
        }),
    ])

    result = build_ai_evidence(
        report,
        _settings(MAX_EVIDENCE_EVENTS=2),
    )

    total_events = sum(
        len(test.get("evidence", []))
        for test in result["failed_tests"]
    )

    assert total_events == 2


def test_failed_test_records_are_limited_to_fifty():
    report = _report([
        _failed_test() for _ in range(55)
    ])

    result = build_ai_evidence(report, _settings())

    assert result["failed_test_count"] == 55
    assert len(result["failed_tests"]) == 50
    assert result["failed_tests_truncated"] is True


def test_failed_test_truncation_is_false_when_all_are_included():
    result = build_ai_evidence(
        _report([_failed_test()]),
        _settings(),
    )

    assert result["failed_tests_truncated"] is False


@pytest.mark.parametrize(
    "dropped_events",
    [True, False, -1, 1.5, "5", None],
)
def test_invalid_dropped_event_counts_are_excluded(dropped_events):
    result = build_ai_evidence(
        _report([
            _failed_test(evidence={
                "events": [],
                "dropped_events": dropped_events,
            })
        ]),
        _settings(),
    )

    assert "evidence_dropped_events" not in result["failed_tests"][0]


def test_valid_dropped_event_count_is_included():
    result = build_ai_evidence(
        _report([
            _failed_test(evidence={
                "events": [],
                "dropped_events": 7,
            })
        ]),
        _settings(),
    )

    assert result["failed_tests"][0]["evidence_dropped_events"] == 7


def test_malformed_evidence_section_is_ignored():
    result = build_ai_evidence(
        _report([
            _failed_test(evidence="invalid"),
        ]),
        _settings(),
    )

    assert result["failed_tests"] == [{
        "outcome": "failed",
        "duration_seconds": 1.235,
    }]


def test_malformed_event_list_is_ignored():
    result = build_ai_evidence(
        _report([
            _failed_test(evidence={
                "events": "not-a-list",
                "dropped_events": 0,
            })
        ]),
        _settings(),
    )

    assert "evidence" not in result["failed_tests"][0]
    assert result["failed_tests"][0]["evidence_dropped_events"] == 0


def test_unhashable_outcome_does_not_crash_filter():
    report = _report([
        {"outcome": []},
        {"outcome": {}},
        _failed_test(),
    ])

    result = build_ai_evidence(report, _settings())

    assert result["summary"]["failed"] == 1
    assert len(result["failed_tests"]) == 1


def test_original_report_is_not_modified():
    report = _report([
        _failed_test(evidence={
            "events": [{
                "source": "api",
                "event": "response",
                "method": "get",
                "status": 200,
                "url": "https://private.example",
            }],
            "dropped_events": 2,
        })
    ])

    original = deepcopy(report)

    build_ai_evidence(report, _settings())

    assert report == original


def test_output_contains_only_approved_top_level_fields():
    result = build_ai_evidence(
        _report([_failed_test()]),
        _settings(),
    )

    assert set(result) == {
        "summary",
        "failed_test_count",
        "failed_tests_truncated",
        "failed_tests",
    }


def test_output_contains_only_approved_failed_test_fields():
    result = build_ai_evidence(
        _report([_failed_test()]),
        _settings(),
    )

    assert set(result["failed_tests"][0]).issubset({
        "outcome",
        "duration_seconds",
        "evidence",
        "evidence_dropped_events",
    })


def test_dropped_event_count_at_maximum_is_included():
    result = build_ai_evidence(
        _report([
            _failed_test(evidence={
                "events": [],
                "dropped_events": 1_000_000,
            })
        ]),
        _settings(),
    )

    assert (
        result["failed_tests"][0]["evidence_dropped_events"]
        == 1_000_000
    )


def test_dropped_event_count_above_maximum_is_excluded():
    result = build_ai_evidence(
        _report([
            _failed_test(evidence={
                "events": [],
                "dropped_events": 1_000_001,
            })
        ]),
        _settings(),
    )

    assert (
        "evidence_dropped_events"
        not in result["failed_tests"][0]
    )
