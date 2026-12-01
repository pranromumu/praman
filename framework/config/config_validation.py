def validate_config(config: object, source_name: str) -> dict:
    """
    Validates the structure returned by a configuration source.

    The top-level configuration and browser_settings must be dictionaries.
    """
    if not isinstance(config, dict):
        raise TypeError(
            f"Configuration source {source_name} must return a dict, "
            f"got {type(config).__name__}"
        )

    if "browser_settings" in config:
        browser_settings = config["browser_settings"]

        if not isinstance(browser_settings, dict):
            raise TypeError(
                f"Configuration source {source_name} returned invalid "
                "'browser_settings': expected a dict, "
                f"got {type(browser_settings).__name__}"
            )

    return config
