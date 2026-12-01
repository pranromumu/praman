from pathlib import Path, PureWindowsPath

from framework.config.environment import Environment
from framework.data.loader import load_test_data


def load_environment_test_data(
    file_name: str | Path,
    environment: Environment,
    root_directory: str | Path = "tests/test_data",
):
    """
    Load a test data file from the selected environment directory.
    """

    if not isinstance(environment, Environment):
        raise ValueError(
            "Environment must be an Environment enum value."
        )

    data_root = Path(root_directory).expanduser().resolve()
    environment_directory = (
        data_root / environment.value
    ).resolve()

    if not environment_directory.is_relative_to(data_root):
        raise ValueError(
            "Environment directory must remain inside the test data root."
        )

    raw_file_name = str(file_name)
    windows_file_path = PureWindowsPath(raw_file_name)

    if (
        Path(raw_file_name).is_absolute()
        or windows_file_path.is_absolute()
        or windows_file_path.drive
    ):
        raise ValueError(
            "Test data file name must be a relative path."
        )

    # Normalize Windows separators even when running on Linux.
    file_path = Path(raw_file_name.replace("\\", "/"))

    resolved_path = (environment_directory / file_path).resolve()

    if not resolved_path.is_relative_to(environment_directory):
        raise ValueError(
            "Test data file must remain inside its environment directory."
        )

    return load_test_data(resolved_path)