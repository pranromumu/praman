
import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import pytest

from framework.config.pipeline_selector import select_pipeline
from framework.config.yaml_source import YAMLSource
from framework.config.env_source import EnvSource
from framework.config.cli_source import CLISource
from framework.config.fake_source import FakeConfigSource
from framework.config.environment import Environment
from framework.config.resolver import resolve_config


def test_standard_pipeline_selects_sources_in_correct_order():
    sources = select_pipeline(
        "standard",
        file_path="qa-engine.yaml",
        env=Environment.STAGING,
        cli_args=[],
    )

    assert isinstance(sources[0].source, YAMLSource)
    assert isinstance(sources[1].source, EnvSource)
    assert isinstance(sources[2].source, CLISource)


def test_test_pipeline_selects_sources_in_correct_order():
    sources = select_pipeline(
        "test",
        fake_config={"base_url": "https://test.com"},
        cli_args=[],
    )

    assert isinstance(sources[0].source, FakeConfigSource)
    assert isinstance(sources[1].source, EnvSource)
    assert isinstance(sources[2].source, CLISource)


def test_standard_pipeline_resolves(monkeypatch, tmp_path):
    yaml_content = """
environments:
  staging:
    base_url: "https://staging.com"
    browser: chromium
    headless: true
    timeout: 30000
"""

    yaml_file = tmp_path / "qa-engine.yaml"
    yaml_file.write_text(yaml_content)

    monkeypatch.delenv("PRAMAN_BROWSER", raising=False)

    sources = select_pipeline(
        "standard",
        file_path=str(yaml_file),
        env=Environment.STAGING,
        cli_args=[],
    )

    result = resolve_config(sources)

    assert result["browser"] == "chromium"
    assert result["base_url"] == "https://staging.com"


def test_test_pipeline_resolves(monkeypatch):
    fake_config = {
        "base_url": "https://test.com",
        "browser": "chromium",
        "headless": True,
        "timeout": 30000,
    }

    monkeypatch.setenv("PRAMAN_BROWSER", "firefox")

    sources = select_pipeline(
        "test",
        fake_config=fake_config,
        cli_args=[],
    )

    result = resolve_config(sources)

    assert result["browser"] == "firefox"
    assert result["base_url"] == "https://test.com"


def test_unknown_pipeline_error_lists_supported_pipelines():
    with pytest.raises(ValueError) as exc_info:
        select_pipeline("unknown", cli_args=[])

    message = str(exc_info.value)

    assert "Unknown pipeline name: 'unknown'." in message
    assert "standard" in message
    assert "test" in message
    assert "ci" in message
