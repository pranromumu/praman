import json
from pathlib import Path

import yaml


def load_test_data(file_path: str | Path):
    """
    Load test data from a JSON or YAML file.

    Returns the parsed Python data structure without modifying
    or caching its contents.
    """
    data_path = Path(file_path)

    if not data_path.is_file():
        raise FileNotFoundError(
            f"Praman test data file not found: '{data_path}'."
        )

    file_extension = data_path.suffix.lower()

    if file_extension not in {".json", ".yaml", ".yml"}:
        raise ValueError(
            f"Unsupported test data format: '{file_extension}'. "
            "Supported formats are .json, .yaml, and .yml."
        )

    content = data_path.read_text(encoding="utf-8-sig")

    if not content.strip():
        raise ValueError(
            f"Test data file '{data_path}' is empty or contains null."
        )


    try:
        if file_extension == ".json":
            data = json.loads(content)
        else:
            data = yaml.safe_load(content)

    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Error parsing JSON test data file '{data_path}': {exc}"
        ) from exc

    except yaml.YAMLError as exc:
        raise ValueError(
            f"Error parsing YAML test data file '{data_path}': {exc}"
        ) from exc

    if data is None:
        raise ValueError(
            f"Test data file '{data_path}' is empty or contains null."
        )

    return data