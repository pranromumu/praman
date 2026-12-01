from framework.config.pipeline_registry import PIPELINE_REGISTRY
from framework.config.pipeline_builder import (
    build_standard_pipeline,
    build_test_pipeline,
    build_ci_pipeline,
)
from framework.config.pipeline_selector import select_pipeline


def test_standard_pipeline_is_registered():
    assert PIPELINE_REGISTRY["standard"] is build_standard_pipeline


def test_test_pipeline_is_registered():
    assert PIPELINE_REGISTRY["test"] is build_test_pipeline


def test_ci_pipeline_is_registered():
    assert PIPELINE_REGISTRY["ci"] is build_ci_pipeline


def test_selector_uses_registry(monkeypatch):
    mock_called = {"called": False}

    def mock_builder(**kwargs):
        mock_called["called"] = True
        return []

    monkeypatch.setitem(PIPELINE_REGISTRY, "mocked_pipeline", mock_builder)

    result = select_pipeline("mocked_pipeline")

    assert mock_called["called"] is True
    assert result == []
