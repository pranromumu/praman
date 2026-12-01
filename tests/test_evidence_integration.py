import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class EvidenceHealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.split("?", 1)[0] == "/health":
            body = json.dumps(
                {"status": "ok", "service": "praman"}
            ).encode("utf-8")

            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_error(404, "Not Found")

    def log_message(self, format, *args):
        pass


@pytest.fixture
def evidence_api_server():
    server = ThreadingHTTPServer(
        ("127.0.0.1", 0),
        EvidenceHealthHandler,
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


def test_browser_and_api_evidence_share_one_collector(
    tmp_path,
    evidence_api_server,
):
    test_project = tmp_path / "browser_api_evidence_probe"
    test_project.mkdir()

    config_file = test_project / "qa-engine.yaml"
    config_file.write_text(
        f"""
environments:
  development:
    base_url: "{evidence_api_server}"
    browser: chromium
    headless: true
    timeout: 10000
""".strip(),
        encoding="utf-8",
    )

    test_secret = "PRAMAN_BrowserEvidenceSecret_456"

    probe_file = test_project / "test_browser_api_evidence.py"
    probe_file.write_text(
        f'''
def test_browser_and_api_evidence_share_one_collector(
    praman_page,
    praman_api,
):
    def handle_route(route):
        url = route.request.url

        if "/failed-resource" in url:
            route.abort()
        elif "/server-error" in url:
            route.fulfill(
                status=500,
                content_type="text/plain",
                body="server error",
            )
        else:
            route.fulfill(
                status=200,
                content_type="text/html",
                body="<html><title>PRAMAN Diagnostics</title></html>",
            )

    praman_page.route("**/*", handle_route)
    praman_page.goto("http://local.test/")

    praman_page.evaluate("""
        async () => {{
            console.error("Diagnostic secret: {test_secret}");

            setTimeout(() => {{
                throw new Error("Page diagnostic secret: {test_secret}");
            }}, 0);

            try {{
                await fetch("/failed-resource?token={test_secret}");
            }} catch (error) {{
                // The failed request is intentional for this test.
            }}

            const response = await fetch(
                "/server-error?token={test_secret}"
            );

            if (response.status !== 500) {{
                throw new Error("Expected HTTP 500 response.");
            }}
        }}
    """)

    praman_page.wait_for_timeout(100)

    # Make a real API request through the PRAMAN API fixture.
    api_response = praman_api.get("/health")

    assert api_response.status == 200
    assert api_response.json() == {{
        "status": "ok",
        "service": "praman",
    }}
'''.strip(),
        encoding="utf-8",
    )

    report_path = test_project / "praman-report.json"

    environment = os.environ.copy()
    environment.update(
        {
            "PRAMAN_CONFIG_FILE": str(config_file),
            "PRAMAN_ENVIRONMENT": "development",
            "PRAMAN_REPORT_PATH": str(report_path),
            "PRAMAN_REDACT_VALUES": test_secret,
        }
    )

    existing_pythonpath = environment.get("PYTHONPATH")
    python_paths = [str(PROJECT_ROOT)]

    if existing_pythonpath:
        python_paths.append(existing_pythonpath)

    environment["PYTHONPATH"] = os.pathsep.join(python_paths)

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            str(probe_file),
        ],
        cwd=PROJECT_ROOT,
        env=environment,
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
    )

    assert result.returncode == 0, (
        "Browser and API evidence probe failed.\n"
        f"STDOUT:\n{result.stdout}\n"
        f"STDERR:\n{result.stderr}"
    )

    assert report_path.is_file(), (
        "JSON report was not created.\n"
        f"STDOUT:\n{result.stdout}\n"
        f"STDERR:\n{result.stderr}"
    )

    report = json.loads(report_path.read_text(encoding="utf-8"))

    assert report["summary"] == {
        "total": 1,
        "passed": 1,
        "failed": 0,
        "skipped": 0,
    }

    test_result = report["tests"][0]
    assert test_result["outcome"] == "passed"

    evidence = test_result["evidence"]
    events = evidence["events"]

    assert evidence["dropped_events"] == 0

    browser_events = [
        event
        for event in events
        if event["source"] == "browser"
    ]

    api_events = [
        event
        for event in events
        if event["source"] == "api"
    ]

    # Both evidence sources must be present in the same test report.
    assert browser_events, "No browser evidence was recorded."
    assert api_events, "No API evidence was recorded."

    event_names = {
        event["event"]
        for event in browser_events
    }

    assert {
        "console",
        "page_error",
        "request_failed",
        "http_error",
    }.issubset(event_names), (
        f"Expected all four browser event types. Found: {event_names}"
    )

    console_events = [
        event for event in browser_events
        if event["event"] == "console"
    ]

    page_error_events = [
        event for event in browser_events
        if event["event"] == "page_error"
    ]

    failed_request_events = [
        event for event in browser_events
        if event["event"] == "request_failed"
    ]

    http_error_events = [
        event for event in browser_events
        if event["event"] == "http_error"
    ]

    assert console_events
    assert page_error_events
    assert failed_request_events
    assert http_error_events

    assert any(
        "[REDACTED]" in event.get("message", "")
        for event in console_events
    )

    assert any(
        "[REDACTED]" in event.get("message", "")
        for event in page_error_events
    )

    assert any(
        event.get("url", "").endswith("/failed-resource")
        for event in failed_request_events
    )

    assert any(
        event.get("status") == 500
        and event.get("url", "").endswith("/server-error")
        for event in http_error_events
    )

    assert any(
        event.get("method") == "GET"
        and event.get("url", "").endswith("/health")
        and event.get("status") == 200
        for event in api_events
    ), f"Expected successful API GET evidence. Found: {api_events}"

    serialized_evidence = json.dumps(evidence)

    assert test_secret not in serialized_evidence
    assert f"token={test_secret}" not in serialized_evidence

    for event in events:
        assert "headers" not in event
        assert "cookies" not in event
        assert "body" not in event
