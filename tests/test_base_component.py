from framework.browser.components.base import BaseComponent
from framework.browser.session import open_browser_page
from framework.config.settings import Settings


def test_base_component_operations():
    html = """
    <html>
        <body>
            <section id="profile">
                <input id="name" value="">
                <button id="save"
                    onclick="
                        document.querySelector('#result').innerText =
                        'Saved: ' + document.querySelector('#name').value
                    ">
                    Save
                </button>
                <p id="result">Not saved</p>
            </section>

            <section id="other">
                <input id="name" value="Outside component">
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

        profile = BaseComponent(page.locator("#profile"))

        profile.fill("#name", "Praman")
        profile.click("#save")

        assert profile.get_text("#result") == "Saved: Praman"
        assert page.locator("#profile #name").input_value() == "Praman"
        assert page.locator("#other #name").input_value() == "Outside component"