
import pytest

from framework.ai.models import AnalysisRequest, AnalysisResponse


@pytest.fixture
def minimal_evidence():
    return {
        "summary": {
            "total": 1,
            "passed": 0,
            "failed": 1,
            "skipped": 0,
        },
        "failed_test_count": 1,
        "failed_tests_truncated": False,
        "failed_tests": [
            {
                "outcome": "failed",
            }
        ],
    }


def test_request_rejects_extremely_large_test_duration(minimal_evidence):
    minimal_evidence["failed_tests"][0]["duration_seconds"] = 10**10000

    with pytest.raises(ValueError, match="duration"):
        AnalysisRequest.from_filtered_evidence(minimal_evidence)


def test_request_rejects_extremely_large_event_duration(minimal_evidence):
    minimal_evidence["failed_tests"][0]["evidence"] = [
        {
            "source": "api",
            "event": "response",
            "duration_ms": 10**10000,
        }
    ]

    with pytest.raises(ValueError, match="duration"):
        AnalysisRequest.from_filtered_evidence(minimal_evidence)


def test_response_rejects_extremely_large_confidence(minimal_evidence):
    request = AnalysisRequest.from_filtered_evidence(minimal_evidence)

    payload = {
        "observations": [],
        "hypotheses": [
            {
                "text": "A possible explanation.",
                "confidence": 10**10000,
                "evidence_refs": ["failed_tests[0]"],
            }
        ],
        "recommended_checks": [],
        "limitations": [],
    }

    with pytest.raises(ValueError, match="confidence"):
        AnalysisResponse.from_dict(payload, request)
