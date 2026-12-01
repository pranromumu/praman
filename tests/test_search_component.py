from framework.browser.components import SearchComponent
from framework.browser.session import open_browser_page
from framework.config.settings import Settings


def test_search_component():
    html = """
    <html>
        <body>
            <section id="site-search">
                <input type="search" id="query">

                <button
                    type="submit"
                    onclick="
                        this.parentElement.querySelector('#result').innerText =
                        'Search submitted: ' +
                        this.parentElement.querySelector('#query').value
                    "
                >
                    Search
                </button>

                <p id="result">Waiting for search</p>
            </section>

            <section id="other-search">
                <input type="search" id="other-query">
            </section>
        </body>
    </html>
    """

    settings = Settings(
        BASE_URL="http://local.test",
        BROWSER="chromium",
        HEADLESS=True,
        TIMEOUT=5000,
    )

    with open_browser_page(settings) as page:
        page.set_content(html)

        search = SearchComponent(
            page.locator("#site-search")
        )

        search.search("Playwright")

        assert search.get_search_value() == "Playwright"

        assert (
            search.get_text("#result")
            == "Search submitted: Playwright"
        )

        assert (
            page.locator("#other-query").input_value()
            == ""
        )


def test_search_component_supports_custom_selectors():
    html = """
    <html>
        <body>
            <section id="custom-search">
                <input id="custom-query">

                <button
                    id="custom-submit"
                    onclick="
                        document.querySelector('#custom-result').innerText =
                        'Custom search: ' +
                        document.querySelector('#custom-query').value
                    "
                >
                    Go
                </button>

                <p id="custom-result">Waiting</p>
            </section>
        </body>
    </html>
    """

    settings = Settings(
        BASE_URL="http://local.test",
        BROWSER="chromium",
        HEADLESS=True,
        TIMEOUT=5000,
    )

    with open_browser_page(settings) as page:
        page.set_content(html)

        search = SearchComponent(
            root=page.locator("#custom-search"),
            input_selector="#custom-query",
            submit_selector="#custom-submit",
        )

        search.search("PRAMAN")

        assert search.get_search_value() == "PRAMAN"
        assert search.get_text("#custom-result") == "Custom search: PRAMAN"