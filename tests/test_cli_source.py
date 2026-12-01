
import sys

import pytest

from framework.config.cli_source import CLISource
from framework.contracts.config_source import ConfigSource


def test_no_arguments_returns_empty_dict():
    source = CLISource(args=[])
    result = source.get_config()

    assert result == {}


def test_reads_browser():
    source = CLISource(args=["--browser", "firefox"])
    result = source.get_config()

    assert result == {"browser": "firefox"}


def test_reads_base_url():
    source = CLISource(args=["--base-url", "https://ci.example.com"])
    result = source.get_config()

    assert result == {"base_url": "https://ci.example.com"}


def test_converts_timeout_to_integer():
    source = CLISource(args=["--timeout", "60000"])
    result = source.get_config()

    assert result["timeout"] == 60000
    assert isinstance(result["timeout"], int)


def test_converts_headless_true():
    source = CLISource(args=["--headless", "true"])
    result = source.get_config()

    assert result["headless"] is True
    assert isinstance(result["headless"], bool)


def test_converts_headless_false():
    source = CLISource(args=["--headless", "false"])
    result = source.get_config()

    assert result["headless"] is False


def test_invalid_headless_raises_error():
    source = CLISource(args=["--headless", "maybe"])

    with pytest.raises(ValueError, match="Invalid value for --headless"):
        source.get_config()


def test_invalid_timeout_raises_error():
    source = CLISource(args=["--timeout", "abc"])

    with pytest.raises(ValueError, match="Invalid value for --timeout"):
        source.get_config()


def test_unsupported_browser_passes_through():
    # Parser does not validate business rules.
    source = CLISource(args=["--browser", "safari"])
    result = source.get_config()

    assert result == {"browser": "safari"}


def test_multiple_values_together():
    source = CLISource(
        args=[
            "--base-url", "https://api.example.com",
            "--browser", "webkit",
            "--headless", "true",
            "--timeout", "10000",
        ]
    )

    result = source.get_config()

    assert result == {
        "base_url": "https://api.example.com",
        "browser": "webkit",
        "headless": True,
        "timeout": 10000,
    }


def test_cli_source_implements_config_source():
    source = CLISource(args=[])

    assert isinstance(source, ConfigSource)


def test_default_args_reads_sys_argv(monkeypatch):
    monkeypatch.setattr(
        sys,
        "argv",
        ["praman", "--browser", "firefox"],
    )

    source = CLISource()
    result = source.get_config()

    assert result == {"browser": "firefox"}


def test_negative_timeout_passes_through_for_business_validation():
    source = CLISource(args=["--timeout", "-5"])

    result = source.get_config()

    assert result == {"timeout": -5}


def test_reads_browser_settings():
    source = CLISource(
        args=[
            "--browser-viewport-width", "1920",
            "--browser-viewport-height", "1080",
            "--browser-locale", "en-GB",
            "--browser-timezone-id", "Europe/London",
            "--browser-ignore-https-errors", "true",
        ]
    )

    result = source.get_config()

    assert result["browser_settings"] == {
        "viewport": {
            "width": 1920,
            "height": 1080,
        },
        "locale": "en-GB",
        "timezone_id": "Europe/London",
        "ignore_https_errors": True,
    }


def test_ignores_unrecognized_arguments():
    source = CLISource(
        args=[
            "--browser", "firefox",
            "--pytest-option", "some-value",
        ]
    )

    result = source.get_config()

    assert result == {"browser": "firefox"}


def test_invalid_viewport_width_raises_error():
    source = CLISource(
        args=["--browser-viewport-width", "abc"]
    )

    with pytest.raises(
        ValueError,
        match="Invalid value for --browser-viewport-width",
    ):
        source.get_config()


def test_invalid_viewport_height_raises_error():
    source = CLISource(
        args=["--browser-viewport-height", "abc"]
    )

    with pytest.raises(
        ValueError,
        match="Invalid value for --browser-viewport-height",
    ):
        source.get_config()