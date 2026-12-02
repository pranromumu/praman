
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

    # AI configuration
    parser.add_argument("--ai-enabled", dest="ai_enabled")
    parser.add_argument("--ai-provider", dest="ai_provider")
    parser.add_argument("--ai-model", dest="ai_model")
    parser.add_argument(
        "--ai-timeout-seconds",
        dest="ai_timeout_seconds",
    )
    parser.add_argument(
        "--ai-max-evidence-events",
        dest="ai_max_evidence_events",
    )
    parser.add_argument(
        "--ai-max-output-tokens",
        dest="ai_max_output_tokens",
    )
    parser.add_argument(
        "--ai-allow-external-data",
        dest="ai_allow_external_data",
    )

    parsed_args, _ = parser.parse_known_args(args)

    overrides = {}

    # General configuration overrides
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

    # Browser configuration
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

    # AI configuration
    ai_settings = {}

    ai_boolean_arguments = {
        "ai_enabled": "enabled",
        "ai_allow_external_data": "allow_external_data",
    }

    for argument_name, config_name in ai_boolean_arguments.items():
        value = getattr(parsed_args, argument_name)

        if value is None:
            continue

        normalized_value = value.strip().lower()

        if normalized_value == "true":
            ai_settings[config_name] = True
        elif normalized_value == "false":
            ai_settings[config_name] = False
        else:
            raise ValueError(
                f"Invalid value for --{argument_name.replace('_', '-')}: "
                f"'{value}'. Expected 'true' or 'false' "
                "(case-insensitive)."
            )

    ai_string_arguments = {
        "ai_provider": "provider",
        "ai_model": "model",
    }

    for argument_name, config_name in ai_string_arguments.items():
        value = getattr(parsed_args, argument_name)

        if value is not None:
            ai_settings[config_name] = value

    ai_integer_arguments = {
        "ai_timeout_seconds": "timeout_seconds",
        "ai_max_evidence_events": "max_evidence_events",
        "ai_max_output_tokens": "max_output_tokens",
    }

    for argument_name, config_name in ai_integer_arguments.items():
        value = getattr(parsed_args, argument_name)

        if value is None:
            continue

        option_name = f"--{argument_name.replace('_', '-')}"

        try:
            parsed_value = int(value)
        except ValueError:
            raise ValueError(
                f"Invalid value for {option_name}: '{value}'. "
                "Expected a positive integer."
            ) from None

        if parsed_value <= 0:
            raise ValueError(
                f"Invalid value for {option_name}: '{value}'. "
                "Expected a positive integer."
            )

        ai_settings[config_name] = parsed_value

    if ai_settings:
        overrides["ai"] = ai_settings

    return overrides
