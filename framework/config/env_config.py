
import os


def parse_environment_variables(environ=None) -> dict:
    """
    Parse known PRAMAN_* environment variables
    and return them in a dictionary with correct Python types.

    Args:
        environ: Optional environment mapping. Defaults to os.environ.

    Returns:
        Dictionary containing parsed configuration overrides.
    """
    source = os.environ if environ is None else environ

    overrides = {}

    # 1. Base URL
    base_url = source.get("PRAMAN_BASE_URL")
    if base_url is not None:
        overrides["base_url"] = base_url

    # 2. Browser
    browser = source.get("PRAMAN_BROWSER")
    if browser is not None:
        overrides["browser"] = browser

    # 3. Headless
    headless = source.get("PRAMAN_HEADLESS")
    if headless is not None:
        value = headless.strip().lower()

        if value == "true":
            overrides["headless"] = True
        elif value == "false":
            overrides["headless"] = False
        else:
            raise ValueError(
                f"Invalid value for PRAMAN_HEADLESS: '{headless}'. "
                "Expected 'true' or 'false' (case-insensitive)."
            )

    # 4. Timeout
    timeout = source.get("PRAMAN_TIMEOUT")
    if timeout is not None:
        try:
            parsed_timeout = int(timeout)
        except ValueError:
            raise ValueError(
                f"Invalid value for PRAMAN_TIMEOUT: '{timeout}'. "
                "Expected a positive integer."
            ) from None

        if parsed_timeout <= 0:
            raise ValueError(
                f"Invalid value for PRAMAN_TIMEOUT: '{timeout}'. "
                "Expected a positive integer."
            )

        overrides["timeout"] = parsed_timeout

    # 5. Version policy
    version_policy = source.get("PRAMAN_VERSION_POLICY")
    if version_policy is not None:
        overrides["version_policy"] = version_policy

    # 6. Browser settings
    browser_settings = {}
    viewport = {}

    viewport_width = source.get("PRAMAN_BROWSER_VIEWPORT_WIDTH")
    if viewport_width is not None:
        try:
            viewport["width"] = int(viewport_width)
        except ValueError:
            raise ValueError(
                "Invalid value for PRAMAN_BROWSER_VIEWPORT_WIDTH: "
                f"'{viewport_width}'. Expected an integer."
            ) from None

    viewport_height = source.get("PRAMAN_BROWSER_VIEWPORT_HEIGHT")
    if viewport_height is not None:
        try:
            viewport["height"] = int(viewport_height)
        except ValueError:
            raise ValueError(
                "Invalid value for PRAMAN_BROWSER_VIEWPORT_HEIGHT: "
                f"'{viewport_height}'. Expected an integer."
            ) from None

    if viewport:
        browser_settings["viewport"] = viewport

    locale = source.get("PRAMAN_BROWSER_LOCALE")
    if locale is not None:
        browser_settings["locale"] = locale

    timezone_id = source.get("PRAMAN_BROWSER_TIMEZONE_ID")
    if timezone_id is not None:
        browser_settings["timezone_id"] = timezone_id

    ignore_https_errors = source.get(
        "PRAMAN_BROWSER_IGNORE_HTTPS_ERRORS"
    )
    if ignore_https_errors is not None:
        value = ignore_https_errors.strip().lower()

        if value == "true":
            browser_settings["ignore_https_errors"] = True
        elif value == "false":
            browser_settings["ignore_https_errors"] = False
        else:
            raise ValueError(
                "Invalid value for "
                "PRAMAN_BROWSER_IGNORE_HTTPS_ERRORS: "
                f"'{ignore_https_errors}'. "
                "Expected 'true' or 'false' (case-insensitive)."
            )

    if browser_settings:
        overrides["browser_settings"] = browser_settings

    # 7. AI settings
    ai_settings = {}

    ai_boolean_variables = {
        "PRAMAN_AI_ENABLED": "enabled",
        "PRAMAN_AI_ALLOW_EXTERNAL_DATA": "allow_external_data",
    }

    for env_name, config_name in ai_boolean_variables.items():
        value = source.get(env_name)

        if value is None:
            continue

        normalized_value = value.strip().lower()

        if normalized_value == "true":
            ai_settings[config_name] = True
        elif normalized_value == "false":
            ai_settings[config_name] = False
        else:
            raise ValueError(
                f"Invalid value for {env_name}: '{value}'. "
                "Expected 'true' or 'false' (case-insensitive)."
            )

    ai_string_variables = {
        "PRAMAN_AI_PROVIDER": "provider",
        "PRAMAN_AI_MODEL": "model",
    }

    for env_name, config_name in ai_string_variables.items():
        value = source.get(env_name)

        if value is not None:
            ai_settings[config_name] = value

    ai_integer_variables = {
        "PRAMAN_AI_TIMEOUT_SECONDS": "timeout_seconds",
        "PRAMAN_AI_MAX_EVIDENCE_EVENTS": "max_evidence_events",
        "PRAMAN_AI_MAX_OUTPUT_TOKENS": "max_output_tokens",
    }

    for env_name, config_name in ai_integer_variables.items():
        value = source.get(env_name)

        if value is None:
            continue

        try:
            parsed_value = int(value)
        except ValueError:
            raise ValueError(
                f"Invalid value for {env_name}: '{value}'. "
                "Expected a positive integer."
            ) from None

        if parsed_value <= 0:
            raise ValueError(
                f"Invalid value for {env_name}: '{value}'. "
                "Expected a positive integer."
            )

        ai_settings[config_name] = parsed_value

    if ai_settings:
        overrides["ai"] = ai_settings

    return overrides
