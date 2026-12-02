
from dataclasses import FrozenInstanceError

import pytest

from framework.config.ai_settings import AISettings


def test_ai_settings_defaults():
    settings = AISettings()

    assert settings.ENABLED is False
    assert settings.PROVIDER == "openai"
    assert settings.MODEL == ""
    assert settings.TIMEOUT_SECONDS == 30
    assert settings.MAX_EVIDENCE_EVENTS == 20
    assert settings.MAX_OUTPUT_TOKENS == 1500
    assert settings.ALLOW_EXTERNAL_DATA is False


def test_ai_settings_from_config():
    settings = AISettings.from_config(
        {
            "enabled": True,
            "provider": "openai",
            "model": "test-model",
            "timeout_seconds": 45,
            "max_evidence_events": 15,
            "max_output_tokens": 2000,
            "allow_external_data": True,
        }
    )

    assert settings.ENABLED is True
    assert settings.PROVIDER == "openai"
    assert settings.MODEL == "test-model"
    assert settings.TIMEOUT_SECONDS == 45
    assert settings.MAX_EVIDENCE_EVENTS == 15
    assert settings.MAX_OUTPUT_TOKENS == 2000
    assert settings.ALLOW_EXTERNAL_DATA is True


def test_ai_settings_are_immutable():
    settings = AISettings()

    with pytest.raises(FrozenInstanceError):
        settings.ENABLED = True


def test_ai_settings_normalize_provider_and_model():
    settings = AISettings(
        PROVIDER=" OPENAI ",
        MODEL=" test-model ",
        ENABLED=True,
        ALLOW_EXTERNAL_DATA=True,
    )

    assert settings.PROVIDER == "openai"
    assert settings.MODEL == "test-model"


def test_ai_settings_accepts_none():
    settings = AISettings.from_config(None)

    assert settings == AISettings()


@pytest.mark.parametrize(
    "config",
    [
        "invalid",
        [],
        123,
    ],
)
def test_ai_settings_rejects_non_dictionary_config(config):
    with pytest.raises(
        ValueError,
        match="AI configuration must be a dictionary",
    ):
        AISettings.from_config(config)


@pytest.mark.parametrize(
    "config",
    [
        {"unknown_setting": True},
        {"enabled": "true"},
        {"provider": ""},
        {"provider": "Invalid Provider"},
        {"model": 123},
        {"timeout_seconds": True},
        {"timeout_seconds": 0},
        {"max_evidence_events": False},
        {"max_evidence_events": -1},
        {"max_output_tokens": True},
        {"max_output_tokens": 0},
        {"allow_external_data": "true"},
    ],
)
def test_invalid_ai_settings_are_rejected(config):
    with pytest.raises(ValueError):
        AISettings.from_config(config)


def test_ai_settings_rejects_enabled_without_model():
    with pytest.raises(
        ValueError,
        match="MODEL must be configured when AI is enabled",
    ):
        AISettings(ENABLED=True, ALLOW_EXTERNAL_DATA=True)


def test_ai_settings_rejects_enabled_without_external_data_consent():
    with pytest.raises(
        ValueError,
        match="ALLOW_EXTERNAL_DATA must be explicitly enabled",
    ):
        AISettings(
            ENABLED=True,
            MODEL="test-model",
            ALLOW_EXTERNAL_DATA=False,
        )


def test_ai_settings_rejects_invalid_direct_integer_values():
    with pytest.raises(ValueError) as exc_info:
        AISettings(
            TIMEOUT_SECONDS=True,
            MAX_EVIDENCE_EVENTS=0,
            MAX_OUTPUT_TOKENS=-1,
        )

    error_message = str(exc_info.value)

    assert "TIMEOUT_SECONDS" in error_message
    assert "MAX_EVIDENCE_EVENTS" in error_message
    assert "MAX_OUTPUT_TOKENS" in error_message


def test_ai_settings_aggregates_validation_errors():
    with pytest.raises(ValueError) as exc_info:
        AISettings(
            ENABLED=True,
            PROVIDER="Invalid Provider",
            MODEL="",
            TIMEOUT_SECONDS=0,
            MAX_EVIDENCE_EVENTS=-1,
            MAX_OUTPUT_TOKENS=False,
            ALLOW_EXTERNAL_DATA=False,
        )

    error_message = str(exc_info.value)

    assert "PROVIDER" in error_message
    assert "MODEL" in error_message
    assert "TIMEOUT_SECONDS" in error_message
    assert "MAX_EVIDENCE_EVENTS" in error_message
    assert "MAX_OUTPUT_TOKENS" in error_message
    assert "ALLOW_EXTERNAL_DATA" in error_message


@pytest.mark.parametrize(
    ("field", "maximum"),
    [
        ("timeout_seconds", 300),
        ("max_evidence_events", 100),
        ("max_output_tokens", 8192),
    ],
)
def test_ai_settings_accepts_upper_bound(field, maximum):
    settings = AISettings.from_config({field: maximum})

    assert getattr(
        settings,
        field.upper(),
    ) == maximum


@pytest.mark.parametrize(
    ("field", "maximum"),
    [
        ("timeout_seconds", 300),
        ("max_evidence_events", 100),
        ("max_output_tokens", 8192),
    ],
)
def test_ai_settings_rejects_values_above_upper_bound(
    field,
    maximum,
):
    with pytest.raises(
        ValueError,
        match=f"{field.upper()} must not exceed {maximum}",
    ):
        AISettings.from_config({field: maximum + 1})


def test_ai_settings_aggregates_upper_bound_errors():
    with pytest.raises(ValueError) as exc_info:
        AISettings(
            TIMEOUT_SECONDS=301,
            MAX_EVIDENCE_EVENTS=101,
            MAX_OUTPUT_TOKENS=8193,
        )

    error_message = str(exc_info.value)

    assert "TIMEOUT_SECONDS must not exceed 300" in error_message
    assert "MAX_EVIDENCE_EVENTS must not exceed 100" in error_message
    assert "MAX_OUTPUT_TOKENS must not exceed 8192" in error_message