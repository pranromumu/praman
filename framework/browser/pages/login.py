from playwright.sync_api import Page

from framework.browser.pages.base import BasePage


class LoginPage(BasePage):
    """Represent a login page and its common interactions."""

    USERNAME_SELECTOR = "#username"
    PASSWORD_SELECTOR = "#password"
    SUBMIT_SELECTOR = "#submit"
    MESSAGE_SELECTOR = "#message"

    def __init__(self, page: Page) -> None:
        super().__init__(page)

    def login(self, username: str, password: str) -> None:
        """Enter credentials and submit the login form."""
        self.fill(self.USERNAME_SELECTOR, username)
        self.fill(self.PASSWORD_SELECTOR, password)
        self.click(self.SUBMIT_SELECTOR)

    def get_message(self) -> str:
        """Return the message displayed by the login page."""
        return self.get_text(self.MESSAGE_SELECTOR)