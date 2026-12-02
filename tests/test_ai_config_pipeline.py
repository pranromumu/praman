
import pytest

from framework.config.environment import Environment
from framework.config.pipeline_builder import build_standard_pipeline
from framework.config.resolver import resolve_config


def test_ai_configuration_precedence_across_yaml_env_and_cli(
    monkeypatch,
    tmp_path,
):
    yaml_file = tmp_path / "qa-engine.yaml"
    yaml_file.write_text(
        """
environments:
  staging:
    base_url: "https://staging.example.com"
    browser: chromium
    headless: true
    timeout: 30000
    ai:
      enabled: false
      provider: openai
      model: yaml-model
      timeout_seconds: 30
      max_evidence_events: 20
      max_output_tokens: 1500
      allow_external_data: false
""",
        encoding="utf-8",
    )

    monkeypatch.setenv("PRAMAN_AI_ENABLED", "true")
    monkeypatch.setenv("PRAMAN_AI_TIMEOUT_SECONDS", "45")
    monkeypatch.setenv("PRAMAN_AI_MODEL", "env-model")

    sources = build_standard_pipeline(
        file_path=str(yaml_file),
        env=Environment.STAGING,
        cli_args=[
            "--ai-model",
            "cli-model",
            "--ai-max-output-tokens",
            "2000",
        ],
    )

    result = resolve_config(sources)

    assert result["ai"] == {
        "enabled": True,
        "provider": "openai",
        "model": "cli-model",
        "timeout_seconds": 45,
        "max_evidence_events": 20,
        "max_output_tokens": 2000,
        "allow_external_data": False,
    }


def test_ai_configuration_environment_overrides_yaml(
    monkeypatch,
    tmp_path,
):
    yaml_file = tmp_path / "qa-engine.yaml"
    yaml_file.write_text(
        """
environments:
  staging:
    base_url: "https://staging.example.com"
    browser: chromium
    headless: true
    timeout: 30000
    ai:
      enabled: false
      provider: openai
      model: yaml-model
      timeout_seconds: 30
""",
        encoding="utf-8",
    )

    monkeypatch.setenv("PRAMAN_AI_ENABLED", "true")

    sources = build_standard_pipeline(
        file_path=str(yaml_file),
        env=Environment.STAGING,
        cli_args=[],
    )

    result = resolve_config(sources)

    assert result["ai"] == {
        "enabled": True,
        "provider": "openai",
        "model": "yaml-model",
        "timeout_seconds": 30,
    }


def test_ai_configuration_cli_overrides_environment(
    monkeypatch,
    tmp_path,
):
    yaml_file = tmp_path / "qa-engine.yaml"
    yaml_file.write_text(
        """
environments:
  staging:
    base_url: "https://staging.example.com"
    browser: chromium
    headless: true
    timeout: 30000
    ai:
      enabled: false
      provider: openai
      model: yaml-model
""",
        encoding="utf-8",
    )

    monkeypatch.setenv("PRAMAN_AI_MODEL", "env-model")

    sources = build_standard_pipeline(
        file_path=str(yaml_file),
        env=Environment.STAGING,
        cli_args=["--ai-model", "cli-model"],
    )

    result = resolve_config(sources)

    assert result["ai"]["model"] == "cli-model"
    assert result["ai"]["enabled"] is False
    assert result["ai"]["provider"] == "openai"


def test_ai_configuration_remains_disabled_by_default(
    monkeypatch,
    tmp_path,
):
    for name in (
        "PRAMAN_AI_ENABLED",
        "PRAMAN_AI_PROVIDER",
        "PRAMAN_AI_MODEL",
        "PRAMAN_AI_TIMEOUT_SECONDS",
        "PRAMAN_AI_MAX_EVIDENCE_EVENTS",
        "PRAMAN_AI_MAX_OUTPUT_TOKENS",
        "PRAMAN_AI_ALLOW_EXTERNAL_DATA",
    ):
        monkeypatch.delenv(name, raising=False)

    yaml_file = tmp_path / "qa-engine.yaml"
    yaml_file.write_text(
        """
environments:
  staging:
    base_url: "https://staging.example.com"
    browser: chromium
    headless: true
    timeout: 30000
""",
        encoding="utf-8",
    )

    sources = build_standard_pipeline(
        file_path=str(yaml_file),
        env=Environment.STAGING,
        cli_args=[],
    )

    result = resolve_config(sources)

    assert "ai" not in result


@pytest.mark.parametrize(
    ("environment_name", "environment_value"),
    [
        ("PRAMAN_AI_ENABLED", "yes"),
        ("PRAMAN_AI_TIMEOUT_SECONDS", "invalid"),
        ("PRAMAN_AI_MAX_EVIDENCE_EVENTS", "0"),
        ("PRAMAN_AI_MAX_OUTPUT_TOKENS", "-1"),
        ("PRAMAN_AI_ALLOW_EXTERNAL_DATA", "yes"),
    ],
)
def test_invalid_ai_environment_configuration_fails(
    monkeypatch,
    tmp_path,
    environment_name,
    environment_value,
):
    yaml_file = tmp_path / "qa-engine.yaml"
    yaml_file.write_text(
        """
environments:
  staging:
    base_url: "https://staging.example.com"
    browser: chromium
    headless: true
    timeout: 30000
""",
        encoding="utf-8",
    )

    monkeypatch.setenv(environment_name, environment_value)

    sources = build_standard_pipeline(
        file_path=str(yaml_file),
        env=Environment.STAGING,
        cli_args=[],
    )

    with pytest.raises(ValueError, match=environment_name):
        resolve_config(sources)
