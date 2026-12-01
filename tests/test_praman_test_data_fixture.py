import json

import pytest

from framework import pytest_plugin
from framework.config.environment import Environment


def test_praman_test_data_loads_environment_file(
    tmp_path,
    monkeypatch,
):
    data_root = tmp_path / "test_data"
    environment_dir = data_root / "development"
    environment_dir.mkdir(parents=True)

    data_file = environment_dir / "users.json"
    data_file.write_text(
        json.dumps({"valid_user": {"username": "tester"}}),
        encoding="utf-8",
    )

    monkeypatch.setenv("PRAMAN_ENVIRONMENT", "development")
    monkeypatch.setenv("PRAMAN_TEST_DATA_DIR", str(data_root))
    monkeypatch.delenv("PRAMAN_CONFIG_FILE", raising=False)

    loader = pytest_plugin.praman_test_data.__wrapped__()
    users = loader("users.json")

    assert users["valid_user"]["username"] == "tester"


def test_praman_test_data_does_not_require_config_file(
    tmp_path,
    monkeypatch,
):
    data_root = tmp_path / "test_data"
    environment_dir = data_root / "staging"
    environment_dir.mkdir(parents=True)

    (environment_dir / "users.json").write_text(
        '{"username": "staging-user"}',
        encoding="utf-8",
    )

    monkeypatch.setenv("PRAMAN_ENVIRONMENT", "staging")
    monkeypatch.setenv("PRAMAN_TEST_DATA_DIR", str(data_root))
    monkeypatch.delenv("PRAMAN_CONFIG_FILE", raising=False)

    loader = pytest_plugin.praman_test_data.__wrapped__()

    assert loader("users.json") == {
        "username": "staging-user"
    }


def test_praman_test_data_requires_environment(
    monkeypatch,
):
    monkeypatch.delenv("PRAMAN_ENVIRONMENT", raising=False)

    with pytest.raises(
        pytest.UsageError,
        match="PRAMAN_ENVIRONMENT",
    ):
        pytest_plugin.praman_test_data.__wrapped__()


def test_praman_test_data_rejects_invalid_environment(
    monkeypatch,
):
    monkeypatch.setenv("PRAMAN_ENVIRONMENT", "testing")

    with pytest.raises(
        pytest.UsageError,
        match="Unsupported environment",
    ):
        pytest_plugin.praman_test_data.__wrapped__()


def test_praman_test_data_uses_default_directory(
    tmp_path,
    monkeypatch,
):
    environment_dir = tmp_path / "tests" / "test_data" / "production"
    environment_dir.mkdir(parents=True)

    (environment_dir / "users.json").write_text(
        '{"username": "production-user"}',
        encoding="utf-8",
    )

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PRAMAN_ENVIRONMENT", "production")
    monkeypatch.delenv("PRAMAN_TEST_DATA_DIR", raising=False)

    loader = pytest_plugin.praman_test_data.__wrapped__()

    assert loader("users.json") == {
        "username": "production-user"
    }


def test_praman_test_data_reads_file_again_on_each_call(
    tmp_path,
    monkeypatch,
):
    data_root = tmp_path / "test_data"
    environment_dir = data_root / "development"
    environment_dir.mkdir(parents=True)

    data_file = environment_dir / "users.json"
    data_file.write_text(
        '{"username": "first-user"}',
        encoding="utf-8",
    )

    monkeypatch.setenv("PRAMAN_ENVIRONMENT", "development")
    monkeypatch.setenv("PRAMAN_TEST_DATA_DIR", str(data_root))

    loader = pytest_plugin.praman_test_data.__wrapped__()

    first_result = loader("users.json")

    data_file.write_text(
        '{"username": "second-user"}',
        encoding="utf-8",
    )

    second_result = loader("users.json")

    assert first_result["username"] == "first-user"
    assert second_result["username"] == "second-user"


@pytest.fixture
def configured_test_data_environment(tmp_path, monkeypatch):
    data_root = tmp_path / "test_data"
    environment_dir = data_root / "development"
    environment_dir.mkdir(parents=True)

    data_file = environment_dir / "users.json"
    data_file.write_text(
        '{"username": "fixture-user"}',
        encoding="utf-8",
    )

    monkeypatch.setenv("PRAMAN_ENVIRONMENT", "development")
    monkeypatch.setenv("PRAMAN_TEST_DATA_DIR", str(data_root))


def test_praman_test_data_works_as_pytest_fixture(
    configured_test_data_environment,
    praman_test_data,
):
    users = praman_test_data("users.json")

    assert users["username"] == "fixture-user"