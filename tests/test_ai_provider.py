
import pytest

from framework.ai.models import AnalysisRequest, AnalysisResponse
from framework.ai.provider import AIProvider
from framework.config.ai_settings import AISettings


@pytest.fixture
def enabled_settings():
    return AISettings(
        ENABLED=True,
        PROVIDER="openai",
        MODEL="test-model",
        ALLOW_EXTERNAL_DATA=True,
    )


@pytest.fixture
def valid_request():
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
            }
        ],
    }
    return AnalysisRequest.from_filtered_evidence(evidence)


class WorkingProvider(AIProvider):
    def _analyze(self, request):
        return AnalysisResponse.from_dict(
            {
                "observations": [],
                "hypotheses": [],
                "recommended_checks": [],
                "limitations": [],
            },
            request,
        )


class InvalidResponseProvider(AIProvider):
    def _analyze(self, request):
        return {"observations": []}


class InvalidAbstractImplementation(AIProvider):
    pass


def test_provider_accepts_valid_settings(enabled_settings):
    provider = WorkingProvider(enabled_settings)

    assert provider.settings is enabled_settings


def test_provider_rejects_wrong_settings_type():
    with pytest.raises(TypeError, match="AISettings"):
        WorkingProvider({})


def test_provider_rejects_disabled_ai():
    settings = AISettings()

    with pytest.raises(ValueError, match="AI must be enabled"):
        WorkingProvider(settings)


def test_ai_settings_reject_enabled_ai_without_external_consent():
    with pytest.raises(
        ValueError,
        match="ALLOW_EXTERNAL_DATA must be explicitly enabled",
    ):
        AISettings(
            ENABLED=True,
            MODEL="test-model",
            ALLOW_EXTERNAL_DATA=False,
        )


def test_provider_requires_an_analysis_implementation():
    settings = AISettings(
        ENABLED=True,
        MODEL="test-model",
        ALLOW_EXTERNAL_DATA=True,
    )

    with pytest.raises(TypeError, match="abstract"):
        InvalidAbstractImplementation(settings)


def test_provider_accepts_valid_request(
    enabled_settings,
    valid_request,
):
    provider = WorkingProvider(enabled_settings)

    result = provider.analyze(valid_request)

    assert isinstance(result, AnalysisResponse)


def test_provider_rejects_invalid_request_type(enabled_settings):
    provider = WorkingProvider(enabled_settings)

    with pytest.raises(TypeError, match="AnalysisRequest"):
        provider.analyze({})


def test_provider_rejects_invalid_response_type(
    enabled_settings,
    valid_request,
):
    provider = InvalidResponseProvider(enabled_settings)

    with pytest.raises(TypeError, match="AnalysisResponse"):
        provider.analyze(valid_request)
