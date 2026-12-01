

from framework.contracts.config_source import ConfigSource as CanonicalConfigSource


class ConfigSource(CanonicalConfigSource):
    """
    Backward-compatible configuration source interface.

    This legacy import path is retained for existing consumers.
    New configuration sources should use:
        framework.contracts.config_source.ConfigSource

    The canonical contract requires only get_config().
    """
    pass
