from playwright.sync_api import Locator, Page


class BasePage:
    """Provide reusable browser operations for PRAMAN page objects."""

    def __init__(self, page: Page) -> None:
        self.page = page

    def goto(self, url: str) -> None:
        """Navigate to the specified URL."""
        self.page.goto(url)

    def locator(self, selector: str) -> Locator:
        """Return a Playwright locator for the given selector."""
        return self.page.locator(selector)

    def click(self, selector: str) -> None:
        """Click an element identified by its selector."""
        self.locator(selector).click()

    def fill(self, selector: str, value: str) -> None:
        """Fill an input element with the specified value."""
        self.locator(selector).fill(value)

    def get_text(self, selector: str) -> str:
        """Return the visible inner text of an element."""
        return self.locator(selector).inner_text()