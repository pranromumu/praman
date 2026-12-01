
import pytest

from framework.config.environment import Environment
from framework.config.settings import Settings


def test_yaml_configuration_loads_without_overrides(monkeypatch, tmp_path):
    yaml_content = """
environments:
  staging:
    base_url: "https://staging.client.com"
    browser: firefox
    headless: true
    timeout: 30000
"""

    temp_file = tmp_path / "qa-engine.yaml"
    temp_file.write_text(yaml_content, encoding="utf-8")

    monkeypatch.delenv("PRAMAN_BROWSER", raising=False)
    monkeypatch.delenv("PRAMAN_TIMEOUT", raising=False)

    settings = Settings.from_config_file(
        str(temp_file),
        Environment.STAGING,
        cli_args=[],
    )

    assert settings.BROWSER == "firefox"
    assert settings.TIMEOUT == 30000


def test_environment_overrides_yaml_configuration(monkeypatch, tmp_path):
    yaml_content = """
environments:
  staging:
    base_url: "https://staging.client.com"
    browser: chromium
    headless: true
    timeout: 30000
"""

    temp_file = tmp_path / "qa-engine.yaml"
    temp_file.write_text(yaml_content, encoding="utf-8")

    monkeypatch.setenv("PRAMAN_BROWSER", "firefox")

    settings = Settings.from_config_file(
        str(temp_file),
        Environment.STAGING,
        cli_args=[],
    )

    assert settings.BROWSER == "firefox"


def test_cli_overrides_environment_configuration(monkeypatch, tmp_path):
    yaml_content = """
environments:
  staging:
    base_url: "https://staging.client.com"
    browser: chromium
    headless: true
    timeout: 30000
"""

    temp_file = tmp_path / "qa-engine.yaml"
    temp_file.write_text(yaml_content, encoding="utf-8")

    monkeypatch.setenv("PRAMAN_BROWSER", "firefox")

    settings = Settings.from_config_file(
        str(temp_file),
        Environment.STAGING,
        cli_args=["--browser", "webkit"],
    )

    assert settings.BROWSER == "webkit"


def test_partial_overrides_merge_values_from_multiple_sources(
    monkeypatch,
    tmp_path,
):
    yaml_content = """
environments:
  staging:
    base_url: "https://staging.client.com"
    browser: chromium
    headless: true
    timeout: 30000
"""

    temp_file = tmp_path / "qa-engine.yaml"
    temp_file.write_text(yaml_content, encoding="utf-8")

    monkeypatch.delenv("PRAMAN_BASE_URL", raising=False)
    monkeypatch.delenv("PRAMAN_BROWSER", raising=False)
    monkeypatch.delenv("PRAMAN_HEADLESS", raising=False)
    monkeypatch.delenv("PRAMAN_TIMEOUT", raising=False)

    monkeypatch.setenv("PRAMAN_HEADLESS", "false")

    settings = Settings.from_config_file(
        str(temp_file),
        Environment.STAGING,
        cli_args=["--browser", "firefox"],
    )

    assert settings.BASE_URL == "https://staging.client.com"
    assert settings.BROWSER == "firefox"
    assert settings.HEADLESS is False
    assert settings.TIMEOUT == 30000


def test_invalid_final_configuration_is_rejected(monkeypatch, tmp_path):
    yaml_content = """
environments:
  staging:
    base_url: "https://staging.client.com"
    browser: chromium
    headless: true
    timeout: 30000
"""

    temp_file = tmp_path / "qa-engine.yaml"
    temp_file.write_text(yaml_content, encoding="utf-8")

    monkeypatch.setenv("PRAMAN_BROWSER", "safari")

    with pytest.raises(ValueError, match="BROWSER must be one of"):
        Settings.from_config_file(
            str(temp_file),
            Environment.STAGING,
            cli_args=[],
        )


def test_valid_override_replaces_invalid_yaml_value(monkeypatch, tmp_path):
    yaml_content = """
environments:
  staging:
    base_url: "https://staging.client.com"
    browser: safari
    headless: true
    timeout: 30000
"""

    temp_file = tmp_path / "qa-engine.yaml"
    temp_file.write_text(yaml_content, encoding="utf-8")

    monkeypatch.setenv("PRAMAN_BROWSER", "firefox")

    settings = Settings.from_config_file(
        str(temp_file),
        Environment.STAGING,
        cli_args=["--browser", "webkit"],
    )

    assert settings.BROWSER == "webkit"


def test_browser_settings_load_through_configuration_pipeline(tmp_path):
    yaml_content = """
environments:
  staging:
    base_url: "https://staging.client.com"
    headless: true
    timeout: 30000
    browser_settings:
      viewport:
        width: 1920
        height: 1080
      locale: "en-GB"
      timezone_id: "Europe/London"
      ignore_https_errors: true
"""

    config_file = tmp_path / "qa-engine.yaml"
    config_file.write_text(yaml_content, encoding="utf-8")

    settings = Settings.from_config_file(
        str(config_file),
        Environment.STAGING,
        cli_args=[],
    )

    assert settings.BROWSER_SETTINGS.VIEWPORT_WIDTH == 1920
    assert settings.BROWSER_SETTINGS.VIEWPORT_HEIGHT == 1080
    assert settings.BROWSER_SETTINGS.LOCALE == "en-GB"
    assert settings.BROWSER_SETTINGS.TIMEZONE_ID == "Europe/London"
    assert settings.BROWSER_SETTINGS.IGNORE_HTTPS_ERRORS is True


def test_browser_settings_defaults_through_configuration_pipeline(tmp_path):
    yaml_content = """
environments:
  staging:
    base_url: "https://staging.client.com"
    headless: true
    timeout: 30000
"""

    config_file = tmp_path / "qa-engine.yaml"
    config_file.write_text(yaml_content, encoding="utf-8")

    settings = Settings.from_config_file(
        str(config_file),
        Environment.STAGING,
        cli_args=[],
    )

    assert settings.BROWSER_SETTINGS.VIEWPORT_WIDTH == 1280
    assert settings.BROWSER_SETTINGS.VIEWPORT_HEIGHT == 720
    assert settings.BROWSER_SETTINGS.LOCALE == "en-US"
    assert settings.BROWSER_SETTINGS.TIMEZONE_ID == "UTC"
    assert settings.BROWSER_SETTINGS.IGNORE_HTTPS_ERRORS is False


def test_environment_viewport_override_preserves_yaml_height(
    monkeypatch,
    tmp_path,
):
    yaml_content = """
environments:
  staging:
    base_url: "https://staging.client.com"
    headless: true
    timeout: 30000
    browser_settings:
      viewport:
        width: 1920
        height: 1080
"""

    config_file = tmp_path / "qa-engine.yaml"
    config_file.write_text(yaml_content, encoding="utf-8")

    monkeypatch.setenv("PRAMAN_BROWSER_VIEWPORT_WIDTH", "1366")
    monkeypatch.delenv("PRAMAN_BROWSER_VIEWPORT_HEIGHT", raising=False)

    settings = Settings.from_config_file(
        str(config_file),
        Environment.STAGING,
        cli_args=[],
    )

    assert settings.BROWSER_SETTINGS.VIEWPORT_WIDTH == 1366
    assert settings.BROWSER_SETTINGS.VIEWPORT_HEIGHT == 1080
