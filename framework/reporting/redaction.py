
import os
import re

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


_REDACTED = "[REDACTED]"

_URL_RE = re.compile(
    r"""https?://[^\s<>"']+""",
    re.IGNORECASE,
)

_SENSITIVE_URL_PARAMETERS = {
    "password",
    "passwd",
    "pwd",
    "auth",
    "authorization",
    "token",
    "credential",
    "credentials",
    "api_key",
    "api_token",
    "access_token",
    "refresh_token",
    "session_token",
    "id_token",
    "jwt",
    "private_key",
    "client_secret",
    "secret",
    "code",
    "state",
    "nonce",
    "signature",
}

# Common credential assignments, including JSON-style keys.
_CREDENTIAL_ASSIGNMENT_RE = re.compile(
    r"""
    (
        ["']?
        \b
        (?:
            password
            | passwd
            | pwd
            | auth
            | token
            | credential
            | credentials
            | api[_-]?key
            | api[_-]?token
            | access[_-]?token
            | refresh[_-]?token
            | session[_-]?token
            | id[_-]?token
            | jwt
            | private[_-]?key
            | client[_-]?secret
            | secret
            | code
            | state
            | nonce
            | signature
        )
        \b
        ["']?
        \s*[:=]\s*
    )
    (?:"[^"]*"|'[^']*'|[^\s,;&}\]]+)
    """,
    re.IGNORECASE | re.VERBOSE,
)

# Authorization assignments, excluding Bearer and Basic schemes.
# Those schemes are handled by their dedicated patterns below.
_AUTHORIZATION_ASSIGNMENT_RE = re.compile(
    r"""
    (
        ["']?
        \bauthorization\b
        ["']?
        \s*[:=]\s*
    )
    (?!["']?(?:Bearer\b|Basic\b|\[REDACTED\]))
    (?:"[^"]*"|'[^']*'|[^\s,;&}\]]+)
    """,
    re.IGNORECASE | re.VERBOSE,
)

# Authorization values using the Bearer authentication scheme.
_BEARER_TOKEN_RE = re.compile(
    r'(\bBearer\s+)(?:"[^"]*"|\'[^\']*\'|[A-Za-z0-9._~+/=-]+)',
    re.IGNORECASE,
)

_BASIC_AUTH_RE = re.compile(
    r'(\bAuthorization\s*:\s*)Basic\s+[^\r\n]+',
    re.IGNORECASE,
)

_BASIC_AUTH_ASSIGNMENT_RE = re.compile(
    r"""
    (
        ["']?
        \bauthorization\b
        ["']?
        \s*[:=]\s*
    )
    (?:"(Basic\s+[^"]*)"|'(Basic\s+[^']*)'|(Basic\s+[^\s,;&}\]]+))
    """,
    re.IGNORECASE | re.VERBOSE,
)


_COOKIE_HEADER_RE = re.compile(
    r'(\b(?:Cookie|Set-Cookie)\s*:\s*)[^\r\n]+',
    re.IGNORECASE,
)


def _redact_url(match: re.Match) -> str:
    """Remove URL credentials, sensitive query values and fragments."""

    original_url = match.group(0)

    try:
        parsed = urlsplit(original_url)
        hostname = parsed.hostname
        port = parsed.port
    except ValueError:
        return "[INVALID_URL]"

    if hostname is None:
        return "[INVALID_URL]"

    if ":" in hostname:
        hostname = f"[{hostname}]"

    netloc = hostname

    if port is not None:
        netloc = f"{netloc}:{port}"

    sensitive_names = {
        re.sub(r"[-_]", "", name).lower()
        for name in _SENSITIVE_URL_PARAMETERS
    }

    query_parameters = parse_qsl(
        parsed.query,
        keep_blank_values=True,
    )

    safe_parameters = []

    for key, value in query_parameters:
        normalized_key = re.sub(r"[-_]", "", key).lower()

        if normalized_key in sensitive_names:
            value = _REDACTED

        safe_parameters.append((key, value))

    safe_query = urlencode(
        safe_parameters,
        doseq=True,
        safe="[]",
    )

    return urlunsplit(
        (
            parsed.scheme,
            netloc,
            parsed.path,
            safe_query,
            "",
        )
    )


def _get_configured_secrets() -> list[str]:
    """Read explicitly configured sensitive values."""

    configured_values = os.environ.get(
        "PRAMAN_REDACT_VALUES",
        "",
    )

    secrets = {
        value.strip()
        for value in configured_values.split(";")
        if value.strip()
    }

    # Replace longer values first to avoid partial replacement.
    return sorted(secrets, key=len, reverse=True)


def redact_sensitive_data(text: str) -> str:
    """Redact configured secrets and common credential patterns."""

    if not isinstance(text, str):
        raise TypeError("Text to redact must be a string.")

    if not text:
        return text

    # Redact explicitly configured values.
    for secret in _get_configured_secrets():
        text = text.replace(secret, _REDACTED)

    # Sanitize complete URLs before processing other patterns.
    text = _URL_RE.sub(_redact_url, text)

    # Handle authentication schemes before generic assignments.
    text = _BASIC_AUTH_RE.sub(
        lambda match: match.group(1) + _REDACTED,
        text,
    )
    text = _BASIC_AUTH_ASSIGNMENT_RE.sub(
        lambda match: (
            match.group(1)
            + (
                f'"{_REDACTED}"'
                if match.group(2) is not None
                else f"'{_REDACTED}'"
                if match.group(3) is not None
                else _REDACTED
            )
        ),
        text,
    )

    text = _COOKIE_HEADER_RE.sub(
        lambda match: match.group(1) + _REDACTED,
        text,
    )

    text = _BEARER_TOKEN_RE.sub(
        lambda match: match.group(1) + _REDACTED,
        text,
    )

    # Redact authorization assignments without consuming
    # the Bearer or Basic authentication scheme.
    text = _AUTHORIZATION_ASSIGNMENT_RE.sub(
        lambda match: match.group(1) + _REDACTED,
        text,
    )

    # Redact other credential assignments.
    text = _CREDENTIAL_ASSIGNMENT_RE.sub(
        lambda match: match.group(1) + _REDACTED,
        text,
    )

    return text
