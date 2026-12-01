
import json

import pytest

from framework.data import load_test_data


def test_load_json_file(tmp_path):
    data = {
        "username": "tester",
        "password": "secret",
        "active": True,
    }

    file_path = tmp_path / "users.json"
    file_path.write_text(json.dumps(data), encoding="utf-8")

    result = load_test_data(file_path)

    assert result == data


def test_load_yaml_file(tmp_path):
    file_path = tmp_path / "users.yaml"
    file_path.write_text(
        "username: tester\n"
        "password: secret\n"
        "active: true\n",
        encoding="utf-8",
    )

    result = load_test_data(file_path)

    assert result == {
        "username": "tester",
        "password": "secret",
        "active": True,
    }


def test_load_yml_file(tmp_path):
    file_path = tmp_path / "users.yml"
    file_path.write_text("username: tester\n", encoding="utf-8")

    result = load_test_data(file_path)

    assert result == {"username": "tester"}


def test_load_nested_data_preserves_types(tmp_path):
    data = {
        "users": [
            {"name": "Alice", "active": True},
            {"name": "Bob", "active": False},
        ],
        "settings": {
            "retries": 3,
            "timeout": 5.5,
        },
    }

    file_path = tmp_path / "nested.json"
    file_path.write_text(json.dumps(data), encoding="utf-8")

    result = load_test_data(file_path)

    assert result == data
    assert isinstance(result["users"], list)
    assert isinstance(result["users"][0]["active"], bool)
    assert isinstance(result["settings"]["retries"], int)
    assert isinstance(result["settings"]["timeout"], float)


def test_load_json_with_utf8_bom(tmp_path):
    file_path = tmp_path / "bom.json"
    file_path.write_text(
        '\ufeff{"username": "tester"}',
        encoding="utf-8",
    )

    result = load_test_data(file_path)

    assert result == {"username": "tester"}

def test_load_yaml_with_utf8_bom(tmp_path):
    file_path = tmp_path / "bom.yaml"
    file_path.write_text(
        "\ufeffusername: tester\n",
        encoding="utf-8",
    )

    result = load_test_data(file_path)

    assert result == {"username": "tester"}


def test_missing_file_raises_file_not_found_error(tmp_path):
    file_path = tmp_path / "missing.json"

    with pytest.raises(FileNotFoundError, match="test data file not found"):
        load_test_data(file_path)


def test_unsupported_extension_raises_value_error(tmp_path):
    file_path = tmp_path / "users.csv"
    file_path.write_text("username\nAlice\n", encoding="utf-8")

    with pytest.raises(ValueError, match="Unsupported test data format"):
        load_test_data(file_path)


def test_malformed_json_raises_value_error(tmp_path):
    file_path = tmp_path / "invalid.json"
    file_path.write_text('{"username": ', encoding="utf-8")

    with pytest.raises(ValueError, match="Error parsing JSON"):
        load_test_data(file_path)


def test_malformed_yaml_raises_value_error(tmp_path):
    file_path = tmp_path / "invalid.yaml"
    file_path.write_text("username: [Alice\n", encoding="utf-8")

    with pytest.raises(ValueError, match="Error parsing YAML"):
        load_test_data(file_path)


@pytest.mark.parametrize(
    "content",
    [
        "",
        "   ",
        "null",
    ],
)
def test_empty_or_null_file_raises_value_error(tmp_path, content):
    file_path = tmp_path / "empty.json"
    file_path.write_text(content, encoding="utf-8")

    with pytest.raises(ValueError, match="empty or contains null"):
        load_test_data(file_path)


def test_loader_reads_fresh_file_contents(tmp_path):
    file_path = tmp_path / "users.json"

    file_path.write_text(
        '{"username": "Alice"}',
        encoding="utf-8",
    )

    first_result = load_test_data(file_path)

    file_path.write_text(
        '{"username": "Bob"}',
        encoding="utf-8",
    )

    second_result = load_test_data(file_path)

    assert first_result == {"username": "Alice"}
    assert second_result == {"username": "Bob"}


def test_load_json_list_preserves_list_structure(tmp_path):
    data = [
        {"username": "Alice"},
        {"username": "Bob"},
    ]

    file_path = tmp_path / "users.json"
    file_path.write_text(json.dumps(data), encoding="utf-8")

    result = load_test_data(file_path)

    assert result == data
    assert isinstance(result, list)
    assert result[0]["username"] == "Alice"