
"""Privacy-first evidence filtering for AI-assisted analysis."""

import math
import re

from framework.config.ai_settings import AISettings


_ALLOWED_EVENTS = {
    ("browser", "console"),
    ("browser", "page_error"),
    ("browser", "request_failed"),
    ("browser", "http_error"),
    ("api", "request_failed"),
    ("api", "response"),
}

_ALLOWED_METHODS = {
    "GET",
    "POST",
    "PUT",
    "PATCH",
    "DELETE",
    "HEAD",
    "OPTIONS",
}

_ALLOWED_OUTCOMES = {"passed", "failed", "skipped"}
_ALLOWED_CONSOLE_TYPES = {"warning", "error"}

_ERROR_TYPE_PATTERN = re.compile(r"[A-Za-z][A-Za-z0-9_.]{0,63}")

_MAX_FAILED_TESTS = 50
_MAX_DROPPED_EVENTS = 1_000_000


def _valid_non_negative_number(value) -> bool:
    """Return whether a value is a finite, non-negative number."""

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False

    try:
        return math.isfinite(value) and value >= 0
    except (OverflowError, TypeError):
        return False


def _valid_integer(value, minimum=0, maximum=None) -> bool:
    """Validate an integer without accepting booleans."""

    if isinstance(value, bool) or not isinstance(value, int):
        return False

    if value < minimum:
        return False

    if maximum is not None and value > maximum:
        return False

    return True


def _filter_error_type(value):
    """Allow only bounded identifier-like exception names."""

    if not isinstance(value, str):
        return None

    if not _ERROR_TYPE_PATTERN.fullmatch(value):
        return None

    return value


def _filter_event(event):
    """Return a minimal approved event, or None if it is unsafe."""

    if not isinstance(event, dict):
        return None

    source = event.get("source")
    event_name = event.get("event")

    if not isinstance(source, str) or not isinstance(event_name, str):
        return None

    if (source, event_name) not in _ALLOWED_EVENTS:
        return None

    filtered = {
        "source": source,
        "event": event_name,
    }

    method = event.get("method")

    if isinstance(method, str):
        normalized_method = method.upper()

        if normalized_method in _ALLOWED_METHODS:
            filtered["method"] = normalized_method

    status = event.get("status")

    if _valid_integer(status, minimum=100, maximum=599):
        filtered["status"] = status

    duration_ms = event.get("duration_ms")

    if _valid_non_negative_number(duration_ms):
        filtered["duration_ms"] = round(float(duration_ms), 3)

    error_type = _filter_error_type(event.get("error_type"))

    if error_type is not None:
        filtered["error_type"] = error_type

    if (source, event_name) == ("browser", "console"):
        console_type = event.get("error_type")

        if (
            not isinstance(console_type, str)
            or console_type not in _ALLOWED_CONSOLE_TYPES
        ):
            return None

        filtered["error_type"] = console_type

    allowed_fields = {
        ("browser", "console"): {"error_type"},
        ("browser", "page_error"): {"error_type"},
        ("browser", "request_failed"): {"method"},
        ("browser", "http_error"): {"method", "status"},
        ("api", "request_failed"): {
            "method",
            "duration_ms",
            "error_type",
        },
        ("api", "response"): {
            "method",
            "status",
            "duration_ms",
        },
    }

    permitted = allowed_fields[(source, event_name)]

    return {
        key: value
        for key, value in filtered.items()
        if key in {"source", "event"} or key in permitted
    }


def build_ai_evidence(
    report: dict,
    settings: AISettings,
) -> dict:
    """Build a minimal, privacy-filtered payload for AI analysis.

    The original report is never modified.

    Only failed test results are included. Raw failure details,
    failure messages, test IDs, URLs, timestamps, screenshots,
    and arbitrary diagnostic messages are always excluded.
    """

    if not isinstance(settings, AISettings):
        raise TypeError("settings must be an AISettings instance.")

    settings.validate()

    if not settings.ENABLED:
        raise ValueError("AI analysis is disabled.")

    if not settings.ALLOW_EXTERNAL_DATA:
        raise ValueError(
            "External data sharing has not been explicitly approved."
        )

    if not isinstance(report, dict):
        raise ValueError("The test report must be a dictionary.")

    tests = report.get("tests")

    if not isinstance(tests, list):
        raise ValueError("The test report has an invalid tests section.")

    counts = {
        "total": 0,
        "passed": 0,
        "failed": 0,
        "skipped": 0,
    }

    for test in tests:
        if not isinstance(test, dict):
            continue

        outcome = test.get("outcome")

        if (
            isinstance(outcome, str)
            and outcome in _ALLOWED_OUTCOMES
        ):
            counts["total"] += 1
            counts[outcome] += 1

    failed_tests = []
    remaining_events = settings.MAX_EVIDENCE_EVENTS

    for test in tests:
        if not isinstance(test, dict):
            continue

        if test.get("outcome") != "failed":
            continue

        if len(failed_tests) >= _MAX_FAILED_TESTS:
            break

        test_result = {"outcome": "failed"}

        duration = test.get("duration_seconds")

        if _valid_non_negative_number(duration):
            test_result["duration_seconds"] = round(
                float(duration),
                3,
            )

        evidence = test.get("evidence")

        if isinstance(evidence, dict):
            events = evidence.get("events", [])

            if isinstance(events, list):
                filtered_events = []

                for event in events:
                    if remaining_events <= 0:
                        break

                    filtered_event = _filter_event(event)

                    if filtered_event is None:
                        continue

                    filtered_events.append(filtered_event)
                    remaining_events -= 1

                if filtered_events:
                    test_result["evidence"] = filtered_events

            dropped_events = evidence.get("dropped_events", 0)

            if _valid_integer(
                dropped_events,
                maximum=_MAX_DROPPED_EVENTS,
            ):
                test_result["evidence_dropped_events"] = dropped_events

        failed_tests.append(test_result)

    return {
        "summary": counts,
        "failed_test_count": counts["failed"],
        "failed_tests_truncated": (
            counts["failed"] > len(failed_tests)
        ),
        "failed_tests": failed_tests,
    }
