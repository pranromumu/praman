from playwright.sync_api import Page

from framework.browser.components import SearchComponent
from framework.browser.pages.base import BasePage


class SearchPage(BasePage):
    """Represent a page containing a reusable search component."""

    SEARCH_CONTAINER = "#site-search"

    def __init__(self, page: Page) -> None:
        super().__init__(page)

        self.search_component = SearchComponent(
            self.locator(self.SEARCH_CONTAINER)
        )

    def search(self, query: str) -> None:
        """Search using the page's search component."""
        self.search_component.search(query)

    def get_search_value(self) -> str:
        """Return the current search query."""
        return self.search_component.get_search_value()

    def get_search_result(self) -> str:
        """Return the search result displayed on the page."""
        return self.search_component.get_text("#result")