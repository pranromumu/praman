
import argparse


def parse_cli_arguments(args=None) -> dict:
    """
    Parse PRAMAN CLI arguments and return normalized configuration
    overrides.

    Unknown arguments are ignored so PRAMAN can coexist with pytest
    and other command-line applications.

    This function performs type conversion, not business validation.
    """
    parser = argparse.ArgumentParser(
        description="Praman QA Engine",
        add_help=False,
    )

    # General configuration
    parser.add_argument("--base-url", dest="base_url")
    parser.add_argument("--browser", dest="browser")
    parser.add_argument("--headless", dest="headless")
    parser.add_argument("--timeout", dest="timeout")
    parser.add_argument("--version-policy", dest="version_policy")

    # Browser configuration
    parser.add_argument(
        "--browser-viewport-width",
        dest="browser_viewport_width",
    )
    parser.add_argument(
        "--browser-viewport-height",
        dest="browser_viewport_height",
    )
    parser.add_argument(
        "--browser-locale",
        dest="browser_locale",
    )
    parser.add_argument(
        "--browser-timezone-id",
        dest="browser_timezone_id",
    )
    parser.add_argument(
        "--browser-ignore-https-errors",
        dest="browser_ignore_https_errors",
    )

    parsed_args, _ = parser.parse_known_args(args)

    overrides = {}

    if parsed_args.base_url is not None:
        overrides["base_url"] = parsed_args.base_url

    if parsed_args.browser is not None:
        overrides["browser"] = parsed_args.browser

    if parsed_args.headless is not None:
        value = parsed_args.headless.strip().lower()

        if value == "true":
            overrides["headless"] = True
        elif value == "false":
            overrides["headless"] = False
        else:
            raise ValueError(
                f"Invalid value for --headless: "
                f"'{parsed_args.headless}'. "
                "Expected 'true' or 'false' (case-insensitive)."
            )

    if parsed_args.timeout is not None:
        try:
            overrides["timeout"] = int(parsed_args.timeout)
        except ValueError:
            raise ValueError(
                f"Invalid value for --timeout: "
                f"'{parsed_args.timeout}'. Expected an integer."
            ) from None

    if parsed_args.version_policy is not None:
        overrides["version_policy"] = parsed_args.version_policy

    # Build nested browser settings only from supplied arguments.
    browser_settings = {}
    viewport = {}

    if parsed_args.browser_viewport_width is not None:
        try:
            viewport["width"] = int(
                parsed_args.browser_viewport_width
            )
        except ValueError:
            raise ValueError(
                "Invalid value for --browser-viewport-width: "
                f"'{parsed_args.browser_viewport_width}'. "
                "Expected an integer."
            ) from None

    if parsed_args.browser_viewport_height is not None:
        try:
            viewport["height"] = int(
                parsed_args.browser_viewport_height
            )
        except ValueError:
            raise ValueError(
                "Invalid value for --browser-viewport-height: "
                f"'{parsed_args.browser_viewport_height}'. "
                "Expected an integer."
            ) from None

    if viewport:
        browser_settings["viewport"] = viewport

    if parsed_args.browser_locale is not None:
        browser_settings["locale"] = parsed_args.browser_locale

    if parsed_args.browser_timezone_id is not None:
        browser_settings["timezone_id"] = (
            parsed_args.browser_timezone_id
        )

    if parsed_args.browser_ignore_https_errors is not None:
        value = (
            parsed_args.browser_ignore_https_errors.strip().lower()
        )

        if value == "true":
            browser_settings["ignore_https_errors"] = True
        elif value == "false":
            browser_settings["ignore_https_errors"] = False
        else:
            raise ValueError(
                "Invalid value for --browser-ignore-https-errors: "
                f"'{parsed_args.browser_ignore_https_errors}'. "
                "Expected 'true' or 'false' (case-insensitive)."
            )

    if browser_settings:
        overrides["browser_settings"] = browser_settings

    return overrides
