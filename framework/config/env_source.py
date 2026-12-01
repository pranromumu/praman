
from framework.config.env_config import parse_environment_variables
from framework.contracts.config_source import ConfigSource


class EnvSource(ConfigSource):
    """
    Configuration source that reads PRAMAN_* environment variables.

    Parsing and type conversion are delegated to the canonical
    environment parser.

    Not responsible for:
    - Configuration precedence
    - Business validation
    - Browser support validation
    """

    def __init__(self, environ=None):
        self.environ = environ

    def get_config(self) -> dict:
        return parse_environment_variables(self.environ)
