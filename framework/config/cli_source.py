from framework.config.cli_config import parse_cli_arguments
from framework.contracts.config_source import ConfigSource


class CLISource(ConfigSource):
    """
    Configuration source that reads command-line arguments.

    Parsing and type conversion are delegated to the canonical CLI parser.

    Not responsible for:
    - Configuration precedence
    - Business validation
    """

    def __init__(self, args=None):
        self._args = args

    def get_config(self) -> dict:
        return parse_cli_arguments(self._args)