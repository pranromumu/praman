from framework.browser.pages import LoginPage
from framework.browser.session import open_browser_page
from framework.config.settings import Settings


def test_login_page_submits_credentials():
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
                    <input id="password" type="password">
                    <button id="submit">Login</button>
                    <p id="message"></p>

                    <script>
                        document.getElementById("submit").addEventListener(
                            "click",
                            function () {
                                const username = document.getElementById(
                                    "username"
                                ).value;

                                const password = document.getElementById(
                                    "password"
                                ).value;

                                if (
                                    username === "testuser" &&
                                    password === "secret123"
                                ) {
                                    document.getElementById(
                                        "message"
                                    ).innerText = "Login successful";
                                } else {
                                    document.getElementById(
                                        "message"
                                    ).innerText = "Invalid credentials";
                                }
                            }
                        );
                    </script>
                </body>
            </html>
            """
        )

        login_page = LoginPage(page)

        login_page.login("testuser", "secret123")

        assert login_page.get_message() == "Login successful"


def test_login_page_rejects_invalid_credentials():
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
                    <input id="password" type="password">
                    <button id="submit">Login</button>
                    <p id="message"></p>

                    <script>
                        document.getElementById("submit").addEventListener(
                            "click",
                            function () {
                                const username = document.getElementById(
                                    "username"
                                ).value;

                                const password = document.getElementById(
                                    "password"
                                ).value;

                                if (
                                    username === "testuser" &&
                                    password === "secret123"
                                ) {
                                    document.getElementById(
                                        "message"
                                    ).innerText = "Login successful";
                                } else {
                                    document.getElementById(
                                        "message"
                                    ).innerText = "Invalid credentials";
                                }
                            }
                        );
                    </script>
                </body>
            </html>
            """
        )

        login_page = LoginPage(page)

        login_page.login("wronguser", "wrongpassword")

        assert login_page.get_message() == "Invalid credentials"