
import framework.config.composition as composition


def test_build_config_sources_delegates_to_standard_pipeline(monkeypatch):
    expected_result = [object()]
    captured = {}

    def fake_build_standard_pipeline(**kwargs):
        captured.update(kwargs)
        return expected_result

    monkeypatch.setattr(
        composition,
        "build_standard_pipeline",
        fake_build_standard_pipeline,
    )

    cli_args = ["--browser", "firefox"]
    environment = object()

    result = composition.build_config_sources(
        file_path="qa-engine.yaml",
        env=environment,
        cli_args=cli_args,
    )

    assert result is expected_result
    assert captured == {
        "file_path": "qa-engine.yaml",
        "env": environment,
        "cli_args": cli_args,
    }


def test_build_config_sources_forwards_default_cli_args(monkeypatch):
    expected_result = [object()]
    captured = {}

    def fake_build_standard_pipeline(**kwargs):
        captured.update(kwargs)
        return expected_result

    monkeypatch.setattr(
        composition,
        "build_standard_pipeline",
        fake_build_standard_pipeline,
    )

    result = composition.build_config_sources(
        file_path="qa-engine.yaml",
        env=None,
    )

    assert result is expected_result
    assert captured == {
        "file_path": "qa-engine.yaml",
        "env": None,
        "cli_args": None,
    }