from playwright.sync_api import Locator

from framework.browser.components.base import BaseComponent


class SearchComponent(BaseComponent):
    """Represent a reusable search component."""

    def __init__(
        self,
        root: Locator,
        input_selector: str = "input[type='search']",
        submit_selector: str = "button[type='submit']",
    ) -> None:
        super().__init__(root)

        self.input_selector = input_selector
        self.submit_selector = submit_selector

    def search(self, query: str) -> None:
        """Enter a search query and submit it."""
        self.fill(self.input_selector, query)
        self.click(self.submit_selector)

    def get_search_value(self) -> str:
        """Return the current search input value."""
        return self.locator(self.input_selector).input_value()