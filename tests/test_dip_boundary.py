
from framework.config.fake_source import AnotherFakeSource, FakeConfigSource
from framework.config.failure_policy import FailurePolicy
from framework.config.resolver import resolve_config
from framework.config.source_spec import SourceSpec


def test_resolver_combines_injected_implementations_and_applies_precedence():
    source_a = FakeConfigSource({
        "base_url": "https://example.com",
        "browser": "firefox",
    })

    source_b = AnotherFakeSource({
        "browser": "chromium",
    })

    specs = [
        SourceSpec(
            source=source_a,
            failure_policy=FailurePolicy.REQUIRED,
        ),
        SourceSpec(
            source=source_b,
            failure_policy=FailurePolicy.REQUIRED,
        ),
    ]

    result = resolve_config(specs)

    assert result["base_url"] == "https://example.com"
    assert result["browser"] == "chromium"