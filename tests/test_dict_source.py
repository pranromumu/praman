
from copy import deepcopy

import pytest

from framework.config.dict_source import DictSource
from framework.contracts.config_source import ConfigSource as CanonicalConfigSource


def test_get_config_returns_original_values():
    config = {
        "browser": "firefox",
        "timeout": 30000,
    }

    source = DictSource(config)

    assert source.get_config() == config


def test_get_config_returns_a_separate_top_level_dictionary():
    config = {
        "browser": "firefox",
        "timeout": 30000,
    }

    source = DictSource(config)
    result = source.get_config()

    assert result is not config

    result["browser"] = "webkit"
    result["headless"] = True

    assert config == {
        "browser": "firefox",
        "timeout": 30000,
    }


def test_get_config_returns_independent_nested_dictionaries():
    config = {
        "browser_settings": {
            "viewport": {
                "width": 1280,
                "height": 720,
            }
        }
    }

    source = DictSource(config)
    result = source.get_config()

    result["browser_settings"]["viewport"]["width"] = 1920

    assert config["browser_settings"]["viewport"]["width"] == 1280


def test_get_config_returns_independent_nested_lists():
    config = {
        "browsers": ["chromium", "firefox"],
    }

    source = DictSource(config)
    result = source.get_config()

    result["browsers"].append("webkit")

    assert config["browsers"] == ["chromium", "firefox"]


def test_constructor_rejects_non_dictionary():
    with pytest.raises(TypeError, match="config must be a dictionary"):
        DictSource(["chromium", "firefox"])


def test_dict_source_implements_canonical_contract():
    source = DictSource({"browser": "chromium"})

    assert isinstance(source, CanonicalConfigSource)
    assert source.get_config() == {"browser": "chromium"}