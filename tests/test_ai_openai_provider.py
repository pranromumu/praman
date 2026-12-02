
import json
from types import SimpleNamespace

import pytest

from framework.ai.models import AnalysisRequest
from framework.ai.openai_provider import (
    OpenAIProvider,
    _MAX_RESPONSE_BYTES,
)
from framework.config.ai_settings import AISettings


def make_settings():
    return AISettings(
        ENABLED=True,
        PROVIDER="openai",
        MODEL="test-model",
        ALLOW_EXTERNAL_DATA=True,
        TIMEOUT_SECONDS=15,
        MAX_OUTPUT_TOKENS=1200,
    )


def make_request():
    evidence = {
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
                "duration_seconds": 2.5,
                "evidence": [
                    {
                        "source": "api",
                        "event": "response",
                        "method": "GET",
                        "status": 500,
                        "duration_ms": 250.0,
                    }
                ],
                "evidence_dropped_events": 0,
            }
        ],
    }

    return AnalysisRequest.from_filtered_evidence(evidence)


def make_valid_result():
    return {
        "observations": [
            {
                "text": "The API returned HTTP status 500.",
                "evidence_refs": [
                    "failed_tests[0].evidence[0]"
                ],
            }
        ],
        "hypotheses": [
            {
                "text": "The server may have encountered an internal error.",
                "confidence": 0.8,
                "evidence_refs": [
                    "failed_tests[0].evidence[0]"
                ],
            }
        ],
        "recommended_checks": [
            {
                "text": "Inspect the server-side logs for the failed request.",
                "evidence_refs": [
                    "failed_tests[0].evidence[0]"
                ],
            }
        ],
        "limitations": [
            "The available evidence does not identify the root cause."
        ],
    }


class FakeResponses:
    def __init__(self, output_text=None, error=None):
        self.output_text = output_text
        self.error = error
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)

        if self.error is not None:
            raise self.error

        return SimpleNamespace(output_text=self.output_text)


class FakeClient:
    def __init__(self, output_text=None, error=None):
        self.responses = FakeResponses(
            output_text=output_text,
            error=error,
        )


def make_provider(output=None, error=None):
    if output is None:
        output = make_valid_result()

    client = FakeClient(
        output_text=json.dumps(output),
        error=error,
    )

    provider = OpenAIProvider(
        make_settings(),
        client=client,
    )

    return provider, client


def test_openai_provider_returns_valid_analysis():
    provider, _ = make_provider()
    request = make_request()

    response = provider.analyze(request)

    result = response.to_dict()

    assert len(result["observations"]) == 1
    assert len(result["hypotheses"]) == 1
    assert len(result["recommended_checks"]) == 1
    assert result["observations"][0]["evidence_refs"] == [
        "failed_tests[0].evidence[0]"
    ]


def test_openai_provider_uses_configured_request_settings():
    provider, client = make_provider()
    request = make_request()

    provider.analyze(request)

    assert len(client.responses.calls) == 1

    call = client.responses.calls[0]

    assert call["model"] == "test-model"
    assert call["max_output_tokens"] == 1200
    assert call["store"] is False
    assert call["timeout"] == 15
    assert call["input"] == request.to_json()

    output_format = call["text"]["format"]

    assert output_format["type"] == "json_schema"
    assert output_format["name"] == "praman_qa_analysis"
    assert output_format["strict"] is True


def test_openai_provider_rejects_invalid_evidence_reference():
    result = make_valid_result()

    result["observations"][0]["evidence_refs"] = [
        "failed_tests[99].evidence[99]"
    ]

    provider, _ = make_provider(output=result)

    with pytest.raises((TypeError, ValueError)):
        provider.analyze(make_request())


def test_openai_provider_rejects_empty_output():
    client = FakeClient(output_text="")

    provider = OpenAIProvider(
        make_settings(),
        client=client,
    )

    with pytest.raises(ValueError, match="no usable structured analysis"):
        provider.analyze(make_request())


def test_openai_provider_rejects_invalid_json():
    client = FakeClient(output_text="{invalid-json")

    provider = OpenAIProvider(
        make_settings(),
        client=client,
    )

    with pytest.raises(ValueError, match="invalid structured analysis"):
        provider.analyze(make_request())


def test_openai_provider_rejects_oversized_response_before_parsing():
    oversized_output = " " * (_MAX_RESPONSE_BYTES + 1)

    client = FakeClient(output_text=oversized_output)

    provider = OpenAIProvider(
        make_settings(),
        client=client,
    )

    with pytest.raises(ValueError, match="maximum supported size"):
        provider.analyze(make_request())


def test_openai_provider_propagates_sdk_error_to_cli_boundary():
    client = FakeClient(
        error=RuntimeError("simulated SDK failure")
    )

    provider = OpenAIProvider(
        make_settings(),
        client=client,
    )

    with pytest.raises(RuntimeError, match="simulated SDK failure"):
        provider.analyze(make_request())


def test_openai_provider_requires_api_key_without_injected_client(
    monkeypatch,
):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        OpenAIProvider(make_settings())


def test_openai_provider_rejects_wrong_provider_setting():
    settings = AISettings(
        ENABLED=True,
        PROVIDER="another-provider",
        MODEL="test-model",
        ALLOW_EXTERNAL_DATA=True,
    )

    with pytest.raises(ValueError, match="PROVIDER='openai'"):
        OpenAIProvider(settings, client=FakeClient())


def test_openai_provider_rejects_disabled_ai():
    settings = AISettings(
        ENABLED=False,
        PROVIDER="openai",
        MODEL="",
        ALLOW_EXTERNAL_DATA=False,
    )

    with pytest.raises(ValueError):
        OpenAIProvider(settings, client=FakeClient())


def test_openai_provider_validates_settings_on_direct_construction():
    settings = make_settings()

    object.__setattr__(settings, "TIMEOUT_SECONDS", 0)

    with pytest.raises(ValueError, match="TIMEOUT_SECONDS"):
        OpenAIProvider(settings, client=FakeClient())
