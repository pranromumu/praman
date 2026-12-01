from framework.browser.pages.search import SearchPage
from framework.browser.session import open_browser_page
from framework.config.settings import Settings


def test_search_page_uses_search_component():
    html = """
    <html>
        <body>
            <section id="site-search">
                <input type="search" id="query">

                <button
                    type="submit"
                    onclick="
                        this.parentElement.querySelector('#result').innerText =
                        'Results for: ' +
                        this.parentElement.querySelector('#query').value
                    "
                >
                    Search
                </button>

                <p id="result">Waiting for search</p>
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

        search_page = SearchPage(page)

        search_page.search("Playwright")

        assert search_page.get_search_value() == "Playwright"

        assert (
            search_page.get_search_result()
            == "Results for: Playwright"
        )