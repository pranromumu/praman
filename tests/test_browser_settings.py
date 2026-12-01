
from dataclasses import FrozenInstanceError

import pytest

from framework.config.browser_settings import BrowserSettings


def test_browser_settings_defaults():
    settings = BrowserSettings()

    assert settings.VIEWPORT_WIDTH == 1280
    assert settings.VIEWPORT_HEIGHT == 720
    assert settings.LOCALE == "en-US"
    assert settings.TIMEZONE_ID == "UTC"
    assert settings.IGNORE_HTTPS_ERRORS is False


def test_browser_settings_from_config():
    settings = BrowserSettings.from_config(
        {
            "viewport": {
                "width": 1920,
                "height": 1080,
            },
            "locale": "en-GB",
            "timezone_id": "Europe/London",
            "ignore_https_errors": True,
        }
    )

    assert settings.VIEWPORT_WIDTH == 1920
    assert settings.VIEWPORT_HEIGHT == 1080
    assert settings.LOCALE == "en-GB"
    assert settings.TIMEZONE_ID == "Europe/London"
    assert settings.IGNORE_HTTPS_ERRORS is True


def test_browser_settings_are_immutable():
    settings = BrowserSettings()

    with pytest.raises(FrozenInstanceError):
        settings.LOCALE = "en-GB"


@pytest.mark.parametrize(
    "config",
    [
        {"viewport": {"width": 0}},
        {"viewport": {"height": -1}},
        {"viewport": {"width": True}},
        {"locale": ""},
        {"timezone_id": ""},
        {"ignore_https_errors": "true"},
        {"unknown_setting": True},
        {"viewport": {"depth": 100}},
        {"locale": 123},
        {"timezone_id": False},
    ],
)
def test_invalid_browser_settings_are_rejected(config):
    with pytest.raises(ValueError):
        BrowserSettings.from_config(config)


def test_browser_settings_accepts_none():
    settings = BrowserSettings.from_config(None)

    assert settings == BrowserSettings()


def test_browser_settings_partial_viewport_preserves_defaults():
    settings = BrowserSettings.from_config(
        {
            "viewport": {
                "width": 1920,
            }
        }
    )

    assert settings.VIEWPORT_WIDTH == 1920
    assert settings.VIEWPORT_HEIGHT == 720


@pytest.mark.parametrize(
    "config",
    [
        "invalid",
        [],
        123,
    ],
)
def test_browser_settings_rejects_non_dictionary_config(config):
    with pytest.raises(
        ValueError,
        match="Browser settings configuration must be a dictionary",
    ):
        BrowserSettings.from_config(config)


@pytest.mark.parametrize(
    "viewport",
    [
        "invalid",
        [],
        123,
    ],
)
def test_browser_settings_rejects_non_dictionary_viewport(viewport):
    with pytest.raises(
        ValueError,
        match="Browser viewport must be a dictionary",
    ):
        BrowserSettings.from_config({"viewport": viewport})


def test_browser_settings_rejects_invalid_direct_construction():
    with pytest.raises(
        ValueError,
        match="VIEWPORT_WIDTH must be an integer greater than 0",
    ):
        BrowserSettings(VIEWPORT_WIDTH=0)


def test_browser_settings_normalizes_locale_and_timezone():
    settings = BrowserSettings(
        LOCALE=" en-GB ",
        TIMEZONE_ID=" Europe/London ",
    )

    assert settings.LOCALE == "en-GB"
    assert settings.TIMEZONE_ID == "Europe/London"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"LOCALE": "   "},
        {"TIMEZONE_ID": "   "},
        {"VIEWPORT_WIDTH": True},
        {"VIEWPORT_HEIGHT": 0},
        {"IGNORE_HTTPS_ERRORS": "true"},
    ],
)
def test_browser_settings_rejects_invalid_direct_values(kwargs):
    with pytest.raises(ValueError):
        BrowserSettings(**kwargs)


def test_browser_settings_aggregates_validation_errors():
    with pytest.raises(ValueError) as exc_info:
        BrowserSettings(
            VIEWPORT_WIDTH=0,
            VIEWPORT_HEIGHT=-1,
            LOCALE="",
            TIMEZONE_ID="",
            IGNORE_HTTPS_ERRORS="true",
        )

    error_message = str(exc_info.value)

    assert "VIEWPORT_WIDTH" in error_message
    assert "VIEWPORT_HEIGHT" in error_message
    assert "LOCALE" in error_message
    assert "TIMEZONE_ID" in error_message
    assert "IGNORE_HTTPS_ERRORS" in error_message