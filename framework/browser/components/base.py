from playwright.sync_api import Locator


class BaseComponent:
    """Provide reusable operations within a specific UI component."""

    def __init__(self, root: Locator) -> None:
        self.root = root

    def locator(self, selector: str) -> Locator:
        """Find an element inside this component."""
        return self.root.locator(selector)

    def click(self, selector: str) -> None:
        """Click an element inside this component."""
        self.locator(selector).click()

    def fill(self, selector: str, value: str) -> None:
        """Fill an input inside this component."""
        self.locator(selector).fill(value)

    def get_text(self, selector: str) -> str:
        """Return the inner text of an element inside this component."""
        return self.locator(selector).inner_text()