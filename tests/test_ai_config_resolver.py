
from framework.config.resolver import resolve_config
from framework.config.source import ConfigSource
from framework.config.failure_policy import FailurePolicy
from framework.config.source_spec import SourceSpec


class FakeAIConfigSource(ConfigSource):
    def __init__(self, config):
        self._config = config

    def get_config(self):
        return self._config


def test_ai_settings_merge_across_yaml_environment_and_cli():
    yaml_source = FakeAIConfigSource({
        "ai": {
            "enabled": False,
            "provider": "openai",
            "model": "yaml-model",
            "timeout_seconds": 30,
            "max_evidence_events": 20,
            "max_output_tokens": 1500,
            "allow_external_data": False,
        }
    })

    env_source = FakeAIConfigSource({
        "ai": {
            "enabled": True,
            "timeout_seconds": 45,
        }
    })

    cli_source = FakeAIConfigSource({
        "ai": {
            "model": "cli-model",
            "max_output_tokens": 2000,
        }
    })

    result = resolve_config([
        SourceSpec(yaml_source, FailurePolicy.REQUIRED),
        SourceSpec(env_source, FailurePolicy.REQUIRED),
        SourceSpec(cli_source, FailurePolicy.REQUIRED),
    ])

    assert result["ai"] == {
        "enabled": True,
        "provider": "openai",
        "model": "cli-model",
        "timeout_seconds": 45,
        "max_evidence_events": 20,
        "max_output_tokens": 2000,
        "allow_external_data": False,
    }


def test_ai_settings_preserve_yaml_values_when_environment_overrides_one_field():
    yaml_source = FakeAIConfigSource({
        "ai": {
            "enabled": False,
            "provider": "openai",
            "model": "yaml-model",
            "timeout_seconds": 30,
        }
    })

    env_source = FakeAIConfigSource({
        "ai": {
            "enabled": True,
        }
    })

    result = resolve_config([
        SourceSpec(yaml_source, FailurePolicy.REQUIRED),
        SourceSpec(env_source, FailurePolicy.REQUIRED),
    ])

    assert result["ai"] == {
        "enabled": True,
        "provider": "openai",
        "model": "yaml-model",
        "timeout_seconds": 30,
    }


def test_empty_ai_override_does_not_erase_existing_settings():
    yaml_source = FakeAIConfigSource({
        "ai": {
            "enabled": True,
            "provider": "openai",
            "model": "yaml-model",
        }
    })

    env_source = FakeAIConfigSource({
        "ai": {},
    })

    result = resolve_config([
        SourceSpec(yaml_source, FailurePolicy.REQUIRED),
        SourceSpec(env_source, FailurePolicy.REQUIRED),
    ])

    assert result["ai"] == {
        "enabled": True,
        "provider": "openai",
        "model": "yaml-model",
    }


def test_ai_settings_source_dictionaries_are_not_mutated():
    yaml_config = {
        "ai": {
            "enabled": False,
            "provider": "openai",
            "model": "yaml-model",
        }
    }

    env_config = {
        "ai": {
            "enabled": True,
        }
    }

    yaml_source = FakeAIConfigSource(yaml_config)
    env_source = FakeAIConfigSource(env_config)

    resolve_config([
        SourceSpec(yaml_source, FailurePolicy.REQUIRED),
        SourceSpec(env_source, FailurePolicy.REQUIRED),
    ])

    assert yaml_source.get_config() == {
        "ai": {
            "enabled": False,
            "provider": "openai",
            "model": "yaml-model",
        }
    }

    assert env_source.get_config() == {
        "ai": {
            "enabled": True,
        }
    }
