
import json

import pytest

from framework.ai.evidence_filter import build_ai_evidence
from framework.ai.models import AnalysisRequest, AnalysisResponse
from framework.config.ai_settings import AISettings


@pytest.fixture
def ai_settings():
    return AISettings(
        ENABLED=True,
        PROVIDER="openai",
        MODEL="test-model",
        ALLOW_EXTERNAL_DATA=True,
    )


@pytest.fixture
def filtered_evidence(ai_settings):
    report = {
        "summary": {
            "total": 2,
            "passed": 1,
            "failed": 1,
            "skipped": 0,
        },
        "tests": [
            {
                "test_id": "test_login",
                "outcome": "passed",
                "duration_seconds": 0.5,
                "evidence": {"events": [], "dropped_events": 0},
            },
            {
                "test_id": "test_checkout",
                "outcome": "failed",
                "duration_seconds": 1.25,
                "failure_message": "Sensitive failure message",
                "failure_details": "Sensitive traceback",
                "screenshot_path": "private/screenshot.png",
                "evidence": {
                    "events": [
                        {
                            "source": "browser",
                            "event": "console",
                            "error_type": "error",
                            "message": "Private console message",
                        },
                        {
                            "source": "api",
                            "event": "response",
                            "method": "GET",
                            "status": 500,
                            "duration_ms": 120,
                            "url": "https://private.example.test",
                        },
                    ],
                    "dropped_events": 2,
                },
            },
        ],
    }

    return build_ai_evidence(report, ai_settings)


@pytest.fixture
def analysis_request(filtered_evidence):
    return AnalysisRequest.from_filtered_evidence(filtered_evidence)


@pytest.fixture
def valid_response_payload():
    return {
        "observations": [
            {
                "text": "The API returned HTTP 500.",
                "evidence_refs": ["failed_tests[0].evidence[1]"],
            }
        ],
        "hypotheses": [
            {
                "text": "The API endpoint may have encountered a server-side error.",
                "confidence": 0.85,
                "evidence_refs": ["failed_tests[0].evidence[1]"],
            }
        ],
        "recommended_checks": [
            {
                "text": "Inspect the server-side logs for the failed request.",
                "evidence_refs": ["failed_tests[0].evidence[1]"],
            }
        ],
        "limitations": [
            "The available evidence does not establish the root cause."
        ],
    }


def test_request_can_be_created_from_filtered_evidence(analysis_request):
    assert isinstance(analysis_request, AnalysisRequest)
    assert analysis_request.evidence["failed_tests"][0]["outcome"] == "failed"


def test_request_returns_detached_evidence(analysis_request):
    first = analysis_request.evidence
    first["failed_tests"].clear()

    assert len(analysis_request.evidence["failed_tests"]) == 1


def test_request_serializes_to_json(analysis_request):
    decoded = json.loads(analysis_request.to_json())

    assert decoded == analysis_request.evidence


def test_request_to_dict_contains_evidence(analysis_request):
    assert analysis_request.to_dict() == {
        "evidence": analysis_request.evidence
    }


def test_request_rejects_non_string_json():
    with pytest.raises(ValueError, match="JSON text"):
        AnalysisRequest(_evidence_json={"invalid": "type"})


@pytest.mark.parametrize(
    "raw_json",
    [
        "{invalid json",
        "null",
        "[]",
        '"text"',
    ],
)
def test_request_rejects_invalid_json_or_structure(raw_json):
    with pytest.raises(ValueError):
        AnalysisRequest(_evidence_json=raw_json)


def test_request_rejects_unknown_top_level_field(analysis_request):
    payload = analysis_request.evidence
    payload["unexpected"] = "value"

    with pytest.raises(ValueError, match="structure"):
        AnalysisRequest.from_filtered_evidence(payload)


def test_request_rejects_unknown_summary_field(analysis_request):
    payload = analysis_request.evidence
    payload["summary"]["unexpected"] = 1

    with pytest.raises(ValueError, match="summary"):
        AnalysisRequest.from_filtered_evidence(payload)


def test_request_rejects_inconsistent_summary(analysis_request):
    payload = analysis_request.evidence
    payload["summary"]["failed"] = 2

    with pytest.raises(ValueError, match="inconsistent"):
        AnalysisRequest.from_filtered_evidence(payload)


def test_request_rejects_non_boolean_truncated(analysis_request):
    payload = analysis_request.evidence
    payload["failed_tests_truncated"] = 1

    with pytest.raises(ValueError, match="boolean"):
        AnalysisRequest.from_filtered_evidence(payload)


def test_request_rejects_inconsistent_truncation_flag(analysis_request):
    payload = analysis_request.evidence
    payload["failed_tests_truncated"] = True

    with pytest.raises(ValueError, match="truncation flag is inconsistent"):
        AnalysisRequest.from_filtered_evidence(payload)


def test_request_rejects_too_many_failed_tests(analysis_request):
    payload = analysis_request.evidence
    payload["failed_tests"] = payload["failed_tests"] * 51
    payload["failed_test_count"] = len(payload["failed_tests"])
    payload["summary"]["failed"] = len(payload["failed_tests"])
    payload["summary"]["total"] = (
        payload["summary"]["passed"]
        + payload["summary"]["failed"]
        + payload["summary"]["skipped"]
    )
    payload["failed_tests_truncated"] = False

    with pytest.raises(ValueError, match="too many failed tests"):
        AnalysisRequest.from_filtered_evidence(payload)


def test_request_rejects_non_failed_test(analysis_request):
    payload = analysis_request.evidence
    payload["failed_tests"][0]["outcome"] = "passed"

    with pytest.raises(ValueError, match="Only failed tests"):
        AnalysisRequest.from_filtered_evidence(payload)


def test_request_rejects_unknown_failed_test_field(analysis_request):
    payload = analysis_request.evidence
    payload["failed_tests"][0]["failure_message"] = "Not allowed"

    with pytest.raises(ValueError, match="unsupported fields"):
        AnalysisRequest.from_filtered_evidence(payload)


def test_request_rejects_unknown_event_field(analysis_request):
    payload = analysis_request.evidence
    payload["failed_tests"][0]["evidence"][0]["message"] = "Not allowed"

    with pytest.raises(ValueError, match="unsupported fields"):
        AnalysisRequest.from_filtered_evidence(payload)


def test_request_rejects_unsupported_event(analysis_request):
    payload = analysis_request.evidence
    payload["failed_tests"][0]["evidence"][0]["event"] = "unknown"

    with pytest.raises(ValueError, match="unsupported"):
        AnalysisRequest.from_filtered_evidence(payload)


def test_request_rejects_unsupported_console_type(analysis_request):
    payload = analysis_request.evidence
    payload["failed_tests"][0]["evidence"][0]["error_type"] = "exception"

    with pytest.raises(ValueError, match="console type"):
        AnalysisRequest.from_filtered_evidence(payload)


@pytest.mark.parametrize("status", [99, 600, True, "500"])
def test_request_rejects_invalid_http_status(analysis_request, status):
    payload = analysis_request.evidence
    payload["failed_tests"][0]["evidence"][1]["status"] = status

    with pytest.raises(ValueError, match="HTTP status"):
        AnalysisRequest.from_filtered_evidence(payload)


@pytest.mark.parametrize("method", ["TRACE", "CONNECT", "", 123])
def test_request_rejects_invalid_http_method(analysis_request, method):
    payload = analysis_request.evidence
    payload["failed_tests"][0]["evidence"][1]["method"] = method

    with pytest.raises(ValueError, match="HTTP method"):
        AnalysisRequest.from_filtered_evidence(payload)


@pytest.mark.parametrize(
    "duration",
    [-1, True, float("nan"), float("inf")],
)
def test_request_rejects_invalid_event_duration(analysis_request, duration):
    payload = analysis_request.evidence
    payload["failed_tests"][0]["evidence"][1]["duration_ms"] = duration

    with pytest.raises(ValueError, match="duration"):
        AnalysisRequest.from_filtered_evidence(payload)


def test_request_rejects_invalid_error_type(analysis_request):
    payload = analysis_request.evidence
    payload["failed_tests"][0]["evidence"][0]["error_type"] = "invalid type!"

    with pytest.raises(ValueError, match="error type"):
        AnalysisRequest.from_filtered_evidence(payload)


def test_request_rejects_too_many_events(analysis_request):
    payload = analysis_request.evidence
    event = payload["failed_tests"][0]["evidence"][0]
    payload["failed_tests"][0]["evidence"] = [event] * 101

    with pytest.raises(ValueError, match="too many events"):
        AnalysisRequest.from_filtered_evidence(payload)


def test_request_rejects_invalid_dropped_event_count(analysis_request):
    payload = analysis_request.evidence
    payload["failed_tests"][0]["evidence_dropped_events"] = -1

    with pytest.raises(ValueError, match="dropped-event"):
        AnalysisRequest.from_filtered_evidence(payload)


def test_request_rejects_excessive_dropped_event_count(analysis_request):
    payload = analysis_request.evidence
    payload["failed_tests"][0]["evidence_dropped_events"] = 1_000_001

    with pytest.raises(ValueError, match="dropped-event"):
        AnalysisRequest.from_filtered_evidence(payload)


def test_request_does_not_modify_input_evidence(filtered_evidence):
    original = json.loads(json.dumps(filtered_evidence))

    AnalysisRequest.from_filtered_evidence(filtered_evidence)

    assert filtered_evidence == original


def test_request_direct_construction_validates_payload(filtered_evidence):
    serialized = json.dumps(filtered_evidence)

    request = AnalysisRequest(_evidence_json=serialized)

    assert request.evidence == filtered_evidence


def test_request_direct_construction_rejects_unsafe_payload(filtered_evidence):
    filtered_evidence["failed_tests"][0]["evidence"][1]["url"] = (
        "https://private.example.test"
    )

    with pytest.raises(ValueError, match="unsupported fields"):
        AnalysisRequest(_evidence_json=json.dumps(filtered_evidence))


def test_request_rejects_inconsistent_failed_test_count(analysis_request):
    payload = analysis_request.evidence
    payload["failed_test_count"] = 2

    with pytest.raises(ValueError, match="failed-test count is inconsistent"):
        AnalysisRequest.from_filtered_evidence(payload)


def test_request_rejects_more_failed_tests_than_reported(analysis_request):
    payload = analysis_request.evidence
    payload["failed_tests"].append(
        {
            "outcome": "failed",
        }
    )

    with pytest.raises(ValueError, match="more failed tests than reported"):
        AnalysisRequest.from_filtered_evidence(payload)


def test_response_accepts_valid_payload(analysis_request, valid_response_payload):
    response = AnalysisResponse.from_dict(
        valid_response_payload,
        analysis_request,
    )

    assert len(response.observations) == 1
    assert len(response.hypotheses) == 1
    assert len(response.recommended_checks) == 1


def test_response_to_dict_returns_expected_structure(
    analysis_request,
    valid_response_payload,
):
    response = AnalysisResponse.from_dict(
        valid_response_payload,
        analysis_request,
    )

    assert response.to_dict() == valid_response_payload


def test_response_rejects_non_request_argument(valid_response_payload):
    with pytest.raises(ValueError, match="request"):
        AnalysisResponse.from_dict(valid_response_payload, {})


@pytest.mark.parametrize(
    "payload",
    [
        None,
        [],
        "text",
        123,
    ],
)
def test_response_rejects_non_object_payload(analysis_request, payload):
    with pytest.raises(ValueError, match="object"):
        AnalysisResponse.from_dict(payload, analysis_request)


def test_response_rejects_unknown_top_level_field(
    analysis_request,
    valid_response_payload,
):
    valid_response_payload["unexpected"] = "value"

    with pytest.raises(ValueError, match="structure"):
        AnalysisResponse.from_dict(valid_response_payload, analysis_request)


@pytest.mark.parametrize(
    "field",
    ["observations", "hypotheses", "recommended_checks", "limitations"],
)
def test_response_requires_lists(
    analysis_request,
    valid_response_payload,
    field,
):
    valid_response_payload[field] = "not a list"

    with pytest.raises(ValueError, match="must be a list"):
        AnalysisResponse.from_dict(valid_response_payload, analysis_request)


def test_response_rejects_too_many_observations(
    analysis_request,
    valid_response_payload,
):
    valid_response_payload["observations"] *= 31

    with pytest.raises(ValueError, match="too many observations"):
        AnalysisResponse.from_dict(valid_response_payload, analysis_request)


def test_response_rejects_invalid_observation_structure(
    analysis_request,
    valid_response_payload,
):
    valid_response_payload["observations"][0]["unexpected"] = "value"

    with pytest.raises(ValueError, match="observation"):
        AnalysisResponse.from_dict(valid_response_payload, analysis_request)


def test_response_rejects_empty_observation_text(
    analysis_request,
    valid_response_payload,
):
    valid_response_payload["observations"][0]["text"] = " "

    with pytest.raises(ValueError, match="must not be empty"):
        AnalysisResponse.from_dict(valid_response_payload, analysis_request)


def test_response_rejects_oversized_observation_text(
    analysis_request,
    valid_response_payload,
):
    valid_response_payload["observations"][0]["text"] = "x" * 2_001

    with pytest.raises(ValueError, match="maximum length"):
        AnalysisResponse.from_dict(valid_response_payload, analysis_request)


@pytest.mark.parametrize(
    "confidence",
    [
        -0.01,
        1.01,
        True,
        "0.5",
        float("nan"),
        float("inf"),
        float("-inf"),
    ],
)
def test_response_rejects_invalid_confidence(
    analysis_request,
    valid_response_payload,
    confidence,
):
    valid_response_payload["hypotheses"][0]["confidence"] = confidence

    with pytest.raises(ValueError, match="confidence"):
        AnalysisResponse.from_dict(valid_response_payload, analysis_request)


def test_response_rejects_invalid_hypothesis_structure(
    analysis_request,
    valid_response_payload,
):
    valid_response_payload["hypotheses"][0]["unexpected"] = "value"

    with pytest.raises(ValueError, match="hypothesis"):
        AnalysisResponse.from_dict(valid_response_payload, analysis_request)


def test_response_rejects_invalid_recommended_check_structure(
    analysis_request,
    valid_response_payload,
):
    valid_response_payload["recommended_checks"][0]["unexpected"] = "value"

    with pytest.raises(ValueError, match="recommended check"):
        AnalysisResponse.from_dict(valid_response_payload, analysis_request)


@pytest.mark.parametrize(
    "reference",
    [
        "unknown",
        "failed_tests[-1]",
        "failed_tests[1]",
        "failed_tests[0].evidence[99]",
        "failed_tests[0].evidence[0].message",
        123,
    ],
)
def test_response_rejects_invalid_evidence_reference(
    analysis_request,
    valid_response_payload,
    reference,
):
    valid_response_payload["observations"][0]["evidence_refs"] = [reference]

    with pytest.raises(ValueError, match="reference"):
        AnalysisResponse.from_dict(valid_response_payload, analysis_request)


def test_response_rejects_empty_evidence_references(
    analysis_request,
    valid_response_payload,
):
    valid_response_payload["observations"][0]["evidence_refs"] = []

    with pytest.raises(ValueError, match="non-empty"):
        AnalysisResponse.from_dict(valid_response_payload, analysis_request)


def test_response_rejects_too_many_evidence_references(
    analysis_request,
    valid_response_payload,
):
    valid_response_payload["observations"][0]["evidence_refs"] = [
        "failed_tests[0].evidence[1]"
    ] * 21

    with pytest.raises(ValueError, match="Too many evidence references"):
        AnalysisResponse.from_dict(valid_response_payload, analysis_request)


def test_response_rejects_oversized_provider_payload(
    analysis_request,
    valid_response_payload,
):
    valid_response_payload["observations"] = [
        {
            "text": "x" * 2_000,
            "evidence_refs": ["failed_tests[0].evidence[1]"],
        }
        for _ in range(30)
    ]
    valid_response_payload["hypotheses"] = [
        {
            "text": "y" * 2_000,
            "confidence": 0.5,
            "evidence_refs": ["failed_tests[0].evidence[1]"],
        }
        for _ in range(30)
    ]
    valid_response_payload["recommended_checks"] = [
        {
            "text": "z" * 2_000,
            "evidence_refs": ["failed_tests[0].evidence[1]"],
        }
        for _ in range(30)
    ]
    valid_response_payload["limitations"] = ["l" * 1_000 for _ in range(30)]

    with pytest.raises(ValueError, match="maximum allowed size"):
        AnalysisResponse.from_dict(valid_response_payload, analysis_request)


def test_response_rejects_empty_limitation(
    analysis_request,
    valid_response_payload,
):
    valid_response_payload["limitations"] = [" "]

    with pytest.raises(ValueError, match="must not be empty"):
        AnalysisResponse.from_dict(valid_response_payload, analysis_request)


def test_response_rejects_oversized_limitation(
    analysis_request,
    valid_response_payload,
):
    valid_response_payload["limitations"] = ["x" * 1_001]

    with pytest.raises(ValueError, match="maximum length"):
        AnalysisResponse.from_dict(valid_response_payload, analysis_request)

def test_request_rejects_oversized_direct_json():
    oversized = '{"padding":"' + ("x" * 65_536) + '"}'

    with pytest.raises(ValueError, match="maximum allowed size"):
        AnalysisRequest(_evidence_json=oversized)

def test_request_factory_rejects_oversized_serialized_evidence(
    filtered_evidence,
    monkeypatch,
):
    monkeypatch.setattr("framework.ai.models._MAX_REQUEST_BYTES", 1)

    with pytest.raises(ValueError, match="maximum allowed size"):
        AnalysisRequest.from_filtered_evidence(filtered_evidence)
