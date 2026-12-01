
from framework.config.cli_source import CLISource
from framework.config.env_source import EnvSource
from framework.config.environment import Environment
from framework.config.failure_policy import FailurePolicy
from framework.config.fake_source import FakeConfigSource
from framework.config.resolver import resolve_config
from framework.config.source_spec import SourceSpec
from framework.config.yaml_source import YAMLSource
from framework.contracts.config_source import ConfigSource


def test_fake_source_implements_config_source():
    source = FakeConfigSource({"browser": "firefox"})

    assert isinstance(source, ConfigSource)


def test_fake_source_returns_supplied_dictionary():
    config = {"browser": "firefox", "timeout": 60000}
    source = FakeConfigSource(config)

    result = source.get_config()

    assert result == config
    assert result is config


def test_fake_source_works_inside_source_spec():
    source = FakeConfigSource({"browser": "firefox"})
    spec = SourceSpec(
        source=source,
        failure_policy=FailurePolicy.OPTIONAL,
    )

    assert spec.source is source
    assert spec.failure_policy == FailurePolicy.OPTIONAL


def test_resolver_accepts_fake_source():
    fake = FakeConfigSource({"browser": "webkit"})
    spec = SourceSpec(
        source=fake,
        failure_policy=FailurePolicy.REQUIRED,
    )

    result = resolve_config([spec])

    assert result["browser"] == "webkit"


def test_fake_source_overrides_environment_source(monkeypatch, tmp_path):
    yaml_content = """
environments:
  staging:
    base_url: "https://staging.com"
    browser: chromium
    headless: true
    timeout: 30000
"""

    yaml_file = tmp_path / "qa-engine.yaml"
    yaml_file.write_text(yaml_content, encoding="utf-8")

    monkeypatch.setenv("PRAMAN_BROWSER", "firefox")

    fake_source = FakeConfigSource({"browser": "webkit"})

    sources = [
        SourceSpec(
            source=YAMLSource(str(yaml_file), Environment.STAGING),
            failure_policy=FailurePolicy.REQUIRED,
        ),
        SourceSpec(
            source=EnvSource(),
            failure_policy=FailurePolicy.OPTIONAL,
        ),
        SourceSpec(
            source=fake_source,
            failure_policy=FailurePolicy.OPTIONAL,
        ),
        SourceSpec(
            source=CLISource(args=[]),
            failure_policy=FailurePolicy.OPTIONAL,
        ),
    ]

    result = resolve_config(sources)

    assert result["browser"] == "webkit"


def test_cli_source_overrides_fake_source(monkeypatch, tmp_path):
    yaml_content = """
environments:
  staging:
    base_url: "https://staging.com"
    browser: chromium
    headless: true
    timeout: 30000
"""

    yaml_file = tmp_path / "qa-engine.yaml"
    yaml_file.write_text(yaml_content, encoding="utf-8")

    monkeypatch.setenv("PRAMAN_BROWSER", "firefox")

    fake_source = FakeConfigSource({"browser": "webkit"})
    cli_source = CLISource(args=["--browser", "chromium"])

    sources = [
        SourceSpec(
            source=YAMLSource(str(yaml_file), Environment.STAGING),
            failure_policy=FailurePolicy.REQUIRED,
        ),
        SourceSpec(
            source=EnvSource(),
            failure_policy=FailurePolicy.OPTIONAL,
        ),
        SourceSpec(
            source=fake_source,
            failure_policy=FailurePolicy.OPTIONAL,
        ),
        SourceSpec(
            source=cli_source,
            failure_policy=FailurePolicy.OPTIONAL,
        ),
    ]

    result = resolve_config(sources)

    assert result["browser"] == "chromium"