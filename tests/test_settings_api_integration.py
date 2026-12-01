import pytest
from framework.config.api_settings import ApiSettings
from framework.config.settings import Settings


def _valid_config():
    return {
        "base_url": "https://example.com",
        "headless": True,
        "timeout": 30000,
    }


def test_settings_default_to_empty_api_settings():
    settings = Settings.from_config(_valid_config())

    assert isinstance(settings.API, ApiSettings)
    assert dict(settings.API.HEADERS) == {}
    assert settings.API.AUTHENTICATION is None


def test_settings_load_nested_api_headers():
    config = _valid_config()
    config["api"] = {
        "headers": {
            "Accept": "application/json",
            "X-Client": "praman",
        }
    }

    settings = Settings.from_config(config)

    assert dict(settings.API.HEADERS) == {
        "Accept": "application/json",
        "X-Client": "praman",
    }


def test_settings_load_nested_api_bearer_authentication():
    config = _valid_config()
    config["api"] = {
        "authentication": {
            "type": "bearer",
            "token_env": "PRAMAN_API_TOKEN",
        }
    }

    settings = Settings.from_config(config)

    assert settings.API.AUTHENTICATION is not None
    assert settings.API.AUTHENTICATION.TYPE == "bearer"
    assert (
        settings.API.AUTHENTICATION.TOKEN_ENV
        == "PRAMAN_API_TOKEN"
    )


def test_settings_load_nested_api_headers_and_authentication():
    config = _valid_config()
    config["api"] = {
        "headers": {
            "Accept": "application/json",
        },
        "authentication": {
            "type": "bearer",
            "token_env": "PRAMAN_API_TOKEN",
        },
    }

    settings = Settings.from_config(config)

    assert settings.API.HEADERS["Accept"] == "application/json"
    assert settings.API.AUTHENTICATION.TYPE == "bearer"


def test_settings_reject_invalid_nested_api_configuration():
    config = _valid_config()
    config["api"] = {
        "unknown_field": "invalid",
    }

    try:
        Settings.from_config(config)
    except ValueError as error:
        assert "Unexpected API configuration field" in str(error)
    else:
        raise AssertionError(
            "Invalid nested API configuration should be rejected."
        )


def test_settings_reject_null_api_configuration():
    config = _valid_config()
    config["api"] = None

    try:
        Settings.from_config(config)
    except ValueError as error:
        assert "api must be a dictionary" in str(error)
    else:
        raise AssertionError(
            "Null API configuration should be rejected."
        )

def test_direct_settings_construction_strips_version_policy():
    settings = Settings(
        BASE_URL="https://example.com",
        VERSION_POLICY=" highest ",
    )

    assert settings.VERSION_POLICY == "highest"


def test_direct_settings_construction_strips_whitespace_only_version_policy():
    settings = Settings(
        BASE_URL="https://example.com",
        VERSION_POLICY="   ",
    )

    assert settings.VERSION_POLICY == ""

    assert any(
        "VERSION_POLICY must be a non-empty string" in error
        for error in settings.get_validation_errors()
    )

@pytest.mark.parametrize(
    "base_url",
    [
        " https://example.com",
        "https://example.com ",
        "https://example.com/path with space",
        "https://example.com/\tpath",
        "https://example.com/\x00path",
        "https://example.com/\x7fpath",
    ],
)
def test_settings_rejects_base_url_whitespace_and_control_characters(
    base_url,
):
    settings = Settings(BASE_URL=base_url)

    assert any(
        "BASE_URL cannot contain whitespace or control characters."
        in error
        for error in settings.get_validation_errors()
    )
