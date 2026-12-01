
import pytest

from framework.config.cli_source import CLISource
from framework.config.env_source import EnvSource
from framework.config.environment import Environment
from framework.config.failure_policy import FailurePolicy
from framework.config.pipeline_builder import build_standard_pipeline
from framework.config.resolver import resolve_config
from framework.config.source_spec import SourceSpec
from framework.config.yaml_source import YAMLSource


def test_standard_pipeline_has_correct_sources_and_order():
    sources = build_standard_pipeline(
        "qa-engine.yaml",
        Environment.STAGING,
    )

    assert len(sources) == 3
    assert all(isinstance(source, SourceSpec) for source in sources)

    assert isinstance(sources[0].source, YAMLSource)
    assert isinstance(sources[1].source, EnvSource)
    assert isinstance(sources[2].source, CLISource)


def test_all_standard_pipeline_sources_are_required():
    sources = build_standard_pipeline(
        "qa-engine.yaml",
        Environment.STAGING,
    )

    assert all(
        source.failure_policy == FailurePolicy.REQUIRED
        for source in sources
    )


def test_builder_passes_arguments_to_sources():
    file_path = "custom.yaml"
    env = Environment.PRODUCTION
    cli_args = ["--browser", "firefox"]

    sources = build_standard_pipeline(
        file_path=file_path,
        env=env,
        cli_args=cli_args,
    )

    assert sources[0].source._file_path == file_path
    assert sources[0].source._env == env
    assert sources[2].source._args == cli_args


def test_cli_overrides_environment_and_yaml(monkeypatch, tmp_path):
    yaml_file = tmp_path / "qa-engine.yaml"
    yaml_file.write_text(
        """
environments:
  staging:
    base_url: "https://staging.com"
    browser: chromium
    headless: true
    timeout: 30000
""",
        encoding="utf-8",
    )

    monkeypatch.setenv("PRAMAN_BROWSER", "firefox")

    sources = build_standard_pipeline(
        file_path=str(yaml_file),
        env=Environment.STAGING,
        cli_args=["--browser", "webkit"],
    )

    result = resolve_config(sources)

    assert result["browser"] == "webkit"
    assert result["base_url"] == "https://staging.com"


def test_environment_overrides_yaml_when_cli_does_not_override(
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
""",
        encoding="utf-8",
    )

    monkeypatch.setenv("PRAMAN_BROWSER", "firefox")

    sources = build_standard_pipeline(
        file_path=str(yaml_file),
        env=Environment.STAGING,
        cli_args=[],
    )

    result = resolve_config(sources)

    assert result["browser"] == "firefox"
    assert result["base_url"] == "https://staging.example.com"


def test_invalid_environment_override_is_not_silently_ignored(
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
""",
        encoding="utf-8",
    )

    monkeypatch.setenv("PRAMAN_TIMEOUT", "invalid")

    sources = build_standard_pipeline(
        file_path=str(yaml_file),
        env=Environment.STAGING,
        cli_args=[],
    )

    with pytest.raises(ValueError, match="PRAMAN_TIMEOUT"):
        resolve_config(sources)


def test_invalid_cli_override_is_not_silently_ignored(tmp_path):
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
        cli_args=["--timeout", "invalid"],
    )

    with pytest.raises(ValueError, match="--timeout"):
        resolve_config(sources)