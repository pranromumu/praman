from concurrent.futures import ThreadPoolExecutor
import pytest

from framework.reporting.evidence import EvidenceCollector


def test_collector_records_basic_event():
    collector = EvidenceCollector()

    collector.record(
        "browser",
        "page_error",
        message="JavaScript execution failed",
    )

    snapshot = collector.snapshot()

    assert len(snapshot["events"]) == 1

    event = snapshot["events"][0]

    assert event["source"] == "browser"
    assert event["event"] == "page_error"
    assert event["message"] == "JavaScript execution failed"
    assert "timestamp" in event


def test_collector_records_optional_api_fields():
    collector = EvidenceCollector()

    collector.record(
        "api",
        "response",
        method="post",
        url="https://example.com/orders",
        status=500,
        duration_ms=125.6789,
        message="Internal server error",
        error_type="APIError",
    )

    event = collector.snapshot()["events"][0]

    assert event["method"] == "POST"
    assert event["url"] == "https://example.com/orders"
    assert event["status"] == 500
    assert event["duration_ms"] == 125.679
    assert event["message"] == "Internal server error"
    assert event["error_type"] == "APIError"


@pytest.mark.parametrize(
    "status",
    [
        99,
        600,
        True,
        200.5,
        "200",
    ],
)
def test_collector_rejects_invalid_http_status(status):
    collector = EvidenceCollector()

    with pytest.raises(ValueError):
        collector.record(
            "api",
            "response",
            status=status,
        )


@pytest.mark.parametrize(
    "duration_ms",
    [
        -1,
        -0.1,
        True,
        "125.5",
        float("nan"),
        float("inf"),
        -float("inf"),
    ],
)
def test_collector_rejects_invalid_duration(duration_ms):
    collector = EvidenceCollector()

    with pytest.raises(ValueError):
        collector.record(
            "api",
            "response",
            duration_ms=duration_ms,
        )


@pytest.mark.parametrize("status", [100, 599])
def test_collector_accepts_http_status_boundaries(status):
    collector = EvidenceCollector()

    collector.record(
        "api",
        "response",
        status=status,
        duration_ms=0,
    )

    event = collector.snapshot()["events"][0]

    assert event["status"] == status
    assert event["duration_ms"] == 0.0


def test_collector_removes_url_credentials_query_and_fragment():
    collector = EvidenceCollector()

    collector.record(
        "api",
        "request",
        url=(
            "https://user:password@example.com:8443/orders"
            "?token=secret#private"
        ),
    )

    event = collector.snapshot()["events"][0]

    assert event["url"] == "https://example.com:8443/orders"

    serialized = str(event)

    assert "password" not in serialized
    assert "secret" not in serialized
    assert "private" not in serialized

def test_collector_redacts_configured_secret_in_url_path(monkeypatch):
    monkeypatch.setenv(
        "PRAMAN_REDACT_VALUES",
        "private-reset-token",
    )

    collector = EvidenceCollector()

    collector.record(
        "api",
        "request",
        url="https://example.com/reset/private-reset-token",
    )

    event = collector.snapshot()["events"][0]

    assert "private-reset-token" not in event["url"]
    assert "[REDACTED]" in event["url"]


def test_collector_rejects_malformed_url_safely():
    collector = EvidenceCollector()

    collector.record(
        "api",
        "request",
        url="https://example.com:invalid/orders?token=secret",
    )

    event = collector.snapshot()["events"][0]

    assert event["url"] == "[INVALID_URL]"
    assert "secret" not in str(event)

def test_collector_preserves_ipv6_address_and_port():
    collector = EvidenceCollector()

    collector.record(
        "api",
        "request",
        url="https://[2001:db8::1]:8443/orders?token=secret",
    )

    event = collector.snapshot()["events"][0]

    assert event["url"] == "https://[2001:db8::1]:8443/orders"
    assert "secret" not in str(event)


def test_collector_redacts_configured_secrets(monkeypatch):
    monkeypatch.setenv(
        "PRAMAN_REDACT_VALUES",
        "test-secret-token",
    )

    collector = EvidenceCollector()

    collector.record(
        "api",
        "request_failed",
        message="Authentication failed: test-secret-token",
    )

    event = collector.snapshot()["events"][0]

    assert "test-secret-token" not in event["message"]
    assert "[REDACTED]" in event["message"]


def test_collector_truncates_long_messages():
    collector = EvidenceCollector(max_message_length=10)

    collector.record(
        "browser",
        "console_error",
        message="This message is much longer than ten characters",
    )

    event = collector.snapshot()["events"][0]

    assert event["message"] == "...[trunca"
    assert len(event["message"]) == 10

@pytest.mark.parametrize(
    "max_length",
    [1, 5, 14, 15],
)
def test_collector_respects_short_message_limits(max_length):
    collector = EvidenceCollector(
        max_message_length=max_length,
    )

    collector.record(
        "browser",
        "console_error",
        message="This is a long diagnostic message",
    )

    message = collector.snapshot()["events"][0]["message"]

    assert len(message) <= max_length


def test_collector_enforces_event_limit():
    collector = EvidenceCollector(max_events=2)

    for number in range(4):
        collector.record(
            "browser",
            "console_error",
            message=f"Error {number}",
        )

    snapshot = collector.snapshot()

    assert len(snapshot["events"]) == 2
    assert snapshot["dropped_events"] == 2

def test_collector_enforces_event_limit_during_concurrent_recording():
    collector = EvidenceCollector(max_events=10)

    def record_event(number):
        collector.record(
            "browser",
            "console_error",
            message=f"Error {number}",
        )

    with ThreadPoolExecutor(max_workers=20) as executor:
        list(executor.map(record_event, range(100)))

    snapshot = collector.snapshot()

    assert len(snapshot["events"]) == 10
    assert snapshot["dropped_events"] == 90

def test_collector_snapshot_is_detached():
    collector = EvidenceCollector()

    collector.record(
        "browser",
        "page_error",
        message="Original message",
    )

    first_snapshot = collector.snapshot()
    first_snapshot["events"][0]["message"] = "Modified message"
    first_snapshot["events"].clear()

    second_snapshot = collector.snapshot()

    assert len(second_snapshot["events"]) == 1
    assert (
        second_snapshot["events"][0]["message"]
        == "Original message"
    )


@pytest.mark.parametrize(
    "kwargs",
    [
        {"max_events": 0},
        {"max_events": -1},
        {"max_events": True},
        {"max_events": 1.5},
        {"max_message_length": 0},
        {"max_message_length": -1},
        {"max_message_length": True},
        {"max_message_length": 1.5},
    ],
)
def test_collector_rejects_invalid_limits(kwargs):
    with pytest.raises(ValueError):
        EvidenceCollector(**kwargs)


@pytest.mark.parametrize(
    ("source", "event"),
    [
        ("", "page_error"),
        ("browser", ""),
        ("   ", "page_error"),
        ("browser", "   "),
    ],
)
def test_collector_rejects_empty_event_identifiers(source, event):
    collector = EvidenceCollector()

    with pytest.raises(ValueError):
        collector.record(source, event)


def test_empty_collector_returns_empty_snapshot():
    collector = EvidenceCollector()

    assert collector.snapshot() == {
        "events": [],
        "dropped_events": 0,
    }
