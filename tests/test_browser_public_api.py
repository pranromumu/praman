
from framework.browser import (
    BaseComponent,
    BasePage,
    LoginPage,
    SearchComponent,
    SearchPage,
    open_browser_context,
    open_browser_page,
)

from framework.browser.components.base import BaseComponent as OriginalBaseComponent
from framework.browser.components.search import SearchComponent as OriginalSearchComponent
from framework.browser.pages.base import BasePage as OriginalBasePage
from framework.browser.pages.login import LoginPage as OriginalLoginPage
from framework.browser.pages.search import SearchPage as OriginalSearchPage
from framework.browser.session import (
    open_browser_context as OriginalOpenBrowserContext,
    open_browser_page as OriginalOpenBrowserPage,
)


def test_browser_public_exports():
    assert BaseComponent is OriginalBaseComponent
    assert SearchComponent is OriginalSearchComponent

    assert BasePage is OriginalBasePage
    assert LoginPage is OriginalLoginPage
    assert SearchPage is OriginalSearchPage

    assert open_browser_context is OriginalOpenBrowserContext
    assert open_browser_page is OriginalOpenBrowserPage


def test_search_page_inherits_base_page():
    assert issubclass(SearchPage, BasePage)


def test_login_page_inherits_base_page():
    assert issubclass(LoginPage, BasePage)

def test_browser_package_defines_public_exports():
    from framework import browser

    assert browser.__all__ == [
        "BasePage",
        "LoginPage",
        "SearchPage",
        "BaseComponent",
        "SearchComponent",
        "open_browser_context",
        "open_browser_page",
    ]
