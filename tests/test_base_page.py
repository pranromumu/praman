from framework.browser.pages.base import BasePage
from framework.browser.session import open_browser_page
from framework.config.settings import Settings


def test_base_page_navigation_and_text():
    settings = Settings(
        BASE_URL="http://local.test",
        HEADLESS=True,
        TIMEOUT=5000,
    )

    with open_browser_page(settings) as page:
        page.set_content(
            """
            <html>
                <head>
                    <title>PRAMAN BasePage Test</title>
                </head>
                <body>
                    <h1>Welcome to PRAMAN</h1>
                </body>
            </html>
            """
        )

        base_page = BasePage(page)

        assert base_page.page is page
        assert base_page.page.title() == "PRAMAN BasePage Test"
        assert base_page.get_text("h1") == "Welcome to PRAMAN"


def test_base_page_fill_and_click():
    settings = Settings(
        BASE_URL="http://local.test",
        HEADLESS=True,
        TIMEOUT=5000,
    )

    with open_browser_page(settings) as page:
        page.set_content(
            """
            <html>
                <body>
                    <input id="username" type="text">
                    <button id="submit">Submit</button>
                    <p id="result"></p>

                    <script>
                        document.getElementById("submit").addEventListener(
                            "click",
                            function () {
                                const username = document.getElementById(
                                    "username"
                                ).value;

                                document.getElementById(
                                    "result"
                                ).innerText = "Hello " + username;
                            }
                        );
                    </script>
                </body>
            </html>
            """
        )

        base_page = BasePage(page)

        base_page.fill("#username", "Kabir")
        base_page.click("#submit")

        assert base_page.get_text("#result") == "Hello Kabir"


def test_base_page_goto_navigates_to_url():
    settings = Settings(
        BASE_URL="http://local.test",
        HEADLESS=True,
        TIMEOUT=5000,
    )

    with open_browser_page(settings) as page:
        base_page = BasePage(page)

        base_page.goto("data:text/html,<h1>Navigation Successful</h1>")

        assert base_page.get_text("h1") == "Navigation Successful"