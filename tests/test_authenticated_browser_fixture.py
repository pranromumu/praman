import json

import pytest
from playwright.sync_api import Error as PlaywrightError

@pytest.fixture
def authenticated_praman_config(monkeypatch, tmp_path):
    config_file = tmp_path / "qa-engine.local-test.yaml"

    config_file.write_text(
        """
environments:
  development:
    base_url: "http://local.test"
    browser: "chromium"
    headless: true
    timeout: 5000
""".strip(),
        encoding="utf-8",
    )

    storage_state_file = tmp_path / "storage-state.json"

    storage_state_file.write_text(
        json.dumps(
            {
                "cookies": [
                    {
                        "name": "session_id",
                        "value": "authenticated-test-session",
                        "url": "http://local.test",
                    }
                ],
                "origins": [],
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setenv("PRAMAN_CONFIG_FILE", str(config_file))
    monkeypatch.setenv("PRAMAN_ENVIRONMENT", "development")
    monkeypatch.setenv(
        "PRAMAN_STORAGE_STATE",
        str(storage_state_file),
    )

    return storage_state_file


def test_authenticated_fixture_restores_browser_state(
    authenticated_praman_config,
    praman_authenticated_page,
):
    cookies = praman_authenticated_page.context.cookies(
        "http://local.test"
    )

    assert any(
        cookie["name"] == "session_id"
        and cookie["value"] == "authenticated-test-session"
        for cookie in cookies
    )


def test_authenticated_fixture_provides_working_page(
    authenticated_praman_config,
    praman_authenticated_page,
):
    praman_authenticated_page.set_content(
        "<title>Authenticated Page</title><h1>Session Ready</h1>"
    )

    assert praman_authenticated_page.title() == "Authenticated Page"
    assert (
        praman_authenticated_page.locator("h1").inner_text()
        == "Session Ready"
    )


def test_authenticated_fixture_requires_storage_state(
    monkeypatch,
    request,
    authenticated_praman_config,
):
    monkeypatch.delenv("PRAMAN_STORAGE_STATE", raising=False)

    with pytest.raises(
        pytest.UsageError,
        match="Set PRAMAN_STORAGE_STATE",
    ):
        request.getfixturevalue("praman_authenticated_page")


def test_authenticated_fixture_rejects_missing_storage_state(
    monkeypatch,
    request,
    authenticated_praman_config,
    tmp_path,
):
    missing_file = tmp_path / "missing-state.json"

    monkeypatch.setenv(
        "PRAMAN_STORAGE_STATE",
        str(missing_file),
    )

    with pytest.raises(
        pytest.UsageError,
        match="storage-state file does not exist",
    ):
        request.getfixturevalue("praman_authenticated_page")


def test_authenticated_fixture_rejects_malformed_storage_state(
    monkeypatch,
    request,
    authenticated_praman_config,
    tmp_path,
):
    malformed_file = tmp_path / "malformed-state.json"
    malformed_file.write_text(
        '{"cookies": [invalid JSON}',
        encoding="utf-8",
    )

    monkeypatch.setenv(
        "PRAMAN_STORAGE_STATE",
        str(malformed_file),
    )
    with pytest.raises(
        (json.JSONDecodeError, PlaywrightError)
    ):

        request.getfixturevalue("praman_authenticated_page")