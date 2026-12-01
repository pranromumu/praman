from dataclasses import FrozenInstanceError

import pytest

from framework.config.api_settings import ApiSettings


def test_api_settings_defaults_to_empty_headers():
    settings = ApiSettings.from_config()

    assert dict(settings.HEADERS) == {}


def test_api_settings_accepts_valid_headers():
    settings = ApiSettings.from_config(
        {
            "headers": {
                "Accept": "application/json",
                "X-Client": "praman",
            }
        }
    )

    assert dict(settings.HEADERS) == {
        "Accept": "application/json",
        "X-Client": "praman",
    }


def test_api_settings_rejects_non_dictionary_configuration():
    with pytest.raises(
        ValueError,
        match="API configuration must be a dictionary",
    ):
        ApiSettings.from_config("invalid")


def test_api_settings_rejects_unknown_fields():
    with pytest.raises(
        ValueError,
        match="Unexpected API configuration field",
    ):
        ApiSettings.from_config({"token": "secret"})


@pytest.mark.parametrize(
    "headers",
    [
        None,
        "invalid",
        ["Accept", "application/json"],
        123,
    ],
)
def test_api_settings_rejects_invalid_headers_container(headers):
    with pytest.raises(
        ValueError,
        match="API headers must be a dictionary",
    ):
        ApiSettings.from_config({"headers": headers})


@pytest.mark.parametrize(
    "headers",
    [
        {"": "value"},
        {"   ": "value"},
        {123: "value"},
    ],
)
def test_api_settings_rejects_invalid_header_names(headers):
    with pytest.raises(
        ValueError,
        match="API header names must be non-empty strings",
    ):
        ApiSettings.from_config({"headers": headers})


def test_api_settings_rejects_non_string_header_values():
    with pytest.raises(
        ValueError,
        match="must have a string value",
    ):
        ApiSettings.from_config(
            {"headers": {"Accept": 123}}
        )


@pytest.mark.parametrize("value", ["hello\rworld", "hello\nworld"])
def test_api_settings_rejects_newlines_in_header_values(value):
    with pytest.raises(
        ValueError,
        match="cannot contain newline characters",
    ):
        ApiSettings.from_config(
            {"headers": {"X-Test": value}}
        )


def test_api_settings_rejects_case_insensitive_duplicate_headers():
    with pytest.raises(
        ValueError,
        match="Duplicate API header name",
    ):
        ApiSettings.from_config(
            {
                "headers": {
                    "Accept": "application/json",
                    "accept": "text/plain",
                }
            }
        )


def test_api_settings_headers_are_immutable():
    settings = ApiSettings.from_config(
        {"headers": {"Accept": "application/json"}}
    )

    with pytest.raises(TypeError):
        settings.HEADERS["Accept"] = "text/plain"


def test_api_settings_field_cannot_be_reassigned():
    settings = ApiSettings.from_config()

    with pytest.raises(FrozenInstanceError):
        settings.HEADERS = {"Accept": "application/json"}


def test_api_settings_direct_construction_is_immutable():
    original_headers = {
        "Accept": "application/json",
    }

    settings = ApiSettings(HEADERS=original_headers)

    # Mutating the original dictionary must not affect settings.
    original_headers["Accept"] = "text/plain"

    assert settings.HEADERS["Accept"] == "application/json"

    # Mutating the settings headers must also fail.
    with pytest.raises(TypeError):
        settings.HEADERS["Accept"] = "text/html"


def test_api_settings_direct_construction_rejects_invalid_headers():
    with pytest.raises(
        ValueError,
        match="must have a string value",
    ):
        ApiSettings(HEADERS={"Accept": 123})


def test_api_settings_accepts_bearer_authentication():
    settings = ApiSettings.from_config(
        {
            "authentication": {
                "type": "bearer",
                "token_env": "PRAMAN_API_TOKEN",
            }
        }
    )

    assert settings.AUTHENTICATION.TYPE == "bearer"
    assert settings.AUTHENTICATION.TOKEN_ENV == "PRAMAN_API_TOKEN"


def test_api_settings_defaults_to_no_authentication():
    settings = ApiSettings.from_config()

    assert settings.AUTHENTICATION is None


def test_api_settings_rejects_unsupported_authentication_type():
    with pytest.raises(ValueError, match="Unsupported authentication type"):
        ApiSettings.from_config(
            {
                "authentication": {
                    "type": "basic",
                    "token_env": "PRAMAN_API_TOKEN",
                }
            }
        )


def test_api_settings_rejects_missing_token_environment_variable():
    with pytest.raises(ValueError, match="token_env"):
        ApiSettings.from_config(
            {
                "authentication": {
                    "type": "bearer",
                }
            }
        )


def test_api_settings_rejects_authorization_header_with_authentication():
    with pytest.raises(ValueError, match="Authorization"):
        ApiSettings.from_config(
            {
                "headers": {
                    "Authorization": "custom-value",
                },
                "authentication": {
                    "type": "bearer",
                    "token_env": "PRAMAN_API_TOKEN",
                },
            }
        )

@pytest.mark.parametrize(
    "auth_type",
    [" BEARER ", "Bearer", "BEARER"],
)
def test_api_settings_normalizes_authentication_type(auth_type):
    from framework.config.api_settings import ApiAuthenticationSettings

    settings = ApiAuthenticationSettings(
        TYPE=auth_type,
        TOKEN_ENV="PRAMAN_API_TOKEN",
    )

    assert settings.TYPE == "bearer"


@pytest.mark.parametrize(
    "token_env, expected_message",
    [
        ("", "non-empty string"),
        ("   ", "non-empty string"),
        ("123TOKEN", "valid environment variable name"),
        ("TOKEN-NAME", "valid environment variable name"),
        ("TOKEN.NAME", "valid environment variable name"),
        ("TOKEN NAME", "valid environment variable name"),
    ],
)
def test_api_settings_rejects_invalid_token_environment_names(
    token_env,
    expected_message,
):
    from framework.config.api_settings import ApiAuthenticationSettings

    with pytest.raises(ValueError, match=expected_message):
        ApiAuthenticationSettings(
            TYPE="bearer",
            TOKEN_ENV=token_env,
        )


@pytest.mark.parametrize(
    "authentication",
    [
        "invalid",
        [],
        123,
    ],
)
def test_api_settings_rejects_non_dictionary_authentication(
    authentication,
):
    with pytest.raises(
        ValueError,
        match="API authentication configuration must be a dictionary",
    ):
        ApiSettings.from_config({"authentication": authentication})

def test_api_settings_rejects_unknown_authentication_fields():
    with pytest.raises(
        ValueError,
        match="Unexpected API authentication field",
    ):
        ApiSettings.from_config(
            {
                "authentication": {
                    "type": "bearer",
                    "token_env": "PRAMAN_API_TOKEN",
                    "password": "secret",
                }
            }
        )


def test_api_settings_rejects_missing_authentication_type():
    with pytest.raises(
        ValueError,
        match="requires a 'type' field",
    ):
        ApiSettings.from_config(
            {
                "authentication": {
                    "token_env": "PRAMAN_API_TOKEN",
                }
            }
        )


@pytest.mark.parametrize(
    "authentication",
    [
        "invalid",
        {},
        123,
    ],
)
def test_api_settings_direct_construction_rejects_invalid_authentication(
    authentication,
):
    with pytest.raises(
        ValueError,
        match="ApiAuthenticationSettings instance or None",
    ):
        ApiSettings(AUTHENTICATION=authentication)


@pytest.mark.parametrize(
    "value",
    [
        "value\x00invalid",
        "value\x01invalid",
        "value\x7finvalid",
    ],
)
def test_api_settings_rejects_control_characters_in_header_values(value):
    with pytest.raises(
        ValueError,
        match="cannot contain control characters",
    ):
        ApiSettings.from_config(
            {"headers": {"X-Test": value}}
        )


def test_api_settings_allows_horizontal_tab_in_header_values():
    settings = ApiSettings.from_config(
        {"headers": {"X-Test": "value\twith-tab"}}
    )

    assert settings.HEADERS["X-Test"] == "value\twith-tab"

def test_api_settings_rejects_empty_authentication_configuration():
    with pytest.raises(
        ValueError,
        match="requires a 'type' field",
    ):
        ApiSettings.from_config(
            {"authentication": {}}
        )