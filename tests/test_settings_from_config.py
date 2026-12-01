import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import pytest
from dataclasses import FrozenInstanceError
from framework.config.settings import Settings
from framework.config.browser_settings import BrowserSettings

def test_1_complete_configuration():
    config = {
        "base_url": "https://test.example.com",
        "browser": "firefox",
        "headless": True,
        "timeout": 10000
    }
    settings = Settings.from_config(config)
    
    assert settings.BASE_URL == "https://test.example.com"
    assert settings.BROWSER == "firefox"
    assert settings.HEADLESS is True
    assert settings.TIMEOUT == 10000

def test_2_browser_default():
    config = {
        "base_url": "https://test.example.com",
        "headless": True,
        "timeout": 10000
    }
    settings = Settings.from_config(config)
    assert settings.BROWSER == "chromium"

def test_3_invalid_browser():
    config = {
        "base_url": "https://test.example.com",
        "browser": "safari",
        "headless": True,
        "timeout": 10000
    }
    with pytest.raises(ValueError, match="BROWSER must be one of"):
        Settings.from_config(config)

def test_4_invalid_timeout():
    config = {
        "base_url": "https://test.example.com",
        "browser": "firefox",
        "headless": True,
        "timeout": -1
    }
    with pytest.raises(ValueError, match="TIMEOUT must be an integer greater than 0"):
        Settings.from_config(config)

def test_5_missing_required_field():
    config = {
        "browser": "firefox",
        "headless": True,
        "timeout": 10000
    }
    with pytest.raises(ValueError, match="Missing required configuration field"):
        Settings.from_config(config)

def test_6_multiple_validation_errors():
    config = {
        "base_url": "",
        "browser": "safari",
        "headless": "false",
        "timeout": -1
    }
    with pytest.raises(ValueError) as exc_info:
        Settings.from_config(config)
        
    error_message = str(exc_info.value)
    
    assert "BASE_URL cannot be empty" in error_message
    assert "BROWSER must be one of" in error_message
    assert "HEADLESS must be a boolean" in error_message
    assert "TIMEOUT must be an integer greater than 0" in error_message

def test_7_immutability():
    config = {
        "base_url": "https://test.example.com",
        "browser": "firefox",
        "headless": True,
        "timeout": 10000
    }
    settings = Settings.from_config(config)
    
    with pytest.raises(FrozenInstanceError):
        settings.BROWSER = "webkit"

def test_missing_required_field_stops_before_value_validation():
    config = {
        "browser": "safari",
    }
    with pytest.raises(ValueError) as exc_info:
        Settings.from_config(config)

    error_message = str(exc_info.value)

    assert "Missing required configuration field(s)" in error_message
    assert "base_url" in error_message
    assert "headless" in error_message
    assert "timeout" in error_message
    assert "BROWSER must be one of" not in error_message

def test_settings_are_independent_of_input_config_mutations():
    config = {
        "base_url": "https://test.example.com",
        "browser": "firefox",
        "headless": True,
        "timeout": 10000,
    }

    settings = Settings.from_config(config)

    config["base_url"] = "https://changed.example.com"
    config["browser"] = "webkit"
    config["headless"] = False
    config["timeout"] = 5000

    assert settings.BASE_URL == "https://test.example.com"
    assert settings.BROWSER == "firefox"
    assert settings.HEADLESS is True
    assert settings.TIMEOUT == 10000

def test_browser_settings_default_in_main_settings():
    settings = Settings(
        BASE_URL="https://example.com",
        HEADLESS=True,
        TIMEOUT=30000,
    )

    assert settings.BROWSER_SETTINGS == BrowserSettings()

def test_browser_settings_from_main_config():
    config = {
        "base_url": "https://example.com",
        "headless": True,
        "timeout": 30000,
        "browser_settings": {
            "viewport": {
                "width": 1920,
                "height": 1080,
            },
            "locale": "en-GB",
            "timezone_id": "Europe/London",
            "ignore_https_errors": True,
        },
    }

    settings = Settings.from_config(config)

    assert settings.BROWSER_SETTINGS.VIEWPORT_WIDTH == 1920
    assert settings.BROWSER_SETTINGS.VIEWPORT_HEIGHT == 1080
    assert settings.BROWSER_SETTINGS.LOCALE == "en-GB"
    assert settings.BROWSER_SETTINGS.TIMEZONE_ID == "Europe/London"
    assert settings.BROWSER_SETTINGS.IGNORE_HTTPS_ERRORS is True

def test_main_config_rejects_explicit_null_browser_settings():
    config = {
        "base_url": "https://example.com",
        "headless": True,
        "timeout": 30000,
        "browser_settings": None,
    }

    with pytest.raises(
        ValueError,
        match="browser_settings must be a dictionary",
    ):
        Settings.from_config(config)

def test_invalid_browser_settings_rejected_by_main_settings():
    config = {
        "base_url": "https://example.com",
        "headless": True,
        "timeout": 30000,
        "browser_settings": {
            "viewport": {"width": 0},
        },
    }

    with pytest.raises(ValueError, match="VIEWPORT_WIDTH"):
        Settings.from_config(config)

def test_main_settings_reject_invalid_browser_settings_type():
    settings = Settings(
        BASE_URL="https://example.com",
        HEADLESS=True,
        TIMEOUT=30000,
        BROWSER_SETTINGS="invalid",
    )

    with pytest.raises(ValueError, match="BROWSER_SETTINGS"):
        settings.validate()


def test_unknown_configuration_field_is_rejected():
    config = {
        "base_url": "https://example.com",
        "headless": True,
        "timeout": 30000,
        "unknown_option": "unexpected",
    }

    with pytest.raises(
        ValueError,
        match="Unexpected configuration field: 'unknown_option'",
    ):
        Settings.from_config(config)

def test_main_settings_parses_api_bearer_authentication():
    config = {
        "base_url": "https://api.example.com",
        "headless": True,
        "timeout": 30000,
        "api": {
            "authentication": {
                "type": "bearer",
                "token_env": "PRAMAN_API_TOKEN",
            }
        },
    }

    settings = Settings.from_config(config)

    assert settings.API.AUTHENTICATION is not None
    assert settings.API.AUTHENTICATION.TYPE == "bearer"
    assert (
        settings.API.AUTHENTICATION.TOKEN_ENV
        == "PRAMAN_API_TOKEN"
    )


def test_main_settings_parses_api_headers():
    config = {
        "base_url": "https://api.example.com",
        "headless": True,
        "timeout": 30000,
        "api": {
            "headers": {
                "Accept": "application/json",
                "X-Client": "praman",
            }
        },
    }

    settings = Settings.from_config(config)

    assert dict(settings.API.HEADERS) == {
        "Accept": "application/json",
        "X-Client": "praman",
    }


def test_main_settings_rejects_invalid_api_authentication():
    config = {
        "base_url": "https://api.example.com",
        "headless": True,
        "timeout": 30000,
        "api": {
            "authentication": {
                "type": "basic",
                "token_env": "PRAMAN_API_TOKEN",
            }
        },
    }

    with pytest.raises(
        ValueError,
        match="Unsupported authentication type",
    ):
        Settings.from_config(config)


@pytest.mark.parametrize(
    "api_config",
    [
        "invalid",
        [],
        123,
    ],
)
def test_main_settings_rejects_non_dictionary_api_configuration(
    api_config,
):
    config = {
        "base_url": "https://api.example.com",
        "headless": True,
        "timeout": 30000,
        "api": api_config,
    }

    with pytest.raises(
        ValueError,
        match="API configuration must be a dictionary",
    ):
        Settings.from_config(config)


def test_main_config_rejects_explicit_null_api_settings():
    config = {
        "base_url": "https://api.example.com",
        "headless": True,
        "timeout": 30000,
        "api": None,
    }

    with pytest.raises(
        ValueError,
        match="api must be a dictionary",
    ):
        Settings.from_config(config)
