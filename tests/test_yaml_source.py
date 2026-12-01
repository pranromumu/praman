
import pytest

from framework.config.environment import Environment
from framework.config.yaml_source import YAMLSource
from framework.contracts.config_source import ConfigSource


def test_valid_staging_configuration(tmp_path):
    yaml_content = """
environments:
  staging:
    base_url: "https://staging.client.com"
    headless: true
    timeout: 30000
"""
    temp_file = tmp_path / "qa-engine.yaml"
    temp_file.write_text(yaml_content)

    source = YAMLSource(str(temp_file), Environment.STAGING)
    config = source.get_config()

    assert config["base_url"] == "https://staging.client.com"
    assert config["headless"] is True
    assert config["timeout"] == 30000


def test_valid_development_configuration(tmp_path):
    yaml_content = """
environments:
  development:
    base_url: "https://dev.client.com"
    headless: false
    timeout: 30000
"""
    temp_file = tmp_path / "qa-engine.yaml"
    temp_file.write_text(yaml_content)

    source = YAMLSource(str(temp_file), Environment.DEVELOPMENT)
    config = source.get_config()

    assert config["base_url"] == "https://dev.client.com"
    assert config["headless"] is False
    assert config["timeout"] == 30000


def test_multiple_environments_return_requested_configuration(tmp_path):
    yaml_content = """
environments:
  staging:
    base_url: "https://staging.client.com"
    timeout: 30000
  development:
    base_url: "https://dev.client.com"
    timeout: 10000
"""
    temp_file = tmp_path / "qa-engine.yaml"
    temp_file.write_text(yaml_content, encoding="utf-8")

    source = YAMLSource(str(temp_file), Environment.STAGING)
    config = source.get_config()

    assert config["base_url"] == "https://staging.client.com"
    assert config["timeout"] == 30000
    assert "development" not in config


def test_multiple_environments_return_development_configuration(tmp_path):
    yaml_content = """
environments:
  staging:
    base_url: "https://staging.client.com"
    timeout: 30000
  development:
    base_url: "https://dev.client.com"
    timeout: 10000
"""
    temp_file = tmp_path / "qa-engine.yaml"
    temp_file.write_text(yaml_content, encoding="utf-8")

    source = YAMLSource(str(temp_file), Environment.DEVELOPMENT)
    config = source.get_config()

    assert config["base_url"] == "https://dev.client.com"
    assert config["timeout"] == 10000
    assert "staging" not in config


def test_unrelated_environment_does_not_affect_staging_configuration(tmp_path):
    yaml_content = """
environments:
  staging:
    base_url: "https://staging.client.com"
    timeout: 30000
  development:
    base_url: "https://dev.client.com"
    timeout: 10000
  production:
    base_url: "https://production.client.com"
    timeout: 60000
"""
    temp_file = tmp_path / "qa-engine.yaml"
    temp_file.write_text(yaml_content, encoding="utf-8")

    source = YAMLSource(str(temp_file), Environment.STAGING)
    config = source.get_config()

    assert config == {
        "base_url": "https://staging.client.com",
        "timeout": 30000,
    }


def test_nested_configuration_values_are_preserved(tmp_path):
    yaml_content = """
environments:
  staging:
    base_url: "https://staging.client.com"
    browser:
      name: chromium
      options:
        - headless
        - slow_mo
    retries:
      count: 3
"""
    temp_file = tmp_path / "nested-staging.yaml"
    temp_file.write_text(yaml_content, encoding="utf-8")

    source = YAMLSource(str(temp_file), Environment.STAGING)
    config = source.get_config()

    assert config["base_url"] == "https://staging.client.com"
    assert config["browser"] == {
        "name": "chromium",
        "options": ["headless", "slow_mo"],
    }
    assert config["retries"] == {"count": 3}


def test_browser_settings_configuration_is_preserved(tmp_path):
    yaml_content = """
environments:
  staging:
    base_url: "https://staging.client.com"
    browser_settings:
      viewport:
        width: 1920
        height: 1080
      locale: "en-GB"
      timezone_id: "Europe/London"
      ignore_https_errors: false
"""
    temp_file = tmp_path / "browser-settings.yaml"
    temp_file.write_text(yaml_content, encoding="utf-8")

    source = YAMLSource(str(temp_file), Environment.STAGING)
    config = source.get_config()

    assert config["browser_settings"] == {
        "viewport": {
            "width": 1920,
            "height": 1080,
        },
        "locale": "en-GB",
        "timezone_id": "Europe/London",
        "ignore_https_errors": False,
    }


def test_yaml_scalar_types_are_preserved(tmp_path):
    yaml_content = """
environments:
  staging:
    enabled: true
    retries: 3
    threshold: 0.75
    label: "staging"
"""
    temp_file = tmp_path / "scalar-types.yaml"
    temp_file.write_text(yaml_content, encoding="utf-8")

    source = YAMLSource(str(temp_file), Environment.STAGING)
    config = source.get_config()

    assert config["enabled"] is True
    assert type(config["retries"]) is int
    assert config["retries"] == 3
    assert type(config["threshold"]) is float
    assert config["threshold"] == 0.75
    assert config["label"] == "staging"


def test_utf8_bom_configuration_loads_successfully(tmp_path):
    yaml_content = """environments:
  staging:
    base_url: "https://staging.client.com"
    headless: true
    timeout: 30000
"""
    temp_file = tmp_path / "qa-engine.yaml"
    temp_file.write_text(yaml_content, encoding="utf-8-sig")

    source = YAMLSource(str(temp_file), Environment.STAGING)
    config = source.get_config()

    assert config["base_url"] == "https://staging.client.com"
    assert config["headless"] is True
    assert config["timeout"] == 30000


def test_missing_file_raises_error(tmp_path):
    source = YAMLSource(
        str(tmp_path / "nonexistent.yaml"),
        Environment.STAGING,
    )

    with pytest.raises(
        FileNotFoundError,
        match="Praman configuration file not found",
    ):
        source.get_config()


def test_empty_file_raises_error(tmp_path):
    temp_file = tmp_path / "empty.yaml"
    temp_file.write_text("", encoding="utf-8")

    source = YAMLSource(str(temp_file), Environment.STAGING)

    with pytest.raises(
        ValueError,
        match=r"Configuration file .* is empty\.",
    ):
        source.get_config()


def test_comment_only_file_raises_error(tmp_path):
    temp_file = tmp_path / "comments.yaml"
    temp_file.write_text(
        "# Praman configuration\n"
        "# No configuration values provided\n",
        encoding="utf-8",
    )

    source = YAMLSource(str(temp_file), Environment.STAGING)

    with pytest.raises(
        ValueError,
        match=r"Configuration file .* is empty\.",
    ):
        source.get_config()


def test_null_yaml_document_raises_error(tmp_path):
    temp_file = tmp_path / "null.yaml"
    temp_file.write_text("null\n", encoding="utf-8")

    source = YAMLSource(str(temp_file), Environment.STAGING)

    with pytest.raises(
        ValueError,
        match=r"Configuration file .* is empty\.",
    ):
        source.get_config()


def test_invalid_yaml_raises_error(tmp_path):
    yaml_content = """
environments:
  staging:
    base_url: "https://staging.client.com
    headless: true
"""
    temp_file = tmp_path / "qa-engine.yaml"
    temp_file.write_text(yaml_content)

    source = YAMLSource(str(temp_file), Environment.STAGING)

    with pytest.raises(ValueError, match="Error parsing YAML"):
        source.get_config()


def test_missing_environments_raises_error(tmp_path):
    yaml_content = 'base_url: "https://dev.client.com"'
    temp_file = tmp_path / "qa-engine.yaml"
    temp_file.write_text(yaml_content)

    source = YAMLSource(str(temp_file), Environment.STAGING)

    with pytest.raises(
        ValueError,
        match="Missing or invalid 'environments' key",
    ):
        source.get_config()


def test_invalid_environments_type_raises_error(tmp_path):
    yaml_content = "environments: just_a_string"
    temp_file = tmp_path / "qa-engine.yaml"
    temp_file.write_text(yaml_content)

    source = YAMLSource(str(temp_file), Environment.STAGING)

    with pytest.raises(
        ValueError,
        match="Missing or invalid 'environments' key",
    ):
        source.get_config()


def test_null_environments_raises_clear_error(tmp_path):
    temp_file = tmp_path / "null-environments.yaml"
    temp_file.write_text(
        "environments: null\n",
        encoding="utf-8",
    )

    source = YAMLSource(str(temp_file), Environment.STAGING)

    with pytest.raises(
        ValueError,
        match=r"Missing or invalid 'environments' key",
    ):
        source.get_config()


def test_empty_environments_mapping_raises_error(tmp_path):
    temp_file = tmp_path / "empty-environments.yaml"
    temp_file.write_text(
        "environments: {}\n",
        encoding="utf-8",
    )

    source = YAMLSource(str(temp_file), Environment.STAGING)

    with pytest.raises(
        ValueError,
        match=r"Configuration for environment 'staging' not found",
    ):
        source.get_config()


def test_null_environment_configuration_raises_error(tmp_path):
    temp_file = tmp_path / "null-staging.yaml"
    temp_file.write_text(
        "environments:\n  staging: null\n",
        encoding="utf-8",
    )

    source = YAMLSource(str(temp_file), Environment.STAGING)

    with pytest.raises(
        ValueError,
        match=r"Configuration for environment 'staging' not found",
    ):
        source.get_config()


def test_numeric_environment_configuration_raises_error(tmp_path):
    temp_file = tmp_path / "numeric-staging.yaml"
    temp_file.write_text(
        "environments:\n  staging: 42\n",
        encoding="utf-8",
    )

    source = YAMLSource(str(temp_file), Environment.STAGING)

    with pytest.raises(
        ValueError,
        match=r"Configuration for environment 'staging' must be a dictionary",
    ):
        source.get_config()


def test_boolean_environment_configuration_raises_error(tmp_path):
    temp_file = tmp_path / "boolean-staging.yaml"
    temp_file.write_text(
        "environments:\n  staging: true\n",
        encoding="utf-8",
    )

    source = YAMLSource(str(temp_file), Environment.STAGING)

    with pytest.raises(
        ValueError,
        match=r"Configuration for environment 'staging' must be a dictionary",
    ):
        source.get_config()


def test_root_list_raises_clear_error(tmp_path):
    temp_file = tmp_path / "root-list.yaml"
    temp_file.write_text(
        "- staging\n- development\n",
        encoding="utf-8",
    )

    source = YAMLSource(str(temp_file), Environment.STAGING)

    with pytest.raises(
        ValueError,
        match=r"Missing or invalid 'environments' key",
    ):
        source.get_config()


def test_numeric_root_raises_clear_error(tmp_path):
    temp_file = tmp_path / "numeric-root.yaml"
    temp_file.write_text("42\n", encoding="utf-8")

    source = YAMLSource(str(temp_file), Environment.STAGING)

    with pytest.raises(
        ValueError,
        match=r"Missing or invalid 'environments' key",
    ):
        source.get_config()


def test_string_root_raises_clear_error(tmp_path):
    temp_file = tmp_path / "string-root.yaml"
    temp_file.write_text(
        '"staging configuration"\n',
        encoding="utf-8",
    )

    source = YAMLSource(str(temp_file), Environment.STAGING)

    with pytest.raises(
        ValueError,
        match=r"Missing or invalid 'environments' key",
    ):
        source.get_config()


def test_missing_requested_environment_raises_error(tmp_path):
    yaml_content = """
environments:
  development:
    base_url: "https://dev.client.com"
"""
    temp_file = tmp_path / "qa-engine.yaml"
    temp_file.write_text(yaml_content)

    source = YAMLSource(str(temp_file), Environment.STAGING)

    with pytest.raises(
        ValueError,
        match="Configuration for environment 'staging' not found",
    ):
        source.get_config()


def test_environment_not_a_dictionary_raises_error(tmp_path):
    yaml_content = """
environments:
  staging: "https://staging.client.com"
"""
    temp_file = tmp_path / "qa-engine.yaml"
    temp_file.write_text(yaml_content)

    source = YAMLSource(str(temp_file), Environment.STAGING)

    with pytest.raises(ValueError, match="must be a dictionary"):
        source.get_config()


def test_negative_timeout_is_returned_not_rejected(tmp_path):
    """This proves YAMLSource does NOT do business validation."""
    yaml_content = """
environments:
  staging:
    base_url: "https://staging.client.com"
    headless: true
    timeout: -500
"""
    temp_file = tmp_path / "qa-engine.yaml"
    temp_file.write_text(yaml_content)

    source = YAMLSource(str(temp_file), Environment.STAGING)
    config = source.get_config()

    # YAMLSource should return -500 without rejecting it!
    assert config["timeout"] == -500


def test_yaml_source_is_config_source(tmp_path):
    yaml_content = """
environments:
  staging:
    base_url: "https://staging.client.com"
    headless: true
    timeout: 30000
"""
    temp_file = tmp_path / "qa-engine.yaml"
    temp_file.write_text(yaml_content)

    source = YAMLSource(str(temp_file), Environment.STAGING)

    assert isinstance(source, ConfigSource)


def test_yaml_source_reads_updated_file_contents(tmp_path):
    temp_file = tmp_path / "qa-engine.yaml"
    temp_file.write_text(
        "environments:\n  staging:\n    timeout: 10000\n",
        encoding="utf-8",
    )

    source = YAMLSource(str(temp_file), Environment.STAGING)

    first_config = source.get_config()
    assert first_config["timeout"] == 10000

    temp_file.write_text(
        "environments:\n  staging:\n    timeout: 20000\n",
        encoding="utf-8",
    )

    second_config = source.get_config()

    assert second_config["timeout"] == 20000


def test_yaml_source_returns_fresh_configuration_dict(tmp_path):
    temp_file = tmp_path / "qa-engine.yaml"
    temp_file.write_text(
        "environments:\n  staging:\n    timeout: 10000\n",
        encoding="utf-8",
    )

    source = YAMLSource(str(temp_file), Environment.STAGING)

    first_config = source.get_config()
    first_config["timeout"] = 99999

    second_config = source.get_config()

    assert second_config["timeout"] == 10000
    assert second_config is not first_config


def test_yaml_source_instances_select_environments_independently(tmp_path):
    temp_file = tmp_path / "qa-engine.yaml"
    temp_file.write_text(
        "environments:\n"
        "  staging:\n"
        "    base_url: 'https://staging.example.com'\n"
        "    timeout: 10000\n"
        "  development:\n"
        "    base_url: 'https://dev.example.com'\n"
        "    timeout: 5000\n",
        encoding="utf-8",
    )

    staging_source = YAMLSource(str(temp_file), Environment.STAGING)
    development_source = YAMLSource(
        str(temp_file),
        Environment.DEVELOPMENT,
    )

    staging_config = staging_source.get_config()
    development_config = development_source.get_config()

    assert staging_config["base_url"] == "https://staging.example.com"
    assert staging_config["timeout"] == 10000

    assert development_config["base_url"] == "https://dev.example.com"
    assert development_config["timeout"] == 5000

    # Reading development must not change staging's configuration.
    assert staging_source.get_config()["timeout"] == 10000


def test_yaml_source_nested_mutations_do_not_persist_between_reads(tmp_path):
    temp_file = tmp_path / "qa-engine.yaml"
    temp_file.write_text(
        "environments:\n"
        "  staging:\n"
        "    browser:\n"
        "      name: chromium\n"
        "      options:\n"
        "        - headless\n"
        "    retries:\n"
        "      count: 3\n",
        encoding="utf-8",
    )

    source = YAMLSource(str(temp_file), Environment.STAGING)

    first_config = source.get_config()
    first_config["browser"]["name"] = "firefox"
    first_config["browser"]["options"].append("debug")
    first_config["retries"]["count"] = 99

    second_config = source.get_config()

    assert second_config["browser"]["name"] == "chromium"
    assert second_config["browser"]["options"] == ["headless"]
    assert second_config["retries"]["count"] == 3


def test_yaml_source_raises_if_file_is_deleted_after_initialization(tmp_path):
    temp_file = tmp_path / "qa-engine.yaml"
    temp_file.write_text(
        "environments:\n  staging:\n    timeout: 10000\n",
        encoding="utf-8",
    )

    source = YAMLSource(str(temp_file), Environment.STAGING)

    temp_file.unlink()

    with pytest.raises(
        FileNotFoundError,
        match="configuration file not found",
    ):
        source.get_config()


def test_yaml_source_recovers_after_missing_file_is_restored(tmp_path):
    temp_file = tmp_path / "qa-engine.yaml"
    temp_file.write_text(
        "environments:\n  staging:\n    timeout: 10000\n",
        encoding="utf-8",
    )

    source = YAMLSource(str(temp_file), Environment.STAGING)

    temp_file.unlink()

    with pytest.raises(FileNotFoundError):
        source.get_config()

    temp_file.write_text(
        "environments:\n  staging:\n    timeout: 20000\n",
        encoding="utf-8",
    )

    config = source.get_config()

    assert config["timeout"] == 20000


def test_yaml_source_recovers_after_malformed_yaml_is_corrected(tmp_path):
    temp_file = tmp_path / "qa-engine.yaml"
    temp_file.write_text(
        "environments:\n  staging:\n    timeout: [10000\n",
        encoding="utf-8",
    )

    source = YAMLSource(str(temp_file), Environment.STAGING)

    with pytest.raises(ValueError, match="Error parsing YAML file"):
        source.get_config()

    temp_file.write_text(
        "environments:\n  staging:\n    timeout: 25000\n",
        encoding="utf-8",
    )

    config = source.get_config()

    assert config["timeout"] == 25000


def test_yaml_source_propagates_file_open_oserror(tmp_path, monkeypatch):
    temp_file = tmp_path / "qa-engine.yaml"
    temp_file.write_text(
        "environments:\n  staging:\n    timeout: 10000\n",
        encoding="utf-8",
    )

    source = YAMLSource(str(temp_file), Environment.STAGING)

    def raise_open_error(*args, **kwargs):
        raise OSError("Simulated file access failure")

    monkeypatch.setattr("pathlib.Path.open", raise_open_error)

    with pytest.raises(OSError, match="Simulated file access failure"):
        source.get_config()


def test_invalid_utf8_encoding_raises_unicode_decode_error(tmp_path):
    config_file = tmp_path / "invalid-utf8.yaml"
    config_file.write_bytes(
        b"environments:\n"
        b"  staging:\n"
        b"    timeout: \xff\n"
    )

    source = YAMLSource(str(config_file), Environment.STAGING)

    with pytest.raises(UnicodeDecodeError):
        source.get_config()


def test_yaml_source_rejects_invalid_environment_argument(tmp_path):
    with pytest.raises(
        TypeError,
        match="env must be an Environment enum value",
    ):
        YAMLSource(str(tmp_path / "qa-engine.yaml"), "staging")


def test_yaml_source_rejects_directory_as_configuration_file(tmp_path):
    source = YAMLSource(str(tmp_path), Environment.STAGING)

    with pytest.raises(
        FileNotFoundError,
        match="Praman configuration file not found",
    ):
        source.get_config()


def test_yaml_source_rejects_duplicate_keys(tmp_path):
    temp_file = tmp_path / "duplicate-keys.yaml"
    temp_file.write_text(
        "environments:\n"
        "  staging:\n"
        "    timeout: 10000\n"
        "    timeout: 30000\n",
        encoding="utf-8",
    )

    source = YAMLSource(str(temp_file), Environment.STAGING)

    with pytest.raises(
        ValueError,
        match=r"duplicate key 'timeout'",
    ):
        source.get_config()


def test_yaml_source_rejects_duplicate_nested_keys(tmp_path):
    temp_file = tmp_path / "duplicate-nested-keys.yaml"
    temp_file.write_text(
        "environments:\n"
        "  staging:\n"
        "    browser_settings:\n"
        "      viewport:\n"
        "        width: 1280\n"
        "        width: 1920\n",
        encoding="utf-8",
    )

    source = YAMLSource(str(temp_file), Environment.STAGING)

    with pytest.raises(
        ValueError,
        match=r"duplicate key 'width'",
    ):
        source.get_config()


def test_yaml_source_preserves_yaml_merge_key_overrides(tmp_path):
    temp_file = tmp_path / "yaml-merge.yaml"
    temp_file.write_text(
        "defaults: &defaults\n"
        "  timeout: 10000\n"
        "  headless: true\n"
        "environments:\n"
        "  staging:\n"
        "    <<: *defaults\n"
        "    timeout: 30000\n",
        encoding="utf-8",
    )

    source = YAMLSource(str(temp_file), Environment.STAGING)
    config = source.get_config()

    assert config["timeout"] == 30000
    assert config["headless"] is True