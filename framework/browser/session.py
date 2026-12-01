from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from pathlib import Path
from typing import Any

from playwright.sync_api import (
    BrowserContext,
    Page,
    Playwright,
    sync_playwright,
)

from framework.config.settings import Settings


@contextmanager
def open_browser_context(
    settings: Settings,
    storage_state: str | Path | dict[str, Any] | None = None,
    playwright: Playwright | None = None,
) -> Iterator[BrowserContext]:
    """Open a Playwright browser context using validated Praman settings."""
    settings.validate()

    playwright_manager = (
        sync_playwright()
        if playwright is None
        else nullcontext(playwright)
    )

    with playwright_manager as runtime:
        browser_type = getattr(runtime, settings.BROWSER)
        browser = browser_type.launch(headless=settings.HEADLESS)

        context: BrowserContext | None = None
        active_error: BaseException | None = None

        try:
            context = browser.new_context(
                storage_state=storage_state,
                viewport={
                    "width": settings.BROWSER_SETTINGS.VIEWPORT_WIDTH,
                    "height": settings.BROWSER_SETTINGS.VIEWPORT_HEIGHT,
                },
                locale=settings.BROWSER_SETTINGS.LOCALE,
                timezone_id=settings.BROWSER_SETTINGS.TIMEZONE_ID,
                ignore_https_errors=(
                    settings.BROWSER_SETTINGS.IGNORE_HTTPS_ERRORS
                ),
            )

            context.set_default_timeout(settings.TIMEOUT)
            yield context

        except BaseException as error:
            active_error = error
            raise

        finally:
            cleanup_errors: list[tuple[str, BaseException]] = []

            if context is not None:
                try:
                    context.close()
                except BaseException as error:
                    cleanup_errors.append(("browser context", error))

            try:
                browser.close()
            except BaseException as error:
                cleanup_errors.append(("browser", error))

            if cleanup_errors:
                if active_error is not None:
                    for resource, cleanup_error in cleanup_errors:
                        active_error.add_note(
                            f"Additionally, {resource} cleanup failed: "
                            f"{cleanup_error!r}"
                        )
                else:
                    _, primary_error = cleanup_errors[0]

                    for resource, cleanup_error in cleanup_errors[1:]:
                        primary_error.add_note(
                            f"Additionally, {resource} cleanup failed: "
                            f"{cleanup_error!r}"
                        )

                    raise primary_error


@contextmanager
def open_browser_page(
    settings: Settings,
    playwright: Playwright | None = None,
) -> Iterator[Page]:
    """Open a Playwright page using an explicitly managed browser context."""
    with open_browser_context(
        settings,
        playwright=playwright,
    ) as context:
        page = context.new_page()
        yield page
