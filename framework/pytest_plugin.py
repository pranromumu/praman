import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import pytest

from framework.api.client import ApiClient
from framework.api.authentication import build_api_headers
from framework.api.session import open_api_session
from framework.config.environment import Environment
from framework.config.settings import Settings
from framework.browser.session import (
    open_browser_context,
    open_browser_page,
)
from framework.data.environment import load_environment_test_data
from framework.reporting.evidence import EvidenceCollector
from framework.reporting.redaction import redact_sensitive_data
from playwright.sync_api import sync_playwright

_REPORT_METADATA = None


def pytest_addoption(parser):
    """Register PRAMAN command-line configuration options."""

    group = parser.getgroup("praman", "PRAMAN configuration")

    group.addoption("--base-url", dest="base_url", default=None)
    group.addoption("--browser", dest="browser", default=None)
    group.addoption("--headless", dest="headless", default=None)
    group.addoption("--timeout", dest="timeout", default=None)
    group.addoption(
        "--version-policy",
        dest="version_policy",
        default=None,
    )
    group.addoption(
        "--browser-viewport-width",
        dest="browser_viewport_width",
        default=None,
    )
    group.addoption(
        "--browser-viewport-height",
        dest="browser_viewport_height",
        default=None,
    )
    group.addoption(
        "--browser-locale",
        dest="browser_locale",
        default=None,
    )
    group.addoption(
        "--browser-timezone-id",
        dest="browser_timezone_id",
        default=None,
    )
    group.addoption(
        "--browser-ignore-https-errors",
        dest="browser_ignore_https_errors",
        default=None,
    )


def _extract_failure_message(failure_details):
    """Extract a concise failure message from structured failure details."""

    if not failure_details:
        return None

    cleaned_details = re.sub(
        r"\x1b\[[0-?]*[ -/]*[@-~]",
        "",
        failure_details,
    )

    lines = [
        line.strip()
        for line in cleaned_details.splitlines()
        if line.strip()
    ]

    if not lines:
        return None

    for line in reversed(lines):
        if not line.startswith("E "):
            continue

        message = line[2:].strip()

        if not message:
            continue

        if message.startswith(("+ ", "- ", "? ")):
            continue

        return message

    return lines[-1]


def _build_json_report(results, exit_status, metadata=None):
    """Build a structured JSON-compatible test report."""

    outcomes = [result["outcome"] for result in results]

    report = {
        "summary": {
            "total": len(results),
            "passed": outcomes.count("passed"),
            "failed": outcomes.count("failed"),
            "skipped": outcomes.count("skipped"),
        },
        "exit_status": exit_status,
        "tests": results,
    }

    if metadata is not None:
        report["metadata"] = metadata

    return report


def _load_settings(pytestconfig=None) -> Settings:
    """Load validated settings from the configured environment."""

    config_file = os.environ.get("PRAMAN_CONFIG_FILE")
    environment_name = os.environ.get("PRAMAN_ENVIRONMENT")

    if not config_file or not environment_name:
        raise pytest.UsageError(
            "Set both PRAMAN_CONFIG_FILE and PRAMAN_ENVIRONMENT "
            "to use Praman fixtures."
        )

    global _REPORT_METADATA

    try:
        environment = Environment.from_string(environment_name)

        cli_options = {
            "base_url": "--base-url",
            "browser": "--browser",
            "headless": "--headless",
            "timeout": "--timeout",
            "version_policy": "--version-policy",
            "browser_viewport_width": "--browser-viewport-width",
            "browser_viewport_height": "--browser-viewport-height",
            "browser_locale": "--browser-locale",
            "browser_timezone_id": "--browser-timezone-id",
            "browser_ignore_https_errors": (
                "--browser-ignore-https-errors"
            ),
        }

        cli_args = []

        if pytestconfig is not None:
            for option_name, argument in cli_options.items():
                value = pytestconfig.getoption(option_name)

                if value is not None:
                    cli_args.extend([argument, str(value)])

        settings = Settings.from_config_file(
            file_path=config_file,
            env=environment,
            cli_args=cli_args,
        )

        _REPORT_METADATA = {
            "browser": settings.BROWSER,
            "environment": environment.value,
        }

        return settings

    except (OSError, ValueError) as exc:
        raise pytest.UsageError(
            f"PRAMAN configuration error: {exc}"
        ) from exc


def _get_evidence_collector(request):
    """
    Get the evidence collector belonging to the current test item.

    Browser and API fixtures used by the same test share this collector.
    Different tests receive different collectors.
    """

    if request is None:
        return None

    item = getattr(request, "node", None)

    if item is None:
        return None

    collector = getattr(
        item,
        "_praman_evidence_collector",
        None,
    )

    if collector is None:
        collector = EvidenceCollector(
            max_events=100,
            max_message_length=1000,
        )
        item._praman_evidence_collector = collector

    return collector


def _record_browser_evidence(collector, event, **kwargs):
    """Record browser diagnostics without affecting browser behavior."""

    if collector is None:
        return

    try:
        collector.record(
            source="browser",
            event=event,
            **kwargs,
        )
    except Exception:
        # Diagnostics must never cause a browser test to fail.
        pass


def _attach_browser_evidence(page, collector):
    """Attach safe diagnostic listeners to a Playwright page."""

    if collector is None:
        return

    def on_console(message):
        try:
            message_type = str(message.type).lower()

            if message_type not in ("warning", "error"):
                return

            _record_browser_evidence(
                collector,
                event="console",
                message=message.text,
                error_type=message_type,
            )
        except Exception:
            pass

    def on_page_error(error):
        try:
            _record_browser_evidence(
                collector,
                event="page_error",
                message=str(error),
                error_type=type(error).__name__,
            )
        except Exception:
            pass

    def on_request_failed(request):
        try:
            failure = request.failure

            _record_browser_evidence(
                collector,
                event="request_failed",
                method=request.method,
                url=request.url,
                message=str(failure) if failure else None,
            )
        except Exception:
            pass

    def on_response(response):
        try:
            status = response.status

            if status < 400:
                return

            request = response.request

            _record_browser_evidence(
                collector,
                event="http_error",
                method=request.method,
                url=response.url,
                status=status,
            )
        except Exception:
            pass


    listeners = (
        ("console", on_console),
        ("pageerror", on_page_error),
        ("requestfailed", on_request_failed),
        ("response", on_response),
    )

    for event, handler in listeners:
        try:
            page.on(event, handler)
        except Exception:
            # One listener failure must not prevent other registrations.
            pass


def _capture_failure_screenshot(page, node_id: str) -> Path:
    """Save a full-page screenshot for a failed test."""

    import hashlib

    artifacts_dir = Path(
        os.environ.get(
            "PRAMAN_ARTIFACTS_DIR",
            "artifacts/failures",
        )
    )
    artifacts_dir.mkdir(parents=True, exist_ok=True)

    safe_node_id = re.sub(
        r"[^A-Za-z0-9_.-]+",
        "_",
        node_id,
    ).strip("._") or "failed-test"

    node_id_hash = hashlib.sha256(
        node_id.encode("utf-8")
    ).hexdigest()[:10]

    screenshot_path = (
        artifacts_dir / f"{safe_node_id}_{node_id_hash}.png"
    )
    page.screenshot(path=str(screenshot_path), full_page=True)

    return screenshot_path

@pytest.fixture
def praman_playwright():
    """Provide one shared Playwright runtime per test."""
    with sync_playwright() as playwright:
        yield playwright


@pytest.fixture
def praman_page(pytestconfig, request):
    """Provide an instrumented browser page using PRAMAN configuration."""

    settings = _load_settings(pytestconfig)
    collector = _get_evidence_collector(request)

    # Start Playwright only after configuration has been validated.
    playwright = request.getfixturevalue("praman_playwright")

    with open_browser_page(
        settings,
        playwright=playwright,
    ) as page:
        _attach_browser_evidence(page, collector)
        yield page


@pytest.fixture
def praman_authenticated_page(pytestconfig, request):
    """Provide an instrumented page using saved authentication state."""

    settings = _load_settings(pytestconfig)
    collector = _get_evidence_collector(request)

    storage_state_path = os.environ.get("PRAMAN_STORAGE_STATE")

    if not storage_state_path:
        raise pytest.UsageError(
            "Set PRAMAN_STORAGE_STATE to the path of a Playwright "
            "storage-state JSON file to use praman_authenticated_page."
        )

    state_file = Path(storage_state_path).expanduser()

    if not state_file.is_file():
        raise pytest.UsageError(
            f"PRAMAN storage-state file does not exist: {state_file}"
        )

    # Validate configuration and storage state before starting Playwright.
    playwright = request.getfixturevalue("praman_playwright")

    with open_browser_context(
        settings,
        storage_state=str(state_file),
        playwright=playwright,
    ) as context:
        page = context.new_page()
        _attach_browser_evidence(page, collector)
        yield page


@pytest.fixture
def praman_api(pytestconfig, request):
    """Provide a PRAMAN API client with per-test evidence collection."""

    settings = _load_settings(pytestconfig)
    headers = build_api_headers(settings.API)
    collector = _get_evidence_collector(request)

    # Start Playwright only after configuration and API headers are ready.
    playwright = request.getfixturevalue("praman_playwright")

    with open_api_session(
        settings.BASE_URL,
        timeout=settings.TIMEOUT,
        headers=headers,
        playwright=playwright,
    ) as context:
        yield ApiClient(
            context,
            evidence_collector=collector,
        )


@pytest.fixture
def praman_test_data():
    """
    Provide a loader for test data belonging to the selected environment.

    Uses PRAMAN_ENVIRONMENT to select the data directory.
    PRAMAN_TEST_DATA_DIR can override the default data root.
    """

    environment_name = os.environ.get("PRAMAN_ENVIRONMENT")

    if not environment_name:
        raise pytest.UsageError(
            "Set PRAMAN_ENVIRONMENT to use the "
            "praman_test_data fixture."
        )

    try:
        environment = Environment.from_string(environment_name)

    except ValueError as exc:
        raise pytest.UsageError(
            f"PRAMAN environment error: {exc}"
        ) from exc

    data_root = os.environ.get(
        "PRAMAN_TEST_DATA_DIR",
        "tests/test_data",
    )

    def load(file_name):
        return load_environment_test_data(
            file_name=file_name,
            environment=environment,
            root_directory=data_root,
        )

    return load


def _should_capture_failure_screenshot() -> bool:
    """Determine whether failure screenshot capture is enabled."""

    value = os.environ.get(
        "PRAMAN_CAPTURE_FAILURE_SCREENSHOTS",
        "true",
    ).strip().lower()

    if value == "true":
        return True

    if value == "false":
        return False

    safe_value = redact_sensitive_data(value)

    print(
        "\nPRAMAN warning: Invalid "
        "PRAMAN_CAPTURE_FAILURE_SCREENSHOTS value "
        f"'{safe_value}'. Expected 'true' or 'false'. "
        "Failure screenshot capture is disabled."
    )

    return False


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """Collect test phases, screenshots, and diagnostic evidence."""

    outcome = yield
    report = outcome.get_result()

    phase_reports = getattr(item, "_praman_phase_reports", {})
    phase_reports[report.when] = report
    item._praman_phase_reports = phase_reports

    if report.when == "call" and report.failed:
        funcargs = getattr(item, "funcargs", {}) or {}

        page = funcargs.get("praman_page")

        if page is None:
            page = funcargs.get("praman_authenticated_page")

        if page is not None:
            if not _should_capture_failure_screenshot():
                print("\nPRAMAN failure screenshot capture disabled.")
            else:
                try:
                    screenshot_path = _capture_failure_screenshot(
                        page,
                        item.nodeid,
                    )
                    item._praman_screenshot_path = redact_sensitive_data(
                        str(screenshot_path)
                    )

                    safe_screenshot_path = redact_sensitive_data(
                        str(screenshot_path)
                    )
                    print(
                        f"\nPRAMAN failure screenshot: "
                        f"{safe_screenshot_path}"
                    )

                except Exception as exc:
                    safe_error = redact_sensitive_data(str(exc))
                    print(
                        "\nPRAMAN could not capture failure screenshot: "
                        f"{safe_error}"
                    )

    if report.when != "teardown":
        return

    setup_report = phase_reports.get("setup")
    call_report = phase_reports.get("call")
    teardown_report = phase_reports.get("teardown")

    reports = [
        phase
        for phase in (setup_report, call_report, teardown_report)
        if phase is not None
    ]

    failed_reports = [
        phase for phase in reports if phase.failed
    ]

    if failed_reports:
        final_outcome = "failed"
    elif any(phase.skipped for phase in reports):
        final_outcome = "skipped"
    else:
        final_outcome = "passed"

    failure_details = "\n\n".join(
        f"{phase.when.upper()} FAILURE:\n{phase.longrepr}"
        for phase in failed_reports
    ) or None

    if failure_details is not None:
        failure_details = redact_sensitive_data(failure_details)

    failure_message = _extract_failure_message(failure_details)

    result = {
        "test_id": redact_sensitive_data(item.nodeid),
        "outcome": final_outcome,
        "duration_seconds": round(
            sum(phase.duration for phase in reports),
            3,
        ),
        "failure_details": failure_details,
        "failure_message": failure_message,
        "screenshot_path": getattr(
            item,
            "_praman_screenshot_path",
            None,
        ),
    }

    collector = getattr(
        item,
        "_praman_evidence_collector",
        None,
    )

    if collector is not None:
        try:
            evidence = collector.snapshot()

            if evidence["events"] or evidence["dropped_events"]:
                result["evidence"] = evidence
        except Exception:
            # Evidence serialization must not break test reporting.
            pass

    item.config._praman_test_results.append(result)


def pytest_sessionstart(session):
    """Initialize report collection for this test session."""

    global _REPORT_METADATA
    _REPORT_METADATA = None

    session.config._praman_test_results = []


def pytest_sessionfinish(session, exitstatus):
    """Write the JSON evidence report when the test session ends."""

    report_path = Path(
        os.environ.get(
            "PRAMAN_REPORT_PATH",
            "artifacts/praman-report.json",
        )
    )

    try:
        report_path.parent.mkdir(parents=True, exist_ok=True)

        report = _build_json_report(
            session.config._praman_test_results,
            exitstatus,
            metadata=_REPORT_METADATA,
        )

        report["generated_at"] = datetime.now(timezone.utc).isoformat()

        report_content = json.dumps(report, indent=2)

        temporary_path = None

        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=report_path.parent,
                prefix=f".{report_path.name}.",
                suffix=".tmp",
                delete=False,
            ) as temporary_file:
                temporary_path = Path(temporary_file.name)
                temporary_file.write(report_content)
                temporary_file.flush()
                os.fsync(temporary_file.fileno())

            os.replace(temporary_path, report_path)
            temporary_path = None

        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)

        safe_report_path = redact_sensitive_data(str(report_path))
        print(f"\nPRAMAN JSON report: {safe_report_path}")

    except Exception as exc:
        safe_error = redact_sensitive_data(str(exc))
        print(
            "\nPRAMAN could not write JSON report: "
            f"{safe_error}"
        )
