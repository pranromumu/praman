
import pytest

from framework.browser.session import open_browser_context
from framework.config.settings import Settings
from framework.config.browser_settings import BrowserSettings
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from unittest.mock import MagicMock


@pytest.fixture
def browser_settings():
    return Settings(
        BASE_URL="http://local.test",
        BROWSER="chromium",
        HEADLESS=True,
        TIMEOUT=5000,
    )


def test_browser_context_creates_multiple_pages(browser_settings):
    with open_browser_context(browser_settings) as context:
        first_page = context.new_page()
        second_page = context.new_page()

        assert first_page.context == context
        assert second_page.context == context

        first_page.set_content("<h1>First page</h1>")
        second_page.set_content("<h1>Second page</h1>")

        assert first_page.locator("h1").inner_text() == "First page"
        assert second_page.locator("h1").inner_text() == "Second page"


def test_browser_context_restores_storage_state(browser_settings):
    saved_state = {
        "cookies": [
            {
                "name": "session_id",
                "value": "test-session-123",
                "url": "http://local.test",
            }
        ],
        "origins": [],
    }

    with open_browser_context(
        browser_settings,
        storage_state=saved_state,
    ) as context:
        cookies = context.cookies("http://local.test")

        assert any(
            cookie["name"] == "session_id"
            and cookie["value"] == "test-session-123"
            for cookie in cookies
        )


def test_browser_context_closes_after_exception(browser_settings):
    with pytest.raises(RuntimeError, match="Test exception"):
        with open_browser_context(browser_settings):
            raise RuntimeError("Test exception")


def test_browser_context_saves_and_restores_storage_state(
    browser_settings,
    tmp_path,
):
    storage_state_path = tmp_path / "auth-state.json"

    # First context: create a session cookie and save the state.
    with open_browser_context(browser_settings) as context:
        context.add_cookies(
            [
                {
                    "name": "session_id",
                    "value": "saved-session-456",
                    "url": "http://local.test",
                }
            ]
        )

        context.storage_state(path=str(storage_state_path))

    assert storage_state_path.exists()

    # Second context: restore the saved state.
    with open_browser_context(
        browser_settings,
        storage_state=str(storage_state_path),
    ) as context:
        cookies = context.cookies("http://local.test")

        assert any(
            cookie["name"] == "session_id"
            and cookie["value"] == "saved-session-456"
            for cookie in cookies
        )

def test_browser_context_uses_configured_viewport(browser_settings):
    with open_browser_context(browser_settings) as context:
        page = context.new_page()

        viewport = page.evaluate(
            "() => ({ width: window.innerWidth, height: window.innerHeight })"
        )

        assert viewport["width"] == 1280
        assert viewport["height"] == 720

def test_browser_context_uses_configured_locale_and_timezone(
    browser_settings,
):
    with open_browser_context(browser_settings) as context:
        page = context.new_page()

        locale = page.evaluate("() => navigator.language")
        timezone = page.evaluate(
            "() => Intl.DateTimeFormat().resolvedOptions().timeZone"
        )

        assert locale == "en-US"
        assert timezone == "UTC"

def test_browser_context_uses_custom_browser_settings():
    settings = Settings(
        BASE_URL="http://local.test",
        BROWSER="chromium",
        HEADLESS=True,
        TIMEOUT=5000,
        BROWSER_SETTINGS=BrowserSettings(
            VIEWPORT_WIDTH=1920,
            VIEWPORT_HEIGHT=1080,
            LOCALE="en-GB",
            TIMEZONE_ID="Europe/London",
        ),
    )

    with open_browser_context(settings) as context:
        page = context.new_page()

        assert page.evaluate("() => window.innerWidth") == 1920
        assert page.evaluate("() => window.innerHeight") == 1080
        assert page.evaluate("() => navigator.language") == "en-GB"
        assert page.evaluate(
            "() => Intl.DateTimeFormat().resolvedOptions().timeZone"
        ) == "Europe/London"


def test_browser_context_accepts_ignore_https_errors_setting():
    settings = Settings(
        BASE_URL="https://local.test",
        BROWSER="chromium",
        HEADLESS=True,
        TIMEOUT=5000,
        BROWSER_SETTINGS=BrowserSettings(
            IGNORE_HTTPS_ERRORS=True,
        ),
    )

    mock_context = MagicMock()
    mock_browser = MagicMock()
    mock_playwright = MagicMock()

    mock_playwright.chromium.launch.return_value = mock_browser
    mock_browser.new_context.return_value = mock_context

    with open_browser_context(
        settings,
        playwright=mock_playwright,
    ) as context:
        assert context is mock_context

    mock_browser.new_context.assert_called_once()

    assert (
        mock_browser.new_context.call_args.kwargs["ignore_https_errors"]
        is True
    )

    mock_context.close.assert_called_once_with()
    mock_browser.close.assert_called_once_with()


def test_browser_context_uses_configured_default_timeout():
    settings = Settings(
        BASE_URL="http://local.test",
        BROWSER="chromium",
        HEADLESS=True,
        TIMEOUT=500,
    )

    with open_browser_context(settings) as context:
        page = context.new_page()

        with pytest.raises(PlaywrightTimeoutError):
            page.locator("#element-that-does-not-exist").click()


def test_browser_context_restores_local_storage(browser_settings):
    saved_state = {
        "cookies": [],
        "origins": [
            {
                "origin": "http://local.test",
                "localStorage": [
                    {
                        "name": "auth_token",
                        "value": "test-auth-token-123",
                    }
                ],
            }
        ],
    }

    with open_browser_context(
        browser_settings,
        storage_state=saved_state,
    ) as context:
        page = context.new_page()

        page.route(
            "http://local.test/**",
            lambda route: route.fulfill(
                status=200,
                content_type="text/html",
                body="<h1>Local Storage Test</h1>",
            ),
        )

        page.goto("http://local.test")

        token = page.evaluate(
            "() => localStorage.getItem('auth_token')"
        )

        assert token == "test-auth-token-123"


def test_browser_context_closes_resources_after_normal_execution(
    monkeypatch,
    browser_settings,
):
    mock_context = MagicMock()
    mock_browser = MagicMock()
    mock_playwright = MagicMock()
    mock_playwright.chromium.launch.return_value = mock_browser
    mock_browser.new_context.return_value = mock_context

    playwright_manager = MagicMock()
    playwright_manager.__enter__.return_value = mock_playwright
    playwright_manager.__exit__.return_value = False

    monkeypatch.setattr(
        "framework.browser.session.sync_playwright",
        lambda: playwright_manager,
    )

    with open_browser_context(browser_settings) as context:
        assert context is mock_context

    mock_context.close.assert_called_once_with()
    mock_browser.close.assert_called_once_with()
    playwright_manager.__exit__.assert_called_once()


def test_browser_closes_when_context_initialization_fails(
    monkeypatch,
    browser_settings,
):
    mock_browser = MagicMock()
    mock_playwright = MagicMock()
    mock_playwright.chromium.launch.return_value = mock_browser

    mock_browser.new_context.side_effect = RuntimeError(
        "context initialization failed"
    )

    playwright_manager = MagicMock()
    playwright_manager.__enter__.return_value = mock_playwright
    playwright_manager.__exit__.return_value = False

    monkeypatch.setattr(
        "framework.browser.session.sync_playwright",
        lambda: playwright_manager,
    )

    with pytest.raises(
        RuntimeError,
        match="context initialization failed",
    ):
        with open_browser_context(browser_settings):
            pass

    mock_browser.close.assert_called_once_with()
    playwright_manager.__exit__.assert_called_once()

def test_browser_context_closes_when_timeout_configuration_fails(
    monkeypatch,
    browser_settings,
):
    mock_context = MagicMock()
    mock_browser = MagicMock()
    mock_playwright = MagicMock()

    mock_playwright.chromium.launch.return_value = mock_browser
    mock_browser.new_context.return_value = mock_context

    mock_context.set_default_timeout.side_effect = RuntimeError(
        "timeout configuration failed"
    )

    playwright_manager = MagicMock()
    playwright_manager.__enter__.return_value = mock_playwright
    playwright_manager.__exit__.return_value = False

    monkeypatch.setattr(
        "framework.browser.session.sync_playwright",
        lambda: playwright_manager,
    )

    with pytest.raises(
        RuntimeError,
        match="timeout configuration failed",
    ):
        with open_browser_context(browser_settings):
            pass

    mock_context.close.assert_called_once_with()
    mock_browser.close.assert_called_once_with()


def test_browser_context_preserves_original_error_when_context_cleanup_fails(
    browser_settings,
):
    mock_context = MagicMock()
    mock_browser = MagicMock()
    mock_playwright = MagicMock()

    mock_playwright.chromium.launch.return_value = mock_browser
    mock_browser.new_context.return_value = mock_context

    mock_context.close.side_effect = RuntimeError(
        "Context cleanup failed"
    )

    with pytest.raises(
        AssertionError,
        match="Original test failure",
    ) as exc_info:
        with open_browser_context(
            browser_settings,
            playwright=mock_playwright,
        ):
            raise AssertionError("Original test failure")

    mock_context.close.assert_called_once_with()
    mock_browser.close.assert_called_once_with()

    assert any(
        "Context cleanup failed" in note
        for note in exc_info.value.__notes__
    )

def test_browser_context_preserves_original_error_when_both_cleanups_fail(
    browser_settings,
):
    mock_context = MagicMock()
    mock_browser = MagicMock()
    mock_playwright = MagicMock()

    mock_playwright.chromium.launch.return_value = mock_browser
    mock_browser.new_context.return_value = mock_context

    mock_context.close.side_effect = RuntimeError(
        "Context cleanup failed"
    )
    mock_browser.close.side_effect = RuntimeError(
        "Browser cleanup failed"
    )

    with pytest.raises(
        AssertionError,
        match="Original test failure",
    ) as exc_info:
        with open_browser_context(
            browser_settings,
            playwright=mock_playwright,
        ):
            raise AssertionError("Original test failure")

    mock_context.close.assert_called_once_with()
    mock_browser.close.assert_called_once_with()

    notes = exc_info.value.__notes__

    assert any("Context cleanup failed" in note for note in notes)
    assert any("Browser cleanup failed" in note for note in notes)


def test_browser_context_reports_both_cleanup_failures(
    browser_settings,
):
    mock_context = MagicMock()
    mock_browser = MagicMock()
    mock_playwright = MagicMock()

    mock_playwright.chromium.launch.return_value = mock_browser
    mock_browser.new_context.return_value = mock_context

    mock_context.close.side_effect = RuntimeError(
        "Context cleanup failed"
    )
    mock_browser.close.side_effect = RuntimeError(
        "Browser cleanup failed"
    )

    with pytest.raises(
        RuntimeError,
        match="Context cleanup failed",
    ) as exc_info:
        with open_browser_context(
            browser_settings,
            playwright=mock_playwright,
        ):
            pass

    mock_context.close.assert_called_once_with()
    mock_browser.close.assert_called_once_with()

    assert any(
        "Browser cleanup failed" in note
        for note in exc_info.value.__notes__
    )


def test_browser_context_does_not_close_supplied_playwright_runtime(
    monkeypatch,
    browser_settings,
):
    mock_context = MagicMock()
    mock_browser = MagicMock()
    mock_playwright = MagicMock()

    mock_playwright.chromium.launch.return_value = mock_browser
    mock_browser.new_context.return_value = mock_context

    def unexpected_sync_playwright():
        raise AssertionError(
            "A supplied Playwright runtime must not start another runtime."
        )

    monkeypatch.setattr(
        "framework.browser.session.sync_playwright",
        unexpected_sync_playwright,
    )

    with open_browser_context(
        browser_settings,
        playwright=mock_playwright,
    ) as context:
        assert context is mock_context

    mock_context.close.assert_called_once_with()
    mock_browser.close.assert_called_once_with()

    # The supplied runtime belongs to its caller, not this context manager.
    mock_playwright.stop.assert_not_called()
    mock_playwright.__exit__.assert_not_called()
