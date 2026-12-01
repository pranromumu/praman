from framework.config.resolver import resolve_config
from framework.config.source_spec import SourceSpec
from framework.config.failure_policy import FailurePolicy


class FakeConfigSource:
    def __init__(self, config):
        self._config = config

    def get_config(self):
        return self._config


def test_empty_browser_settings_do_not_erase_previous_settings():
    yaml = FakeConfigSource({
        "browser_settings": {
            "viewport": {
                "width": 1920,
                "height": 1080,
            },
            "locale": "en-US",
        }
    })

    environment = FakeConfigSource({
        "browser_settings": {},
    })

    result = resolve_config([
        SourceSpec(yaml, FailurePolicy.REQUIRED),
        SourceSpec(environment, FailurePolicy.REQUIRED),
    ])

    assert result["browser_settings"] == {
        "viewport": {
            "width": 1920,
            "height": 1080,
        },
        "locale": "en-US",
    }