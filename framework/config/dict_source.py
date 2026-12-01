
from copy import deepcopy
from typing import Any

from framework.config.source import ConfigSource


class DictSource(ConfigSource):
    """
    Configuration source backed by an existing dictionary.

    Useful for adapting already-parsed configuration data into
    the ConfigSource interface.
    """

    def __init__(self, config: dict[str, Any]):
        if not isinstance(config, dict):
            raise TypeError("config must be a dictionary.")

        self._config = config

    def get_config(self) -> dict[str, Any]:
        """Return an independent copy of the configuration."""
        return deepcopy(self._config)
