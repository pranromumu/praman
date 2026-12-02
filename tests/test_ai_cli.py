
import json

import pytest

from framework.ai import cli
from framework.ai.models import AnalysisResponse
from framework.ai.provider import AIProvider
from framework.ai.registry import ProviderRegistry
from framework.config.ai_settings import AISettings


def make_enabled_settings():
    return AISettings(
        ENABLED=True,
        PROVIDER="test-provider",
        MODEL="test-model",
        ALLOW_EXTERNAL_DATA=True,
    )


def make_report():
    return {
        "summary": {
            "total": 2,
            "passed": 1,
            "failed": 1,
            "skipped": 0,
        },
        "exit_status": 1,
        "tests": [
            {
                "test_id": "test_login",
                "outcome": "failed",
                "duration_seconds": 1.5,
                "failure_details": "SECRET_FAILURE_DETAILS",
                "failure_message": "SECRET_FAILURE_MESSAGE",
                "screenshot_path": "private/screenshot.png",
                "evidence": {
                    "events": [
                        {
                            "source": "api",
                            "event": "response",
                            "method": "GET",
                            "status": 500,
                            "duration_ms": 120,
                            "url": "https://private.example/secret",
                            "message": "SECRET_EVENT_MESSAGE",
                        }
                    ],
                    "dropped_events": 0,
                },
            },
            {
                "test_id": "test_home",
                "outcome": "passed",
                "duration_seconds": 0.5,
            },
        ],
    }


class WorkingProvider(AIProvider):
    def _analyze(self, request):
        evidence = request.evidence

        assert evidence["failed_test_count"] == 1
        assert len(evidence["failed_tests"]) == 1

        serialized = request.to_json()

        assert "SECRET_FAILURE_DETAILS" not in serialized
        assert "SECRET_FAILURE_MESSAGE" not in serialized
        assert "SECRET_EVENT_MESSAGE" not in serialized
        assert "private.example" not in serialized
        assert "screenshot.png" not in serialized

        return AnalysisResponse.from_dict(
            {
                "observations": [
                    {
                        "text": "An API response returned HTTP 500.",
                        "evidence_refs": [
                            "failed_tests[0].evidence[0]"
                        ],
                    }
                ],
                "hypotheses": [],
                "recommended_checks": [],
                "limitations": [],
            },
            request,
        )


class FailingProvider(AIProvider):
    def _analyze(self, request):
        raise RuntimeError("SECRET_PROVIDER_ERROR")


class MissingSDKProvider(AIProvider):
    def __init__(self, settings):
        raise ImportError(
            "The OpenAI SDK is required for this provider. "
            "Install PRAMAN with its optional OpenAI dependency."
        )

    def _analyze(self, request):
        raise NotImplementedError

@pytest.fixture
def enabled_settings(monkeypatch):
    settings = make_enabled_settings()
    monkeypatch.setattr(
        cli,
        "_load_settings",
        lambda: type("TestSettings", (), {"AI": settings})(),
    )
    return settings


def test_read_report_rejects_missing_file(tmp_path):
    with pytest.raises(ValueError, match="does not exist"):
        cli._read_report(tmp_path / "missing.json")


def test_read_report_rejects_invalid_json(tmp_path):
    report_path = tmp_path / "invalid.json"
    report_path.write_text("{invalid", encoding="utf-8")

    with pytest.raises(ValueError, match="valid UTF-8 JSON"):
        cli._read_report(report_path)


def test_read_report_rejects_non_object_root(tmp_path):
    report_path = tmp_path / "report.json"
    report_path.write_text("[]", encoding="utf-8")

    with pytest.raises(ValueError, match="JSON object"):
        cli._read_report(report_path)


def test_read_report_rejects_oversized_file(tmp_path, monkeypatch):
    report_path = tmp_path / "large.json"
    report_path.write_text("{}", encoding="utf-8")

    monkeypatch.setattr(cli, "_MAX_REPORT_BYTES", 1)

    with pytest.raises(ValueError, match="10 MiB"):
        cli._read_report(report_path)


def test_run_analysis_rejects_same_input_and_output_path(tmp_path):
    report_path = tmp_path / "report.json"
    report_path.write_text("{}", encoding="utf-8")

    with pytest.raises(ValueError, match="different"):
        cli._run_analysis(
            report_path,
            report_path,
            ProviderRegistry(),
        )


def test_run_analysis_rejects_disabled_ai(monkeypatch, tmp_path):
    settings = AISettings()

    monkeypatch.setattr(
        cli,
        "_load_settings",
        lambda: type("TestSettings", (), {"AI": settings})(),
    )

    with pytest.raises(ValueError, match="disabled"):
        cli._run_analysis(
            tmp_path / "report.json",
            tmp_path / "output.json",
            ProviderRegistry(),
        )


def test_run_analysis_rejects_missing_external_consent(
    monkeypatch,
    tmp_path,
):
    settings = AISettings(
        ENABLED=False,
        ALLOW_EXTERNAL_DATA=False,
    )

    object.__setattr__(settings, "ENABLED", True)

    monkeypatch.setattr(
        cli,
        "_load_settings",
        lambda: type("TestSettings", (), {"AI": settings})(),
    )

    with pytest.raises(ValueError, match="explicitly approved"):
        cli._run_analysis(
            tmp_path / "report.json",
            tmp_path / "output.json",
            ProviderRegistry(),
        )


def test_run_analysis_rejects_unregistered_provider(
    enabled_settings,
    tmp_path,
):
    report_path = tmp_path / "report.json"
    report_path.write_text(
        json.dumps(make_report()),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="not registered"):
        cli._run_analysis(
            report_path,
            tmp_path / "output.json",
            ProviderRegistry(),
        )


def test_run_analysis_writes_separate_valid_result(
    enabled_settings,
    tmp_path,
):
    report_path = tmp_path / "report.json"
    output_path = tmp_path / "ai-report.json"

    original_report = make_report()
    report_path.write_text(
        json.dumps(original_report),
        encoding="utf-8",
    )

    registry = ProviderRegistry()
    registry.register("test-provider", WorkingProvider)

    result = cli._run_analysis(
        report_path,
        output_path,
        registry,
    )

    assert result == 0
    assert output_path.is_file()

    saved_result = json.loads(
        output_path.read_text(encoding="utf-8")
    )

    assert saved_result["provider"] == "test-provider"
    assert saved_result["model"] == "test-model"
    assert saved_result["analysis"]["observations"][0]["text"] == (
        "An API response returned HTTP 500."
    )

    assert json.loads(
        report_path.read_text(encoding="utf-8")
    ) == original_report


def test_run_analysis_suppresses_provider_exception_details(
    enabled_settings,
    tmp_path,
):
    report_path = tmp_path / "report.json"
    output_path = tmp_path / "output.json"

    report_path.write_text(
        json.dumps(make_report()),
        encoding="utf-8",
    )

    registry = ProviderRegistry()
    registry.register("test-provider", FailingProvider)

    with pytest.raises(RuntimeError) as error:
        cli._run_analysis(
            report_path,
            output_path,
            registry,
        )

    assert "SECRET_PROVIDER_ERROR" not in str(error.value)
    assert not output_path.exists()


def test_main_returns_error_for_missing_environment(
    monkeypatch,
    capsys,
):
    monkeypatch.delenv("PRAMAN_CONFIG_FILE", raising=False)
    monkeypatch.delenv("PRAMAN_ENVIRONMENT", raising=False)

    result = cli.main(
        ["analyze", "--report", "report.json"],
    )

    captured = capsys.readouterr()

    assert result == 2
    assert "PRAMAN_CONFIG_FILE" in captured.err


def test_main_handles_missing_optional_sdk(
    monkeypatch,
    capsys,
    enabled_settings,
    tmp_path,
):
    report_path = tmp_path / "report.json"
    output_path = tmp_path / "output.json"

    report_path.write_text(
        json.dumps(make_report()),
        encoding="utf-8",
    )

    registry = ProviderRegistry()
    registry.register("test-provider", MissingSDKProvider)

    result = cli.main(
        [
            "analyze",
            "--report",
            str(report_path),
            "--output",
            str(output_path),
        ],
        registry=registry,
    )

    captured = capsys.readouterr()

    assert result == 2
    assert "PRAMAN AI error:" in captured.err
    assert "OpenAI SDK is required" in captured.err
    assert "Traceback" not in captured.err
    assert not output_path.exists()
