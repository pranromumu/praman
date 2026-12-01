from unittest.mock import Mock

import pytest

from framework.api.client import ApiClient
from framework.reporting.evidence import EvidenceCollector


@pytest.fixture
def api_client():
    context = Mock()
    client = ApiClient(context)
    return client, context


@pytest.mark.parametrize(
    "method",
    ["get", "post", "put", "patch", "delete"],
)
def test_api_client_delegates_request(method, api_client):
    client, context = api_client
    expected_response = Mock()
    expected_response.status = 200

    getattr(context, method).return_value = expected_response

    response = getattr(client, method)("/users")

    getattr(context, method).assert_called_once_with("/users")
    assert response is expected_response


def test_api_client_forwards_request_options(api_client):
    client, context = api_client
    expected_response = Mock()
    expected_response.status = 201
    context.post.return_value = expected_response

    response = client.post(
        "/users",
        data={"name": "Kabir"},
        headers={"X-Client": "PRAMAN"},
    )

    context.post.assert_called_once_with(
        "/users",
        data={"name": "Kabir"},
        headers={"X-Client": "PRAMAN"},
    )
    assert response is expected_response

def test_api_client_forwards_timeout_option(api_client):
    client, context = api_client
    expected_response = Mock()
    expected_response.status = 200
    context.get.return_value = expected_response

    response = client.get(
        "/users",
        timeout=5000,
    )

    context.get.assert_called_once_with(
        "/users",
        timeout=5000,
    )

    assert response is expected_response


def test_api_client_records_successful_response():
    context = Mock()
    response = Mock()
    response.status = 200
    context.get.return_value = response

    collector = EvidenceCollector()
    client = ApiClient(context, evidence_collector=collector)

    result = client.get("/users")

    assert result is response

    events = collector.snapshot()["events"]

    assert len(events) == 1
    assert events[0]["source"] == "api"
    assert events[0]["event"] == "response"
    assert events[0]["method"] == "GET"
    assert events[0]["url"] == "/users"
    assert events[0]["status"] == 200
    assert events[0]["duration_ms"] >= 0

def test_api_client_preserves_response_when_status_access_fails():
    context = Mock()
    response = Mock()
    type(response).status = property(
        lambda self: (_ for _ in ()).throw(
            RuntimeError("Status unavailable")
        )
    )
    context.get.return_value = response

    collector = EvidenceCollector()
    client = ApiClient(context, evidence_collector=collector)

    result = client.get("/users")

    assert result is response

    events = collector.snapshot()["events"]

    assert len(events) == 1
    assert events[0]["event"] == "response"
    assert "status" not in events[0]

@pytest.mark.parametrize(
    ("method", "expected_method"),
    [
        ("get", "GET"),
        ("post", "POST"),
        ("put", "PUT"),
        ("patch", "PATCH"),
        ("delete", "DELETE"),
    ],
)
def test_all_http_methods_record_evidence(method, expected_method):
    context = Mock()
    response = Mock()
    response.status = 204
    getattr(context, method).return_value = response

    collector = EvidenceCollector()
    client = ApiClient(context, evidence_collector=collector)

    result = getattr(client, method)("/resource")

    assert result is response

    events = collector.snapshot()["events"]

    assert len(events) == 1
    assert events[0]["method"] == expected_method
    assert events[0]["status"] == 204


def test_api_client_sanitizes_url_in_evidence():
    context = Mock()
    response = Mock()
    response.status = 200
    context.get.return_value = response

    collector = EvidenceCollector()
    client = ApiClient(context, evidence_collector=collector)

    client.get(
        "https://user:password@example.com/orders"
        "?access_token=secret#private"
    )

    event = collector.snapshot()["events"][0]

    assert event["url"] == "https://example.com/orders"

    serialized = str(event)

    assert "password" not in serialized
    assert "secret" not in serialized
    assert "private" not in serialized


def test_api_client_records_request_exception_and_reraises_it():
    context = Mock()
    expected_error = RuntimeError("Connection failed")
    context.get.side_effect = expected_error

    collector = EvidenceCollector()
    client = ApiClient(context, evidence_collector=collector)

    with pytest.raises(RuntimeError) as exc_info:
        client.get("/users")

    assert exc_info.value is expected_error

    events = collector.snapshot()["events"]

    assert len(events) == 1
    assert events[0]["source"] == "api"
    assert events[0]["event"] == "request_failed"
    assert events[0]["method"] == "GET"
    assert events[0]["url"] == "/users"
    assert events[0]["error_type"] == "RuntimeError"
    assert events[0]["message"] == "Connection failed"
    assert events[0]["duration_ms"] >= 0


def test_api_client_redacts_exception_message(monkeypatch):
    monkeypatch.setenv(
        "PRAMAN_REDACT_VALUES",
        "private-test-token",
    )

    context = Mock()
    context.get.side_effect = RuntimeError(
        "Authentication failed: private-test-token"
    )

    collector = EvidenceCollector()
    client = ApiClient(context, evidence_collector=collector)

    with pytest.raises(RuntimeError):
        client.get("/users")

    event = collector.snapshot()["events"][0]

    assert "private-test-token" not in event["message"]
    assert "[REDACTED]" in event["message"]


def test_api_client_without_collector_preserves_behavior(api_client):
    client, context = api_client
    expected_response = Mock()
    expected_response.status = 200
    context.get.return_value = expected_response

    response = client.get("/users")

    assert response is expected_response
    context.get.assert_called_once_with("/users")


def test_evidence_failure_does_not_break_successful_api_request():
    context = Mock()
    response = Mock()
    response.status = 200
    context.get.return_value = response

    collector = Mock()
    collector.record.side_effect = RuntimeError(
        "Evidence storage unavailable"
    )

    client = ApiClient(context, evidence_collector=collector)

    result = client.get("/users")

    assert result is response
    context.get.assert_called_once_with("/users")


def test_evidence_failure_does_not_replace_original_api_exception():
    context = Mock()
    expected_error = RuntimeError("Original API failure")
    context.get.side_effect = expected_error

    collector = Mock()
    collector.record.side_effect = RuntimeError(
        "Evidence storage unavailable"
    )

    client = ApiClient(context, evidence_collector=collector)

    with pytest.raises(RuntimeError) as exc_info:
        client.get("/users")

    assert exc_info.value is expected_error
