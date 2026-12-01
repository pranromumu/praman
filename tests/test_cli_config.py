import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import pytest
from framework.config.cli_config import parse_cli_arguments

def test_no_cli_arguments_returns_empty_dict():
    result = parse_cli_arguments([])
    assert result == {}

def test_browser_override():
    result = parse_cli_arguments(["--browser", "firefox"])
    assert result == {"browser": "firefox"}

def test_base_url_override():
    result = parse_cli_arguments(["--base-url", "https://ci.example.com"])
    assert result == {"base_url": "https://ci.example.com"}

def test_timeout_string_converted_to_int():
    result = parse_cli_arguments(["--timeout", "60000"])
    assert result == {"timeout": 60000}
    assert isinstance(result["timeout"], int)

def test_headless_true_string_converted_to_bool():
    result = parse_cli_arguments(["--headless", "true"])
    assert result == {"headless": True}
    assert isinstance(result["headless"], bool)

def test_headless_false_string_converted_to_bool():
    result = parse_cli_arguments(["--headless", "false"])
    assert result == {"headless": False}

def test_invalid_headless_raises_error():
    with pytest.raises(ValueError, match="Invalid value for --headless"):
        parse_cli_arguments(["--headless", "maybe"])

def test_invalid_timeout_raises_error():
    with pytest.raises(ValueError, match="Invalid value for --timeout"):
        parse_cli_arguments(["--timeout", "abc"])

def test_unsupported_browser_not_rejected_here():
    result = parse_cli_arguments(["--browser", "safari"])
    assert result == {"browser": "safari"}

def test_multiple_values_together():
    result = parse_cli_arguments([
        "--base-url", "https://api.example.com",
        "--browser", "webkit",
        "--headless", "true",
        "--timeout", "10000"
    ])
    assert result == {
        "base_url": "https://api.example.com",
        "browser": "webkit",
        "headless": True,
        "timeout": 10000
    }


def test_version_policy_override():
    result = parse_cli_arguments(["--version-policy", "lowest"])
    assert result == {"version_policy": "lowest"}


def test_browser_viewport_dimensions():
    result = parse_cli_arguments([
        "--browser-viewport-width", "1920",
        "--browser-viewport-height", "1080",
    ])

    assert result == {
        "browser_settings": {
            "viewport": {
                "width": 1920,
                "height": 1080,
            }
        }
    }


def test_browser_locale_override():
    result = parse_cli_arguments(["--browser-locale", "en-GB"])

    assert result == {
        "browser_settings": {"locale": "en-GB"}
    }


def test_browser_timezone_override():
    result = parse_cli_arguments([
        "--browser-timezone-id", "Europe/London"
    ])

    assert result == {
        "browser_settings": {
            "timezone_id": "Europe/London"
        }
    }


def test_browser_ignore_https_errors_true():
    result = parse_cli_arguments([
        "--browser-ignore-https-errors", "true"
    ])

    assert result == {
        "browser_settings": {
            "ignore_https_errors": True
        }
    }


def test_browser_ignore_https_errors_false():
    result = parse_cli_arguments([
        "--browser-ignore-https-errors", "false"
    ])

    assert result == {
        "browser_settings": {
            "ignore_https_errors": False
        }
    }


def test_invalid_viewport_width_raises_error():
    with pytest.raises(
        ValueError,
        match="Invalid value for --browser-viewport-width",
    ):
        parse_cli_arguments([
            "--browser-viewport-width", "abc"
        ])


def test_invalid_viewport_height_raises_error():
    with pytest.raises(
        ValueError,
        match="Invalid value for --browser-viewport-height",
    ):
        parse_cli_arguments([
            "--browser-viewport-height", "abc"
        ])


def test_invalid_browser_ignore_https_errors_raises_error():
    with pytest.raises(
        ValueError,
        match="Invalid value for --browser-ignore-https-errors",
    ):
        parse_cli_arguments([
            "--browser-ignore-https-errors", "maybe"
        ])


def test_unknown_arguments_are_ignored():
    result = parse_cli_arguments([
        "--browser", "firefox",
        "--pytest-option", "some-value",
    ])

    assert result == {"browser": "firefox"}


@pytest.mark.parametrize(
    "value, expected",
    [
        ("TRUE", True),
        ("FALSE", False),
        (" True ", True),
        (" False ", False),
    ],
)
def test_headless_accepts_case_and_whitespace_variations(
    value,
    expected,
):
    result = parse_cli_arguments(["--headless", value])

    assert result == {"headless": expected}

def test_browser_viewport_width_only():
    result = parse_cli_arguments([
        "--browser-viewport-width", "1920",
    ])

    assert result == {
        "browser_settings": {
            "viewport": {
                "width": 1920,
            }
        }
    }
