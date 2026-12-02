
import copy
import logging
from collections.abc import Iterable

from framework.config.config_validation import validate_config
from framework.config.failure_policy import FailurePolicy
from framework.config.source_spec import SourceSpec

logger = logging.getLogger(__name__)


def _merge_nested_dicts(base: dict, override: dict) -> dict:
    """Recursively merge dictionaries, with override values taking priority."""
    result = copy.deepcopy(base)

    for key, value in override.items():
        if (
            key in result
            and isinstance(result[key], dict)
            and isinstance(value, dict)
        ):
            result[key] = _merge_nested_dicts(result[key], value)
        else:
            result[key] = copy.deepcopy(value)

    return result


def resolve_config(sources: Iterable[SourceSpec]) -> dict:
    """
    Merge configuration from an iterable of SourceSpec objects.

    Configuration providers implement the ConfigSource contract or its
    parent NormalizedConfigProvider abstraction.

    Required sources propagate failures.
    Optional sources are skipped when fetching, validating, or merging
    their configuration fails.

    Browser and AI settings are recursively merged.
    Other configuration keys retain shallow-merge behaviour.
    """
    merged_config = {}

    nested_merge_keys = ("browser_settings", "ai")

    for spec in sources:
        try:
            config = spec.source.get_config()
            config = validate_config(
                config,
                spec.source.__class__.__name__,
            )
            config = copy.deepcopy(config)

            nested_settings = {
                key: _merge_nested_dicts(
                    merged_config.get(key, {}),
                    config.get(key, {}),
                )
                for key in nested_merge_keys
            }

            merged_config = {**merged_config, **config}

            for key, value in nested_settings.items():
                if value:
                    merged_config[key] = value

        except Exception as error:
            if spec.failure_policy == FailurePolicy.REQUIRED:
                raise

            logger.warning(
                "Optional configuration source %s failed: %s",
                spec.source.__class__.__name__,
                error,
            )
            continue

    return merged_config
