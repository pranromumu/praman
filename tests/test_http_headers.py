
import pytest

from framework.http_headers import (
    contains_control_characters,
    is_valid_header_name,
)


@pytest.mark.parametrize(
    "name",
    [
        "Accept",
        "Content-Type",
        "X-Client",
        "X_Custom",
        "X~Version",
        "123",
        "!#$%&'*+-.^_`|~",
    ],
)
def test_is_valid_header_name_accepts_valid_names(name):
    assert is_valid_header_name(name) is True


@pytest.mark.parametrize(
    "name",
    [
        "",
        " ",
        "Bad Header",
        "X:Injected",
        "X\tInjected",
        "X\nInjected",
        "X\rInjected",
        "X\x00Injected",
        "X\x7fInjected",
        "Café",
    ],
)
def test_is_valid_header_name_rejects_invalid_names(name):
    assert is_valid_header_name(name) is False


@pytest.mark.parametrize(
    "name",
    [
        None,
        123,
        [],
        {},
    ],
)
def test_is_valid_header_name_rejects_non_string_values(name):
    assert is_valid_header_name(name) is False


def test_contains_control_characters_accepts_normal_text():
    assert contains_control_characters("application/json") is False


@pytest.mark.parametrize(
    "value",
    [
        "value\x00invalid",
        "value\x01invalid",
        "value\x08invalid",
        "value\x0binvalid",
        "value\x1finvalid",
        "value\x7finvalid",
    ],
)
def test_contains_control_characters_rejects_control_characters(value):
    assert contains_control_characters(value) is True


def test_contains_control_characters_rejects_horizontal_tab_by_default():
    assert contains_control_characters("value\twith-tab") is True


def test_contains_control_characters_allows_horizontal_tab_when_configured():
    assert (
        contains_control_characters(
            "value\twith-tab",
            allow_horizontal_tab=True,
        )
        is False
    )


def test_contains_control_characters_still_rejects_other_controls_when_tab_allowed():
    assert (
        contains_control_characters(
            "value\twith-\x01-control",
            allow_horizontal_tab=True,
        )
        is True
    )


@pytest.mark.parametrize(
    "value",
    [
        None,
        123,
        [],
        {},
    ],
)
def test_contains_control_characters_handles_non_string_values(value):
    assert contains_control_characters(value) is False


def test_contains_control_characters_accepts_unicode_text():
    assert contains_control_characters("Pramān café 日本語") is False