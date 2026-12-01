
import inspect

from framework.config.cli_source import CLISource
from framework.config.env_source import EnvSource
from framework.config.failure_policy import FailurePolicy
from framework.config.fake_source import FakeConfigSource
from framework.config.pipeline_builder import build_ci_pipeline
from framework.config.pipeline_registry import PIPELINE_REGISTRY
from framework.config.pipeline_selector import select_pipeline
from framework.config.resolver import resolve_config


def test_1_ci_builder_exists():
    assert callable(build_ci_pipeline)


def test_2_dependencies_are_passed_in():
    yaml = FakeConfigSource({"base_url": "https://yaml.com"})
    env = FakeConfigSource({"browser": "firefox"})
    github = FakeConfigSource({"api_key": "12345"})
    cli = FakeConfigSource({"browser": "webkit"})

    specs = build_ci_pipeline(yaml, env, github, cli)

    assert len(specs) == 4
    assert specs[0].source is yaml
    assert specs[1].source is env
    assert specs[2].source is github
    assert specs[3].source is cli


def test_3_correct_failure_policies():
    yaml = FakeConfigSource({"base_url": "https://yaml.com"})
    env = FakeConfigSource({})
    github = FakeConfigSource({})
    cli = FakeConfigSource({})

    specs = build_ci_pipeline(yaml, env, github, cli)

    assert specs[0].failure_policy == FailurePolicy.REQUIRED
    assert specs[1].failure_policy == FailurePolicy.OPTIONAL
    assert specs[2].failure_policy == FailurePolicy.REQUIRED
    assert specs[3].failure_policy == FailurePolicy.OPTIONAL


def test_4_correct_ordering():
    yaml = FakeConfigSource({"base_url": "https://yaml.com"})
    env = FakeConfigSource({})
    github = FakeConfigSource({})
    cli = FakeConfigSource({})

    specs = build_ci_pipeline(yaml, env, github, cli)

    assert [spec.source for spec in specs] == [
        yaml,
        env,
        github,
        cli,
    ]


def test_5_resolver_public_signature_remains_unchanged():
    sig = inspect.signature(resolve_config)
    params = list(sig.parameters.values())

    assert len(params) == 1
    assert params[0].name == "sources"


def test_6_unit_tests_can_inject_fakes():
    yaml = FakeConfigSource({
        "base_url": "https://yaml.com",
        "browser": "chromium",
        "headless": True,
        "timeout": 30000,
    })
    env = FakeConfigSource({"browser": "firefox"})
    github = FakeConfigSource({})
    cli = FakeConfigSource({"browser": "webkit"})

    specs = build_ci_pipeline(yaml, env, github, cli)
    result = resolve_config(specs)

    assert result["browser"] == "webkit"
    assert result["base_url"] == "https://yaml.com"


def test_7_registry_points_to_ci_builder():
    assert "ci" in PIPELINE_REGISTRY
    assert PIPELINE_REGISTRY["ci"] is build_ci_pipeline

    yaml = FakeConfigSource({
        "base_url": "https://yaml.com",
        "browser": "chromium",
        "headless": True,
        "timeout": 30000,
    })
    env = FakeConfigSource({})
    github = FakeConfigSource({})
    cli = FakeConfigSource({"browser": "webkit"})

    specs = select_pipeline(
        "ci",
        yaml_source=yaml,
        env_source=env,
        github_source=github,
        cli_source=cli,
    )

    assert len(specs) == 4
    assert specs[3].source is cli


def test_ci_pipeline_without_cli_source():
    yaml = FakeConfigSource({"base_url": "https://yaml.com"})
    env = FakeConfigSource({"browser": "firefox"})
    github = FakeConfigSource({"api_key": "test-key"})

    specs = build_ci_pipeline(yaml, env, github)

    assert len(specs) == 3
    assert [spec.source for spec in specs] == [
        yaml,
        env,
        github,
    ]

    assert specs[0].failure_policy == FailurePolicy.REQUIRED
    assert specs[1].failure_policy == FailurePolicy.OPTIONAL
    assert specs[2].failure_policy == FailurePolicy.REQUIRED


def test_ci_pipeline_selector_without_cli_source():
    yaml = FakeConfigSource({"base_url": "https://yaml.com"})
    env = FakeConfigSource({})
    github = FakeConfigSource({"api_key": "test-key"})

    specs = select_pipeline(
        "ci",
        yaml_source=yaml,
        env_source=env,
        github_source=github,
    )

    assert len(specs) == 3
    assert [spec.source for spec in specs] == [
        yaml,
        env,
        github,
    ]


def test_ci_pipeline_skips_invalid_environment_override(monkeypatch):
    monkeypatch.setenv("PRAMAN_TIMEOUT", "invalid")

    yaml = FakeConfigSource({"base_url": "https://yaml.com"})
    env = EnvSource()
    github = FakeConfigSource({})

    specs = build_ci_pipeline(yaml, env, github)
    result = resolve_config(specs)

    assert result["base_url"] == "https://yaml.com"
    assert "timeout" not in result


def test_ci_pipeline_skips_invalid_cli_override():
    yaml = FakeConfigSource({"base_url": "https://yaml.com"})
    env = FakeConfigSource({})
    github = FakeConfigSource({})
    cli = CLISource(args=["--timeout", "invalid"])

    specs = build_ci_pipeline(yaml, env, github, cli)
    result = resolve_config(specs)

    assert result["base_url"] == "https://yaml.com"
    assert "timeout" not in result