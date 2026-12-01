import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import MagicMock

import pytest
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from framework.api.client import ApiClient
from framework.api.session import open_api_session
from framework.api.validation import ApiResponseValidator

class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/health":
            body = json.dumps(
                {"status": "ok", "service": "praman"}
            ).encode("utf-8")

            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        elif self.path == "/headers":
            body = json.dumps(
                {
                    "x_client": self.headers.get("X-Client"),
                    "authorization": self.headers.get("Authorization"),
                }
            ).encode("utf-8")

            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        elif self.path == "/slow":
            time.sleep(0.5)

            body = json.dumps({"status": "slow"}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()

            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionAbortedError):
                pass

        else:
            self.send_error(404, "Not Found")

    def log_message(self, format, *args):
        pass

@pytest.fixture
def local_api_server():
    server = ThreadingHTTPServer(
        ("127.0.0.1", 0),
        HealthHandler,
    )
    thread = threading.Thread(
        target=server.serve_forever,
        daemon=True,
    )
    thread.start()

    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


@pytest.mark.parametrize(
    "base_url",
    [
        "",
        "   ",
        None,
        123,
    ],
)
def test_api_session_rejects_invalid_base_url(base_url):
    with pytest.raises(
        ValueError,
        match="base_url must be a non-empty string",
    ):
        with open_api_session(base_url):
            pass


@pytest.mark.parametrize(
    "base_url",
    [
        "not-a-url",
        "ftp://example.com",
        "http:///missing-host",
        "http://example.com:99999",
    ],
)
def test_api_session_rejects_malformed_base_url(base_url):
    with pytest.raises(
        ValueError,
        match="base_url must be an absolute HTTP or HTTPS URL with a hostname",
    ):
        with open_api_session(base_url):
            pass


@pytest.mark.parametrize(
    "base_url",
    [
        "https://exa mple.com",
        "https://exa\nmple.com",
        "https://exa\tmple.com",
        "https://exa\rmple.com",
        "https://example.com/\x7f",
        " https://example.com",
        "https://example.com ",
    ],
)
def test_api_session_rejects_whitespace_and_control_characters_in_base_url(
    base_url,
):
    with pytest.raises(
        ValueError,
        match="base_url cannot contain whitespace or control characters",
    ):
        with open_api_session(base_url):
            pass

@pytest.mark.parametrize(
    "base_url",
    [
        "http://user:password@example.com",
        "https://username@example.com",
        "https://:password@example.com",
    ],
)
def test_api_session_rejects_embedded_url_credentials(base_url):
    with pytest.raises(
        ValueError,
        match="base_url must be an absolute HTTP or HTTPS URL with a hostname",
    ):
        with open_api_session(base_url):
            pass


@pytest.mark.parametrize(
    "base_url",
    [
        "http://localhost:",
        "https://example.com:",
    ],
)
def test_api_session_rejects_explicitly_empty_port(base_url):
    with pytest.raises(
        ValueError,
        match="base_url must be an absolute HTTP or HTTPS URL with a hostname",
    ):
        with open_api_session(base_url):
            pass

@pytest.mark.parametrize(
    "timeout",
    [
        0,
        -1,
        True,
        False,
        1.5,
        "30000",
        None,
    ],
)
def test_api_session_rejects_invalid_timeout(timeout):
    with pytest.raises(
        ValueError,
        match="timeout must be an integer greater than 0",
    ):
        with open_api_session("http://127.0.0.1", timeout=timeout):
            pass


@pytest.mark.parametrize(
    "headers",
    [
        None,
        {},
        {"X-Client": "PRAMAN"},
    ],
)
def test_api_session_accepts_valid_headers(headers, monkeypatch):

    mock_api_context = MagicMock()
    mock_playwright = MagicMock()
    mock_playwright.request.new_context.return_value = mock_api_context

    mock_manager = MagicMock()
    mock_manager.__enter__.return_value = mock_playwright
    mock_manager.__exit__.return_value = False

    monkeypatch.setattr(
        "framework.api.session.sync_playwright",
        lambda: mock_manager,
    )

    with open_api_session("https://example.com", headers=headers) as api:
        assert api is mock_api_context

    mock_playwright.request.new_context.assert_called_once_with(
        base_url="https://example.com",
        timeout=30000,
        extra_http_headers=headers or {},
    )
    mock_api_context.dispose.assert_called_once_with()


def test_api_session_preserves_base_url_trailing_slash(monkeypatch):
    mock_api_context = MagicMock()
    mock_playwright = MagicMock()
    mock_playwright.request.new_context.return_value = mock_api_context

    mock_manager = MagicMock()
    mock_manager.__enter__.return_value = mock_playwright
    mock_manager.__exit__.return_value = False

    monkeypatch.setattr(
        "framework.api.session.sync_playwright",
        lambda: mock_manager,
    )

    base_url = "https://example.com/api/v1/"

    with open_api_session(base_url) as api:
        assert api is mock_api_context

    mock_playwright.request.new_context.assert_called_once_with(
        base_url=base_url,
        timeout=30000,
        extra_http_headers={},
    )

    mock_api_context.dispose.assert_called_once_with()

def test_api_session_enforces_timeout_against_slow_endpoint(
    local_api_server,
):
    with open_api_session(
        local_api_server,
        timeout=100,
    ) as api:
        with pytest.raises(PlaywrightTimeoutError):
            api.get("/slow")

def test_api_session_get_health_endpoint(local_api_server):
    with open_api_session(local_api_server) as api:
        response = api.get("/health")

        assert response.status == 200
        assert response.headers["content-type"] == "application/json"
        assert response.json() == {
            "status": "ok",
            "service": "praman",
        }


def test_api_session_handles_not_found(local_api_server):
    with open_api_session(local_api_server) as api:
        response = api.get("/missing")

        assert response.status == 404
        assert "Not Found" in response.text()


def test_pytest_fixture_provides_api_client(
    monkeypatch,
    tmp_path,
    local_api_server,
    request,
):
    config_file = tmp_path / "qa-engine.yaml"

    config_file.write_text(
        f"""
environments:
  development:
    base_url: "{local_api_server}"
    headless: true
    timeout: 5000
    api:
      headers:
        X-Client: "praman"
""".strip(),
        encoding="utf-8",
    )

    monkeypatch.setenv("PRAMAN_CONFIG_FILE", str(config_file))
    monkeypatch.setenv("PRAMAN_ENVIRONMENT", "development")

    api = request.getfixturevalue("praman_api")

    assert isinstance(api, ApiClient)
    response = api.get("/health")

    assert response.status == 200
    assert response.json() == {
        "status": "ok",
        "service": "praman",
    }

    header_response = api.get("/headers")

    assert header_response.status == 200
    assert header_response.json() == {
        "x_client": "praman",
        "authorization": None,
    }


def test_api_fixture_rejects_incomplete_configuration(
    monkeypatch,
    request,
):
    monkeypatch.setenv("PRAMAN_CONFIG_FILE", ".\\qa-engine.yaml")
    monkeypatch.delenv("PRAMAN_ENVIRONMENT", raising=False)

    with pytest.raises(
        pytest.UsageError,
        match="Set both PRAMAN_CONFIG_FILE and PRAMAN_ENVIRONMENT",
    ):
        request.getfixturevalue("praman_api")

def test_api_session_preserves_original_error_when_disposal_fails():
    mock_api_context = MagicMock()
    mock_playwright = MagicMock()

    mock_playwright.request.new_context.return_value = mock_api_context

    mock_api_context.dispose.side_effect = RuntimeError(
        "API context disposal failed"
    )

    with pytest.raises(
        AssertionError,
        match="Original API test failure",
    ) as exc_info:
        with open_api_session(
            "https://example.com",
            playwright=mock_playwright,
        ):
            raise AssertionError("Original API test failure")

    mock_api_context.dispose.assert_called_once_with()

    assert any(
        "API context disposal failed" in note
        for note in exc_info.value.__notes__
    )


def test_api_session_disposes_context_when_session_exits(monkeypatch):
    mock_api_context = MagicMock()
    mock_playwright = MagicMock()
    mock_playwright.request.new_context.return_value = mock_api_context

    monkeypatch.setattr(
        "framework.api.session.sync_playwright",
        lambda: MagicMock(
            __enter__=MagicMock(return_value=mock_playwright),
            __exit__=MagicMock(return_value=False),
        ),
    )

    with pytest.raises(RuntimeError, match="simulated test failure"):
        with open_api_session("https://example.com") as api:
            assert api is mock_api_context
            raise RuntimeError("simulated test failure")

    mock_api_context.dispose.assert_called_once_with()

def test_api_session_exits_playwright_when_context_creation_fails(
    monkeypatch,
):
    mock_playwright = MagicMock()
    mock_playwright.request.new_context.side_effect = RuntimeError(
        "context creation failed"
    )

    mock_manager = MagicMock()
    mock_manager.__enter__.return_value = mock_playwright
    mock_manager.__exit__.return_value = False

    monkeypatch.setattr(
        "framework.api.session.sync_playwright",
        lambda: mock_manager,
    )

    with pytest.raises(
        RuntimeError,
        match="context creation failed",
    ):
        with open_api_session("https://example.com"):
            pass

    mock_manager.__exit__.assert_called_once()


def test_pytest_fixture_provides_bearer_authentication(
    monkeypatch,
    tmp_path,
    local_api_server,
    request,
):
    config_file = tmp_path / "qa-engine.yaml"

    config_file.write_text(
        f"""
environments:
  development:
    base_url: "{local_api_server}"
    headless: true
    timeout: 5000
    api:
      authentication:
        type: bearer
        token_env: PRAMAN_API_TOKEN
""".strip(),
        encoding="utf-8",
    )

    monkeypatch.setenv("PRAMAN_CONFIG_FILE", str(config_file))
    monkeypatch.setenv("PRAMAN_ENVIRONMENT", "development")
    monkeypatch.setenv("PRAMAN_API_TOKEN", "test-praman-token")

    api = request.getfixturevalue("praman_api")

    response = api.get("/headers")

    assert response.status == 200
    assert response.json() == {
        "x_client": None,
        "authorization": "Bearer test-praman-token",
    }


def test_api_response_validator_accepts_real_response(local_api_server):
    with open_api_session(local_api_server) as api:
        response = api.get("/health")

        ApiResponseValidator.assert_status(response, 200)


def test_api_response_validator_rejects_real_response_mismatch(
    local_api_server,
):
    with open_api_session(local_api_server) as api:
        response = api.get("/health")

        with pytest.raises(
            AssertionError,
            match="Expected HTTP status 201, but received 200",
        ):
            ApiResponseValidator.assert_status(response, 201)

def test_api_response_validator_accepts_real_response_header(
    local_api_server,
):
    with open_api_session(local_api_server) as api:
        response = api.get("/health")

        ApiResponseValidator.assert_header(
            response,
            "Content-Type",
            "application/json",
        )

@pytest.mark.parametrize(
    "header_name",
    [
        "Bad Header",
        "X:Injected",
        "X\tInjected",
        "X\x00Injected",
    ],
)
def test_open_api_session_rejects_invalid_header_names(header_name):
    with pytest.raises(ValueError, match="header name"):
        with open_api_session(
            "https://example.com",
            headers={header_name: "value"},
        ):
            pass

def test_open_api_session_rejects_case_insensitive_duplicate_headers():
    with pytest.raises(ValueError, match="Duplicate header name"):
        with open_api_session(
            "https://example.com",
            headers={
                "Authorization": "Bearer token-one",
                "authorization": "Bearer token-two",
            },
        ):
            pass

@pytest.mark.parametrize(
    "header_value",
    [
        "value\x00injected",
        "value\x01injected",
        "value\x7finjected",
    ],
)
def test_open_api_session_rejects_control_characters_in_header_values(
    header_value,
):
    with pytest.raises(ValueError, match="control characters"):
        with open_api_session(
            "https://example.com",
            headers={"X-Test": header_value},
        ):
            pass


def test_api_session_reuses_existing_playwright_runtime():
    mock_api_context = MagicMock()
    mock_playwright = MagicMock()
    mock_playwright.request.new_context.return_value = mock_api_context

    with open_api_session(
        base_url="https://api.example.com",
        playwright=mock_playwright,
    ) as api_context:
        assert api_context is mock_api_context

    mock_playwright.request.new_context.assert_called_once()
    mock_api_context.dispose.assert_called_once()
    mock_playwright.stop.assert_not_called()
