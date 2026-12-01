import re


_HEADER_NAME_PATTERN = re.compile(
    r"[!#$%&'*+\-.^_`|~0-9A-Za-z]+"
)


def is_valid_header_name(name: str) -> bool:
    """Return whether a string is a valid HTTP field name."""

    return (
        isinstance(name, str)
        and _HEADER_NAME_PATTERN.fullmatch(name) is not None
    )


def contains_control_characters(
    value: str,
    *,
    allow_horizontal_tab: bool = False,
) -> bool:
    """Check for prohibited ASCII control characters.

    HTTP field values may contain horizontal tab (HTAB), but other
    ASCII control characters and DEL are rejected.
    """

    if not isinstance(value, str):
        return False

    for character in value:
        codepoint = ord(character)

        if codepoint == 127:
            return True

        if codepoint < 32:
            if allow_horizontal_tab and codepoint == 9:
                continue

            return True

    return False