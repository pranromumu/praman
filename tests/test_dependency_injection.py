
from framework.config.failure_policy import FailurePolicy
from framework.config.resolver import resolve_config
from framework.config.settings import Settings
from framework.config.source import ConfigSource
from framework.config.source_spec import SourceSpec
from framework.config.cli_source import CLISource
from framework.config.env_source import EnvSource
from framework.config.yaml_source import YAMLSource


class FakeConfigSource(ConfigSource):
    def __init__(self, config: dict):
        self._config = config

    def get_config(self) -> dict:
        return self._config


def test_fake_source_implements_config_source():
    source = FakeConfigSource({"browser": "chromium"})

    assert isinstance(source, ConfigSource)


def test_resolver_with_fake_sources():
    fake_yaml = FakeConfigSource({
        "browser": "chromium",
        "timeout": 30000,
    })
    fake_env = FakeConfigSource({"browser": "firefox"})
    fake_cli = FakeConfigSource({
        "browser": "webkit",
        "headless": True,
    })

    result = resolve_config([
        SourceSpec(
            source=fake_yaml,
            failure_policy=FailurePolicy.REQUIRED,
        ),
        SourceSpec(
            source=fake_env,
            failure_policy=FailurePolicy.OPTIONAL,
        ),
        SourceSpec(
            source=fake_cli,
            failure_policy=FailurePolicy.OPTIONAL,
        ),
    ])

    assert result["browser"] == "webkit"
    assert result["timeout"] == 30000
    assert result["headless"] is True

def test_full_pipeline_with_fake_sources():
    fake_yaml = FakeConfigSource({
        "base_url": "https://yaml.example.com",
        "browser": "chromium",
        "headless": True,
        "timeout": 30000,
    })
    fake_env = FakeConfigSource({
        "browser": "firefox",
        "headless": False,
    })
    fake_cli = FakeConfigSource({
        "browser": "webkit",
    })

    resolved = resolve_config([
        SourceSpec(
            source=fake_yaml,
            failure_policy=FailurePolicy.REQUIRED,
        ),
        SourceSpec(
            source=fake_env,
            failure_policy=FailurePolicy.OPTIONAL,
        ),
        SourceSpec(
            source=fake_cli,
            failure_policy=FailurePolicy.OPTIONAL,
        ),
    ])

    settings = Settings.from_config(resolved)

    assert settings.BASE_URL == "https://yaml.example.com"
    assert settings.BROWSER == "webkit"
    assert settings.HEADLESS is False
    assert settings.TIMEOUT == 30000


def test_fake_pipeline_does_not_invoke_real_configuration_sources(
    monkeypatch,
):
    def fail_if_called(self):
        raise AssertionError(
            "A real configuration source was unexpectedly invoked."
        )

    monkeypatch.setattr(YAMLSource, "get_config", fail_if_called)
    monkeypatch.setattr(EnvSource, "get_config", fail_if_called)
    monkeypatch.setattr(CLISource, "get_config", fail_if_called)

    fake_yaml = FakeConfigSource({
        "base_url": "https://fake.com",
        "browser": "chromium",
        "headless": True,
        "timeout": 5000,
    })
    fake_env = FakeConfigSource({})
    fake_cli = FakeConfigSource({})

    resolved = resolve_config([
        SourceSpec(
            source=fake_yaml,
            failure_policy=FailurePolicy.REQUIRED,
        ),
        SourceSpec(
            source=fake_env,
            failure_policy=FailurePolicy.OPTIONAL,
        ),
        SourceSpec(
            source=fake_cli,
            failure_policy=FailurePolicy.OPTIONAL,
        ),
    ])

    settings = Settings.from_config(resolved)

    assert settings.BASE_URL == "https://fake.com"
    assert settings.BROWSER == "chromium"
    assert settings.HEADLESS is True
    assert settings.TIMEOUT == 5000