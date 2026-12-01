from collections.abc import Iterator, Mapping
from contextlib import contextmanager, nullcontext
from urllib.parse import urlsplit

from playwright.sync_api import (
    APIRequestContext,
    Playwright,
    sync_playwright,
)

from framework.http_headers import (
    contains_control_characters,
    is_valid_header_name,
)


@contextmanager
def open_api_session(
    base_url: str,
    timeout: int = 30000,
    headers: Mapping[str, str] | None = None,
    playwright: Playwright | None = None,
) -> Iterator[APIRequestContext]:
    """Open a Playwright API request context with validated settings."""

    if not isinstance(base_url, str) or not base_url.strip():
        raise ValueError("base_url must be a non-empty string.")

    # Validate the original URL before urlsplit() can normalize
    # whitespace or control characters.
    if any(
        character.isspace()
        or ord(character) < 32
        or ord(character) == 127
        for character in base_url
    ):
        raise ValueError(
            "base_url cannot contain whitespace or control characters."
        )

    try:
        parsed_url = urlsplit(base_url.strip())
        valid_url = (
            parsed_url.scheme in {"http", "https"}
            and bool(parsed_url.hostname)
            and parsed_url.username is None
            and parsed_url.password is None
            and parsed_url.port != 0
            and not parsed_url.netloc.endswith(":")
        )
    except ValueError:
        valid_url = False

    if not valid_url:
        raise ValueError(
            "base_url must be an absolute HTTP or HTTPS URL with a hostname."
        )

    if (
        not isinstance(timeout, int)
        or isinstance(timeout, bool)
        or timeout <= 0
    ):
        raise ValueError("timeout must be an integer greater than 0.")

    if headers is None:
        headers = {}

    if not isinstance(headers, Mapping):
        raise ValueError("headers must be a mapping of string names and values.")

    validated_headers = {}
    seen_header_names = set()

    for name, value in headers.items():
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Header names must be non-empty strings.")

        if not is_valid_header_name(name):
            raise ValueError(f"Invalid header name: '{name}'.")

        # HTTP header names are case-insensitive.
        normalized_name = name.lower()

        if normalized_name in seen_header_names:
            raise ValueError(
                f"Duplicate header name detected: '{name}'."
            )

        seen_header_names.add(normalized_name)

        if not isinstance(value, str):
            raise ValueError(
                f"Header '{name}' must have a string value."
            )

        if "\r" in value or "\n" in value:
            raise ValueError(
                f"Header '{name}' cannot contain newline characters."
            )

        if contains_control_characters(
            value,
            allow_horizontal_tab=True,
        ):
            raise ValueError(
                f"Header '{name}' cannot contain control characters."
            )

        validated_headers[name] = value

    playwright_manager = (
        sync_playwright()
        if playwright is None
        else nullcontext(playwright)
    )

    with playwright_manager as runtime:
        api_context = runtime.request.new_context(
            base_url=base_url.strip(),
            timeout=timeout,
            extra_http_headers=validated_headers,
        )

        active_error: BaseException | None = None

        try:
            yield api_context
        except BaseException as error:
            active_error = error
            raise
        finally:
            try:
                api_context.dispose()
            except BaseException as cleanup_error:
                if active_error is not None:
                    active_error.add_note(
                        "Additionally, API context disposal failed: "
                        f"{cleanup_error!r}"
                    )
                else:
                    raise
