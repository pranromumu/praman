
from pathlib import Path

import yaml
from yaml.constructor import ConstructorError
from yaml.nodes import MappingNode

from framework.config.environment import Environment
from framework.contracts.config_source import ConfigSource


class _UniqueKeySafeLoader(yaml.SafeLoader):
    """
    Safe YAML loader that rejects duplicate keys in mappings.

    Legitimate YAML merge keys remain supported.
    """

    def construct_mapping(self, node, deep=False):
        if not isinstance(node, MappingNode):
            return super().construct_mapping(node, deep=deep)

        seen_keys = set()

        for key_node, _ in node.value:
            # YAML merge keys are handled by SafeLoader.
            # They are not ordinary duplicate configuration keys.
            if key_node.tag == "tag:yaml.org,2002:merge":
                continue

            key = self.construct_object(key_node, deep=deep)

            try:
                if key in seen_keys:
                    raise ConstructorError(
                        "while constructing a mapping",
                        node.start_mark,
                        f"found duplicate key {key!r}",
                        key_node.start_mark,
                    )

                seen_keys.add(key)

            except TypeError:
                # Leave unhashable-key errors to SafeLoader,
                # which already handles them correctly.
                continue

        return super().construct_mapping(node, deep=deep)


class YAMLSource(ConfigSource):
    """
    Configuration source that reads from a YAML file.

    Parses the YAML, selects the requested environment,
    and returns a flat configuration dictionary.

    Does NOT perform business validation
    (e.g., timeout > 0, browser supported).
    """

    def __init__(self, file_path: str, env: Environment):
        if not isinstance(env, Environment):
            raise TypeError(
                "env must be an Environment enum value."
            )

        self._file_path = file_path
        self._env = env

    def get_config(self) -> dict:
        """Load the YAML file and return the selected environment's configuration."""

        config_path = Path(self._file_path)

        # 1. Ensure the configuration path points to a file.
        if not config_path.is_file():
            raise FileNotFoundError(
                f"Praman configuration file not found: '{self._file_path}'. "
                "Please ensure 'qa-engine.yaml' exists in the root directory."
            )

        # 2. Read and safely parse the YAML file.
        with config_path.open("r", encoding="utf-8") as file:
            try:
                data = yaml.load(
                    file,
                    Loader=_UniqueKeySafeLoader,
                )
            except yaml.YAMLError as exc:
                raise ValueError(
                    f"Error parsing YAML file '{self._file_path}': {exc}"
                ) from exc

        # 3. Reject an empty YAML document.
        if data is None:
            raise ValueError(
                f"Configuration file '{self._file_path}' is empty."
            )

        # 4. Validate the root structure.
        if (
            not isinstance(data, dict)
            or "environments" not in data
            or not isinstance(data["environments"], dict)
        ):
            raise ValueError(
                f"Missing or invalid 'environments' key in "
                f"'{self._file_path}'. Expected a dictionary of environments."
            )

        environments = data["environments"]
        env_name = self._env.value
        env_config = environments.get(env_name)

        # 5. Ensure the requested environment exists.
        if env_config is None:
            raise ValueError(
                f"Configuration for environment '{env_name}' "
                f"not found in '{self._file_path}'."
            )

        # 6. Validate the selected environment's structure.
        if not isinstance(env_config, dict):
            raise ValueError(
                f"Configuration for environment '{env_name}' "
                f"must be a dictionary, but got {type(env_config).__name__}."
            )

        # 7. Return the configuration without business validation.
        return env_config
