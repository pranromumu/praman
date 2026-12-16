
import pytest

from framework.reporting.redaction import redact_sensitive_data


def test_redacts_explicitly_configured_secrets(monkeypatch):
    monkeypatch.setenv(
        "PRAMAN_REDACT_VALUES",
        "MyPassword123;abc123secret",
    )

    text = (
        "Login failed with MyPassword123 "
        "and abc123secret."
    )

    result = redact_sensitive_data(text)

    assert "MyPassword123" not in result
    assert "abc123secret" not in result
    assert result.count("[REDACTED]") == 2


def test_redacts_password_assignment():
    text = "Authentication failed: password=secret123"

    result = redact_sensitive_data(text)

    assert result == "Authentication failed: password=[REDACTED]"


def test_redacts_json_style_credentials():
    text = '{"password": "secret123", "api_key": "abc123"}'

    result = redact_sensitive_data(text)

    assert '"password": [REDACTED]' in result
    assert '"api_key": [REDACTED]' in result
    assert "secret123" not in result
    assert "abc123" not in result


def test_redacts_bearer_authorization_token():
    text = "Authorization: Bearer abc123secret"

    result = redact_sensitive_data(text)

    assert result == "Authorization: Bearer [REDACTED]"
    assert "abc123secret" not in result


def test_redacts_quoted_bearer_token():
    text = 'Authorization: Bearer "abc123secret"'

    result = redact_sensitive_data(text)

    assert result == "Authorization: Bearer [REDACTED]"
    assert "abc123secret" not in result


def test_redacts_multiple_credential_patterns():
    text = (
        "password=secret123; "
        "api_key=key456; "
        "Authorization: Bearer token789"
    )

    result = redact_sensitive_data(text)

    assert "secret123" not in result
    assert "key456" not in result
    assert "token789" not in result
    assert result.count("[REDACTED]") == 3


def test_preserves_ordinary_text():
    text = (
        "AssertionError: Expected total 120 "
        "but received 100."
    )

    assert redact_sensitive_data(text) == text


def test_returns_empty_string_unchanged():
    assert redact_sensitive_data("") == ""


def test_rejects_non_string_input():
    with pytest.raises(
        TypeError,
        match="Text to redact must be a string.",
    ):
        redact_sensitive_data(None)


def test_reads_configured_secrets_at_call_time(monkeypatch):
    monkeypatch.setenv("PRAMAN_REDACT_VALUES", "first-secret")

    first_result = redact_sensitive_data("first-secret")

    monkeypatch.setenv("PRAMAN_REDACT_VALUES", "second-secret")

    second_result = redact_sensitive_data("second-secret")

    assert first_result == "[REDACTED]"
    assert second_result == "[REDACTED]"


def test_redacts_credentials_in_url_query_parameters():
    text = (
        "Request failed: "
        "https://example.com/api?api_key=secret123"
        "&access_token=token456"
    )

    result = redact_sensitive_data(text)

    assert "secret123" not in result
    assert "token456" not in result
    assert "[REDACTED]" in result


def test_redacts_credentials_with_url_encoded_values():
    text = (
        "https://example.com/api?"
        "api_key=secret%2Fvalue%3D123"
    )

    result = redact_sensitive_data(text)

    assert "secret%2Fvalue%3D123" not in result
    assert "[REDACTED]" in result


def test_redacts_credentials_with_special_token_characters():
    text = (
        "api_key=abc.DEF_123-xyz~+/=="
    )

    result = redact_sensitive_data(text)

    assert "abc.DEF_123-xyz~+/==" not in result
    assert "[REDACTED]" in result


def test_redacts_bearer_token_with_special_characters():
    text = (
        "Authorization: Bearer "
        "abc.DEF_123-xyz~+/=="
    )

    result = redact_sensitive_data(text)

    assert "abc.DEF_123-xyz~+/==" not in result
    assert "[REDACTED]" in result


def test_preserves_multiline_traceback_structure():
    text = (
        "Traceback (most recent call last):\n"
        "  File 'app.py', line 10\n"
        "    password=secret123\n"
        "ValueError: Authentication failed"
    )

    result = redact_sensitive_data(text)

    assert "secret123" not in result
    assert "Traceback (most recent call last):" in result
    assert "ValueError: Authentication failed" in result


def test_redacts_multiline_json_credentials():
    text = (
        '{\n'
        '  "username": "tester",\n'
        '  "password":\n'
        '    "multi-line-secret-123"\n'
        '}'
    )

    result = redact_sensitive_data(text)

    assert "multi-line-secret-123" not in result
    assert '"password":' in result
    assert "[REDACTED]" in result


def test_redacts_nested_json_credentials():
    text = (
        '{\n'
        '  "service": {\n'
        '    "name": "payment-api",\n'
        '    "client_secret": "nested-secret-456"\n'
        '  }\n'
        '}'
    )

    result = redact_sensitive_data(text)

    assert "nested-secret-456" not in result
    assert '"payment-api"' in result
    assert "[REDACTED]" in result

def test_redacts_additional_common_credential_names():
    text = (
        "x-api-key=secret-one; "
        "apiToken=secret-two; "
        "private_key=secret-three; "
        "session_token=secret-four"
    )

    result = redact_sensitive_data(text)

    assert "secret-one" not in result
    assert "secret-two" not in result
    assert "secret-three" not in result
    assert "secret-four" not in result


def test_redacts_basic_authorization_header():
    text = "Authorization: Basic dXNlcjpwYXNzd29yZA=="

    result = redact_sensitive_data(text)

    assert result == "Authorization: [REDACTED]"
    assert "dXNlcjpwYXNzd29yZA==" not in result

@pytest.mark.parametrize(
    "authorization",
    [
        "authorization=Basic dXNlcjpwYXNzd29yZA==",
        "Authorization=Basic dXNlcjpwYXNzd29yZA==",
        "AUTHORIZATION=Basic dXNlcjpwYXNzd29yZA==",
    ],
)

def test_redacts_basic_authorization_assignments(authorization):
    result = redact_sensitive_data(authorization)

    assert "dXNlcjpwYXNzd29yZA==" not in result
    assert "[REDACTED]" in result

@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            '{"authorization": "Basic dXNlcjpwYXNzd29yZA=="}',
            '{"authorization": "[REDACTED]"}',
        ),
        (
            "{'authorization': 'Basic dXNlcjpwYXNzd29yZA=='}",
            "{'authorization': '[REDACTED]'}",
        ),
    ],
)


def test_redacts_quoted_basic_authorization_preserving_quotes(
    text,
    expected,
):
    result = redact_sensitive_data(text)

    assert result == expected
    assert "dXNlcjpwYXNzd29yZA==" not in result


def test_redacts_cookie_header():
    text = "Cookie: sessionid=secret123; csrftoken=secret456"

    result = redact_sensitive_data(text)

    assert result == "Cookie: [REDACTED]"
    assert "secret123" not in result
    assert "secret456" not in result


def test_redacts_set_cookie_header():
    text = "Set-Cookie: sessionid=secret123; HttpOnly; Secure"

    result = redact_sensitive_data(text)

    assert result == "Set-Cookie: [REDACTED]"
    assert "secret123" not in result


def test_redacts_cookie_headers_without_case_sensitivity():
    text = "cookie: sessionid=secret123"

    result = redact_sensitive_data(text)

    assert result == "cookie: [REDACTED]"
    assert "secret123" not in result


@pytest.mark.parametrize(
    "credential_name",
    [
        "auth",
        "token",
        "credential",
        "credentials",
        "id_token",
        "jwt",
        "authorization",
    ],
)
def test_redacts_additional_credential_assignments(credential_name):
    text = f"{credential_name}=private-value-123"

    result = redact_sensitive_data(text)

    assert "private-value-123" not in result
    assert "[REDACTED]" in result


def test_redacts_authorization_in_json():
    text = '{"authorization": "private-token-123"}'

    result = redact_sensitive_data(text)

    assert "private-token-123" not in result
    assert '"authorization": [REDACTED]' in result


def test_preserves_harmless_url_query_parameters():
    text = (
        "https://example.com/api?"
        "api_key=secret123"
        "&region=asia"
        "&status=active"
    )

    result = redact_sensitive_data(text)

    assert "secret123" not in result
    assert "api_key=[REDACTED]" in result
    assert "region=asia" in result
    assert "status=active" in result


def test_redacts_multiple_sensitive_url_parameters():
    text = (
        "https://example.com/api?"
        "api_key=secret123"
        "&access_token=token456"
        "&region=asia"
    )

    result = redact_sensitive_data(text)

    assert "secret123" not in result
    assert "token456" not in result
    assert "region=asia" in result

def test_redacts_credentials_embedded_in_url():
    text = (
        "Request failed: "
        "https://user:password@example.com/api"
        "?code=secret-code&state=secret-state"
    )

    result = redact_sensitive_data(text)

    assert "user" not in result
    assert "password" not in result
    assert "secret-code" not in result
    assert "secret-state" not in result


def test_redacts_oauth_callback_code_and_state():
    text = (
        "OAuth callback failed: "
        "code=secret-code state=secret-state"
    )

    result = redact_sensitive_data(text)

    assert "secret-code" not in result
    assert "secret-state" not in result


def test_preserves_harmless_parameters_when_redacting_url():
    text = (
        "Request failed: "
        "https://example.com/api"
        "?code=secret-code&region=asia&status=active"
    )

    result = redact_sensitive_data(text)

    assert "secret-code" not in result
    assert "region=asia" in result
    assert "status=active" in result