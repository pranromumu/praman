
import json

import pytest

from framework.config.environment import Environment
from framework.data.environment import load_environment_test_data


def test_load_development_test_data(tmp_path):
    data_directory = tmp_path / "development"
    data_directory.mkdir()

    file_path = data_directory / "users.json"
    file_path.write_text(
        json.dumps({"username": "dev_user"}),
        encoding="utf-8",
    )

    result = load_environment_test_data(
        "users.json",
        Environment.DEVELOPMENT,
        tmp_path,
    )

    assert result == {"username": "dev_user"}


def test_load_staging_test_data(tmp_path):
    data_directory = tmp_path / "staging"
    data_directory.mkdir()

    file_path = data_directory / "users.json"
    file_path.write_text(
        json.dumps({"username": "staging_user"}),
        encoding="utf-8",
    )

    result = load_environment_test_data(
        "users.json",
        Environment.STAGING,
        tmp_path,
    )

    assert result == {"username": "staging_user"}


def test_load_production_test_data(tmp_path):
    data_directory = tmp_path / "production"
    data_directory.mkdir()

    file_path = data_directory / "users.json"
    file_path.write_text(
        json.dumps({"username": "production_user"}),
        encoding="utf-8",
    )

    result = load_environment_test_data(
        "users.json",
        Environment.PRODUCTION,
        tmp_path,
    )

    assert result == {"username": "production_user"}


def test_load_yaml_test_data(tmp_path):
    data_directory = tmp_path / "development"
    data_directory.mkdir()

    file_path = data_directory / "users.yaml"
    file_path.write_text(
        "username: dev_user\nactive: true\n",
        encoding="utf-8",
    )

    result = load_environment_test_data(
        "users.yaml",
        Environment.DEVELOPMENT,
        tmp_path,
    )

    assert result == {
        "username": "dev_user",
        "active": True,
    }


def test_missing_environment_test_data_raises_error(tmp_path):
    with pytest.raises(
        FileNotFoundError,
        match="test data file not found",
    ):
        load_environment_test_data(
            "missing.json",
            Environment.DEVELOPMENT,
            tmp_path,
        )


def test_invalid_environment_type_raises_error(tmp_path):
    with pytest.raises(
        ValueError,
        match="Environment must be an Environment enum value",
    ):
        load_environment_test_data(
            "users.json",
            "development",
            tmp_path,
        )


def test_absolute_file_path_is_rejected(tmp_path):
    absolute_file = tmp_path / "users.json"

    with pytest.raises(
        ValueError,
        match="relative path",
    ):
        load_environment_test_data(
            absolute_file,
            Environment.DEVELOPMENT,
            tmp_path,
        )


def test_path_traversal_is_rejected(tmp_path):
    with pytest.raises(
        ValueError,
        match="must remain inside its environment directory",
    ):
        load_environment_test_data(
            "../users.json",
            Environment.DEVELOPMENT,
            tmp_path,
        )


def test_custom_root_directory_is_supported(tmp_path):
    custom_root = tmp_path / "custom_data"
    data_directory = custom_root / "development"
    data_directory.mkdir(parents=True)

    file_path = data_directory / "users.json"
    file_path.write_text(
        json.dumps({"username": "custom_user"}),
        encoding="utf-8",
    )

    result = load_environment_test_data(
        "users.json",
        Environment.DEVELOPMENT,
        custom_root,
    )

    assert result == {"username": "custom_user"}


def test_environment_loader_reads_fresh_file_contents(tmp_path):
    data_directory = tmp_path / "development"
    data_directory.mkdir()

    file_path = data_directory / "users.json"
    file_path.write_text(
        json.dumps({"username": "Alice"}),
        encoding="utf-8",
    )

    first_result = load_environment_test_data(
        "users.json",
        Environment.DEVELOPMENT,
        tmp_path,
    )

    file_path.write_text(
        json.dumps({"username": "Bob"}),
        encoding="utf-8",
    )

    second_result = load_environment_test_data(
        "users.json",
        Environment.DEVELOPMENT,
        tmp_path,
    )

    assert first_result == {"username": "Alice"}
    assert second_result == {"username": "Bob"}


def test_load_nested_environment_test_data(tmp_path):
    data_directory = tmp_path / "development" / "users"
    data_directory.mkdir(parents=True)

    file_path = data_directory / "admin.json"
    file_path.write_text(
        json.dumps({"username": "admin"}),
        encoding="utf-8",
    )

    result = load_environment_test_data(
        "users/admin.json",
        Environment.DEVELOPMENT,
        tmp_path,
    )

    assert result == {"username": "admin"}


def test_windows_style_path_traversal_is_rejected(tmp_path):
    with pytest.raises(
        ValueError,
        match="must remain inside its environment directory",
    ):
        load_environment_test_data(
            r"..\users.json",
            Environment.DEVELOPMENT,
            tmp_path,
        )

def test_symlink_escape_is_rejected(tmp_path):
    environment_directory = tmp_path / "development"
    environment_directory.mkdir()

    outside_file = tmp_path / "outside.json"
    outside_file.write_text(
        json.dumps({"secret": "outside"}),
        encoding="utf-8",
    )

    symlink_path = environment_directory / "outside.json"

    try:
        symlink_path.symlink_to(outside_file)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation is not supported.")

    with pytest.raises(
        ValueError,
        match="must remain inside its environment directory",
    ):
        load_environment_test_data(
            "outside.json",
            Environment.DEVELOPMENT,
            tmp_path,
        )


def test_environment_directory_symlink_escape_is_rejected(tmp_path):
    data_root = tmp_path / "test_data"
    data_root.mkdir()

    outside_directory = tmp_path / "outside"
    outside_directory.mkdir()

    outside_file = outside_directory / "users.json"
    outside_file.write_text(
        json.dumps({"secret": "outside"}),
        encoding="utf-8",
    )

    environment_directory = data_root / "development"

    try:
        environment_directory.symlink_to(
            outside_directory,
            target_is_directory=True,
        )
    except (OSError, NotImplementedError):
        pytest.skip("Directory symlink creation is not supported.")

    with pytest.raises(
        ValueError,
        match="Environment directory must remain inside the test data root",
    ):
        load_environment_test_data(
            "users.json",
            Environment.DEVELOPMENT,
            data_root,
        )
