import json
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from framework import pytest_plugin


def test_sessionstart_resets_metadata_and_previous_results(monkeypatch):
    previous_results = [
        {"test_id": "previous_test", "outcome": "failed"}
    ]
    session = SimpleNamespace(
        config=SimpleNamespace(
            _praman_test_results=previous_results
        )
    )

    monkeypatch.setattr(
        pytest_plugin,
        "_REPORT_METADATA",
        {"browser": "chromium", "environment": "development"},
    )

    pytest_plugin.pytest_sessionstart(session)

    assert pytest_plugin._REPORT_METADATA is None
    assert session.config._praman_test_results == []
    assert session.config._praman_test_results is not previous_results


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


def test_praman_page_requires_both_environment_variables(monkeypatch):
    monkeypatch.delenv("PRAMAN_CONFIG_FILE", raising=False)
    monkeypatch.delenv("PRAMAN_ENVIRONMENT", raising=False)

    with pytest.raises(
        pytest.UsageError,
        match="Set both PRAMAN_CONFIG_FILE and PRAMAN_ENVIRONMENT",
    ):
        next(pytest_plugin.praman_page.__wrapped__(None, None))


def test_praman_page_reports_missing_config_file_as_usage_error(
    monkeypatch, tmp_path
    ):
    monkeypatch.setenv("PRAMAN_CONFIG_FILE", str(tmp_path / "missing.yaml"))
    monkeypatch.setenv("PRAMAN_ENVIRONMENT", "development")

    with pytest.raises(
        pytest.UsageError,
        match="PRAMAN configuration error:.*Praman configuration file not found",
    ):
        next(pytest_plugin.praman_page.__wrapped__(None, None))


def test_praman_page_reports_unsupported_environment_as_usage_error(
    monkeypatch, tmp_path
    ):
    config_file = tmp_path / "qa-engine.yaml"
    config_file.write_text(
        "environments:\n  development:\n    base_url: 'http://127.0.0.1'\n"
        "    browser: chromium\n    headless: true\n    timeout: 5000\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("PRAMAN_CONFIG_FILE", str(config_file))
    monkeypatch.setenv("PRAMAN_ENVIRONMENT", "unknown")

    with pytest.raises(
        pytest.UsageError,
        match="PRAMAN configuration error:.*Unsupported environment",
    ):
        next(pytest_plugin.praman_page.__wrapped__(None, None))


def test_load_settings_applies_pytest_cli_overrides(
    monkeypatch,
    tmp_path,
    ):
    config_file = tmp_path / "qa-engine.yaml"

    config_file.write_text(
        """
environments:
  development:
    base_url: "http://127.0.0.1"
    browser: chromium
    headless: true
    timeout: 5000
    browser_settings:
      viewport:
        width: 1024
        height: 768
      locale: fr-FR
      timezone_id: Europe/Paris
      ignore_https_errors: false
    """,
        encoding="utf-8",
    )

    monkeypatch.setenv(
        "PRAMAN_CONFIG_FILE",
        str(config_file),
    )
    monkeypatch.setenv(
        "PRAMAN_ENVIRONMENT",
        "development",
    )

    # Environment variables override YAML.
    monkeypatch.setenv("PRAMAN_BROWSER", "webkit")
    monkeypatch.setenv(
        "PRAMAN_BROWSER_VIEWPORT_WIDTH",
        "1366",
    )

    # Simulate values already parsed by Pytest.
    cli_options = {
        "base_url": None,
        "browser": "firefox",
        "headless": None,
        "timeout": None,
        "version_policy": None,
        "browser_viewport_width": "1920",
        "browser_viewport_height": None,
        "browser_locale": "en-GB",
        "browser_timezone_id": "Asia/Tokyo",
        "browser_ignore_https_errors": "true",
    }

    pytestconfig = SimpleNamespace(
        getoption=lambda name: cli_options[name]
    )

    settings = pytest_plugin._load_settings(pytestconfig)
    assert pytest_plugin._REPORT_METADATA == {
        "browser": "firefox",
        "environment": "development",
    }

    # CLI overrides environment variables and YAML.
    assert settings.BROWSER == "firefox"
    assert settings.BROWSER_SETTINGS.VIEWPORT_WIDTH == 1920

    # Unchanged YAML values are preserved.
    assert settings.BROWSER_SETTINGS.VIEWPORT_HEIGHT == 768

    # CLI browser settings override YAML.
    assert settings.BROWSER_SETTINGS.LOCALE == "en-GB"
    assert settings.BROWSER_SETTINGS.TIMEZONE_ID == "Asia/Tokyo"
    assert settings.BROWSER_SETTINGS.IGNORE_HTTPS_ERRORS is True

    # Other configuration remains intact.
    assert settings.BASE_URL == "http://127.0.0.1"
    assert settings.TIMEOUT == 5000
    assert settings.HEADLESS is True


def test_capture_failure_screenshot_uses_configured_directory(
    monkeypatch, tmp_path
    ):
    import hashlib
    from unittest.mock import Mock

    artifacts_dir = tmp_path / "custom-artifacts"
    monkeypatch.setenv(
        "PRAMAN_ARTIFACTS_DIR",
        str(artifacts_dir),
    )

    node_id = "tests/test_checkout.py::test payment fails"
    expected_hash = hashlib.sha256(
        node_id.encode("utf-8")
    ).hexdigest()[:10]

    page = Mock()

    screenshot_path = pytest_plugin._capture_failure_screenshot(
        page,
        node_id,
    )

    assert screenshot_path == (
        artifacts_dir
        / f"tests_test_checkout.py_test_payment_fails_{expected_hash}.png"
    )
    assert screenshot_path.parent == artifacts_dir

    page.screenshot.assert_called_once_with(
        path=str(screenshot_path),
        full_page=True,
    )

def test_build_json_report_counts_test_outcomes():
    results = [
        {"outcome": "passed"},
        {"outcome": "passed"},
        {"outcome": "failed"},
        {"outcome": "skipped"},
    ]

    report = pytest_plugin._build_json_report(results, exit_status=1)

    assert report["summary"] == {
        "total": 4,
        "passed": 2,
        "failed": 1,
        "skipped": 1,
    }
    assert report["exit_status"] == 1
    assert report["tests"] == results


def test_build_json_report_handles_empty_results():
    report = pytest_plugin._build_json_report([], exit_status=0)

    assert report["summary"] == {
        "total": 0,
        "passed": 0,
        "failed": 0,
        "skipped": 0,
    }
    assert report["exit_status"] == 0
    assert report["tests"] == []

def test_build_json_report_includes_metadata_when_provided():
    metadata = {
        "browser": "chromium",
        "environment": "development",
    }

    report = pytest_plugin._build_json_report(
        [],
        exit_status=0,
        metadata=metadata,
    )

    assert report["metadata"] == metadata


def test_build_json_report_omits_metadata_when_not_provided():
    report = pytest_plugin._build_json_report(
        [],
        exit_status=0,
    )

    assert "metadata" not in report


def test_write_json_report_handles_empty_session(
    monkeypatch, tmp_path
    ):
    import json
    from types import SimpleNamespace

    report_path = tmp_path / "reports" / "praman-report.json"
    monkeypatch.setenv("PRAMAN_REPORT_PATH", str(report_path))

    session = SimpleNamespace(
        config=SimpleNamespace(_praman_test_results=[])
    )

    pytest_plugin.pytest_sessionfinish(session, exitstatus=5)

    saved_report = json.loads(
        report_path.read_text(encoding="utf-8")
    )

    assert saved_report["summary"] == {
        "total": 0,
        "passed": 0,
        "failed": 0,
        "skipped": 0,
    }
    assert saved_report["tests"] == []
    assert saved_report["exit_status"] == 5
    assert saved_report["generated_at"].endswith("+00:00")

def test_write_json_report_creates_report_file(
    monkeypatch, tmp_path
    ):
    import json
    from types import SimpleNamespace

    report_path = tmp_path / "reports" / "praman-report.json"
    monkeypatch.setenv("PRAMAN_REPORT_PATH", str(report_path))

    session = SimpleNamespace(
        config=SimpleNamespace(
            _praman_test_results=[
                {
                    "test_id": "test_example",
                    "outcome": "passed",
                    "duration_seconds": 0.1,
                    "failure_details": None,
                    "screenshot_path": None,
                }
            ]
        )
    )

    pytest_plugin.pytest_sessionfinish(session, exitstatus=0)

    saved_report = json.loads(
        report_path.read_text(encoding="utf-8")
    )

    assert saved_report["summary"]["total"] == 1
    assert saved_report["summary"]["passed"] == 1
    assert saved_report["exit_status"] == 0
    assert saved_report["tests"][0]["test_id"] == "test_example"
    assert saved_report["generated_at"].endswith("+00:00")


def test_write_json_report_handles_write_error(
    monkeypatch, tmp_path, capsys
    ):
    from pathlib import Path
    from types import SimpleNamespace

    report_path = tmp_path / "praman-report.json"
    monkeypatch.setenv("PRAMAN_REPORT_PATH", str(report_path))

    def fail_replace(*args, **kwargs):
        raise OSError("Permission denied")

    monkeypatch.setattr(pytest_plugin.os, "replace", fail_replace)

    existing_results = [
        {
            "test_id": "test_checkout",
            "outcome": "failed",
            "duration_seconds": 0.25,
            "failure_details": "AssertionError: incorrect total",
            "failure_message": "incorrect total",
            "screenshot_path": None,
        }
    ]
    session = SimpleNamespace(
        config=SimpleNamespace(
            _praman_test_results=existing_results
        )
    )

    pytest_plugin.pytest_sessionfinish(session, exitstatus=1)

    captured = capsys.readouterr()
    assert "PRAMAN could not write JSON report" in captured.out
    assert "Permission denied" in captured.out
    assert session.config._praman_test_results == existing_results
    assert not report_path.exists()

def test_write_json_report_preserves_existing_report_on_replace_error(
    monkeypatch, tmp_path, capsys
):
    from types import SimpleNamespace

    report_path = tmp_path / "praman-report.json"
    original_content = '{"existing": "valid report"}'
    report_path.write_text(original_content, encoding="utf-8")

    monkeypatch.setenv("PRAMAN_REPORT_PATH", str(report_path))

    def fail_replace(*args, **kwargs):
        raise OSError("Replacement failed")

    monkeypatch.setattr(pytest_plugin.os, "replace", fail_replace)

    session = SimpleNamespace(
        config=SimpleNamespace(_praman_test_results=[])
    )

    pytest_plugin.pytest_sessionfinish(session, exitstatus=0)

    captured = capsys.readouterr()

    assert "PRAMAN could not write JSON report" in captured.out
    assert "Replacement failed" in captured.out
    assert report_path.read_text(encoding="utf-8") == original_content
    assert list(tmp_path.glob(".praman-report.json.*.tmp")) == []

def test_write_json_report_handles_serialization_error(
    monkeypatch, tmp_path, capsys
):
    from types import SimpleNamespace

    report_path = tmp_path / "praman-report.json"
    original_content = '{"existing": "valid report"}'
    report_path.write_text(original_content, encoding="utf-8")

    monkeypatch.setenv("PRAMAN_REPORT_PATH", str(report_path))

    def fail_serialization(*args, **kwargs):
        raise TypeError("Serialization failed")

    monkeypatch.setattr(
        pytest_plugin.json,
        "dumps",
        fail_serialization,
    )

    session = SimpleNamespace(
        config=SimpleNamespace(_praman_test_results=[])
    )

    pytest_plugin.pytest_sessionfinish(session, exitstatus=0)

    captured = capsys.readouterr()

    assert "PRAMAN could not write JSON report" in captured.out
    assert "Serialization failed" in captured.out
    assert report_path.read_text(encoding="utf-8") == original_content
    assert list(tmp_path.glob(".praman-report.json.*.tmp")) == []

from types import SimpleNamespace
from unittest.mock import Mock



def test_failure_screenshot_capture_can_be_disabled(
    monkeypatch, capsys
    ):
    from types import SimpleNamespace
    from unittest.mock import Mock

    monkeypatch.setenv(
        "PRAMAN_CAPTURE_FAILURE_SCREENSHOTS",
        "false",
    )

    page = Mock()

    item = SimpleNamespace(
        funcargs={"praman_page": page},
        nodeid="tests/test_checkout.py::test_checkout",
        _praman_phase_reports={},
    )

    report = SimpleNamespace(
        when="call",
        failed=True,
        longrepr="AssertionError: checkout failed",
    )

    hook = pytest_plugin.pytest_runtest_makereport(
        item,
        SimpleNamespace(),
    )

    next(hook)

    try:
        hook.send(SimpleNamespace(get_result=lambda: report))
    except StopIteration:
        pass

    page.screenshot.assert_not_called()

    assert not hasattr(item, "_praman_screenshot_path")

    captured = capsys.readouterr()
    assert "PRAMAN failure screenshot capture disabled." in captured.out


def test_invalid_screenshot_setting_disables_capture_without_raising(
    monkeypatch,
    capsys,
):
    monkeypatch.setenv(
        "PRAMAN_CAPTURE_FAILURE_SCREENSHOTS",
        "maybe",
    )

    page = Mock()

    item = SimpleNamespace(
        funcargs={"praman_page": page},
        nodeid="tests/test_checkout.py::test_checkout",
        _praman_phase_reports={},
    )

    report = SimpleNamespace(
        when="call",
        failed=True,
        longrepr="AssertionError: checkout failed",
        duration=0.1,
    )

    outcome = SimpleNamespace(get_result=lambda: report)

    hook = pytest_plugin.pytest_runtest_makereport(
        item,
        SimpleNamespace(),
    )

    next(hook)

    with pytest.raises(StopIteration):
        hook.send(outcome)

    page.screenshot.assert_not_called()
    assert not hasattr(item, "_praman_screenshot_path")

    captured = capsys.readouterr()

    assert "PRAMAN warning:" in captured.out
    assert "PRAMAN_CAPTURE_FAILURE_SCREENSHOTS" in captured.out
    assert "Expected 'true' or 'false'." in captured.out
    assert "Failure screenshot capture is disabled." in captured.out
    assert report.failed is True


def test_invalid_screenshot_setting_is_case_and_whitespace_normalized(
    monkeypatch,
):
    monkeypatch.setenv(
        "PRAMAN_CAPTURE_FAILURE_SCREENSHOTS",
        "  FALSE  ",
    )

    assert pytest_plugin._should_capture_failure_screenshot() is False


def test_failure_screenshot_capture_can_be_enabled(
    monkeypatch, capsys
    ):
    monkeypatch.setenv(
        "PRAMAN_CAPTURE_FAILURE_SCREENSHOTS",
        "true",
    )

    screenshot_path = "artifacts/failures/checkout.png"
    page = Mock()
    capture_mock = Mock(return_value=screenshot_path)

    item = SimpleNamespace(
        funcargs={"praman_page": page},
        nodeid="tests/test_checkout.py::test_checkout",
        _praman_phase_reports={},
    )

    monkeypatch.setattr(
        pytest_plugin,
        "_capture_failure_screenshot",
        capture_mock,
    )

    report = SimpleNamespace(
        when="call",
        failed=True,
        longrepr="AssertionError: checkout failed",
    )

    hook = pytest_plugin.pytest_runtest_makereport(
        item,
        SimpleNamespace(),
    )

    next(hook)

    try:
        hook.send(SimpleNamespace(get_result=lambda: report))
    except StopIteration:
        pass

    capture_mock.assert_called_once_with(page, item.nodeid)

    assert item._praman_screenshot_path == screenshot_path

    captured = capsys.readouterr()
    assert "PRAMAN failure screenshot:" in captured.out



def test_successful_failure_screenshot_path_is_recorded_in_json_results(
    monkeypatch, tmp_path
    ):
    screenshot_path = tmp_path / "checkout-failure.png"
    page = Mock()

    item = SimpleNamespace(
        funcargs={"praman_page": page},
        nodeid="tests/test_checkout.py::test_checkout",
        _praman_phase_reports={},
        config=SimpleNamespace(_praman_test_results=[]),
    )

    monkeypatch.setattr(
        pytest_plugin,
        "_capture_failure_screenshot",
        Mock(return_value=screenshot_path),
    )

    call_report = SimpleNamespace(
        when="call",
        failed=True,
        longrepr="Checkout total was incorrect",
        duration=0.1,
        skipped=False,
    )

    call_hook = pytest_plugin.pytest_runtest_makereport(
        item, SimpleNamespace()
    )
    next(call_hook)

    with pytest.raises(StopIteration):
        call_hook.send(
            SimpleNamespace(get_result=lambda: call_report)
        )

    assert item._praman_screenshot_path == str(screenshot_path)

    teardown_report = SimpleNamespace(
        when="teardown",
        failed=False,
        longrepr=None,
        duration=0.02,
        skipped=False,
    )

    teardown_hook = pytest_plugin.pytest_runtest_makereport(
        item, SimpleNamespace()
    )
    next(teardown_hook)

    with pytest.raises(StopIteration):
        teardown_hook.send(
            SimpleNamespace(get_result=lambda: teardown_report)
        )

    results = item.config._praman_test_results

    assert len(results) == 1
    assert results[0]["outcome"] == "failed"
    assert results[0]["screenshot_path"] == str(screenshot_path)
    assert results[0]["failure_message"] is not None


def test_screenshot_console_path_redacts_configured_secret(
    monkeypatch, tmp_path, capsys
    ):
    from types import SimpleNamespace
    from unittest.mock import Mock

    secret = "ScreenshotPathSecret_987"
    monkeypatch.setenv("PRAMAN_REDACT_VALUES", secret)

    screenshot_path = tmp_path / f"{secret}-failure.png"

    item = SimpleNamespace(
        funcargs={"praman_page": Mock()},
        nodeid="tests/test_checkout.py::test_checkout",
        _praman_phase_reports={},
        config=SimpleNamespace(_praman_test_results=[]),
    )

    monkeypatch.setattr(
        pytest_plugin,
        "_capture_failure_screenshot",
        Mock(return_value=screenshot_path),
    )

    report = SimpleNamespace(
        when="call",
        failed=True,
        longrepr="Checkout total was incorrect",
        duration=0.1,
        skipped=False,
    )

    hook = pytest_plugin.pytest_runtest_makereport(
        item, SimpleNamespace()
    )
    next(hook)

    with pytest.raises(StopIteration):
        hook.send(SimpleNamespace(get_result=lambda: report))

    captured = capsys.readouterr()

    assert "PRAMAN failure screenshot:" in captured.out
    assert "[REDACTED]" in captured.out
    assert secret not in captured.out

    # The stored path must not expose configured secrets.
    assert item._praman_screenshot_path == str(screenshot_path).replace(
        secret,
        "[REDACTED]",
    )
    assert secret not in item._praman_screenshot_path

def test_json_report_console_path_redacts_configured_secret(
    monkeypatch, tmp_path, capsys
    ):
    from pathlib import Path
    from types import SimpleNamespace

    secret = "ReportPathSecret_987"
    monkeypatch.setenv("PRAMAN_REDACT_VALUES", secret)

    report_path = tmp_path / f"{secret}-report.json"
    monkeypatch.setenv("PRAMAN_REPORT_PATH", str(report_path))

    session = SimpleNamespace(
        config=SimpleNamespace(_praman_test_results=[])
    )

    pytest_plugin.pytest_sessionfinish(session, exitstatus=0)

    captured = capsys.readouterr()

    assert "PRAMAN JSON report:" in captured.out
    assert "[REDACTED]" in captured.out
    assert secret not in captured.out

    # The actual report path and file must remain unchanged.
    assert report_path.exists()
    assert json.loads(report_path.read_text(encoding="utf-8"))["exit_status"] == 0

def test_screenshot_error_does_not_hide_original_test_failure(
    monkeypatch, capsys
    ):
    from types import SimpleNamespace
    from unittest.mock import Mock

    page = Mock()
    item = SimpleNamespace(
        funcargs={"praman_page": page},
        nodeid="tests/test_checkout.py::test_checkout",
        _praman_phase_reports={},
        config=SimpleNamespace(_praman_test_results=[]),
    )

    monkeypatch.setattr(
        pytest_plugin,
        "_capture_failure_screenshot",
        Mock(side_effect=OSError("Browser already closed")),
    )

    report = SimpleNamespace(
        when="call",
        failed=True,
        longrepr="Checkout total was incorrect",
        duration=0.1,
        skipped=False,
    )

    outcome = SimpleNamespace(get_result=lambda: report)
    hook = pytest_plugin.pytest_runtest_makereport(
        item, SimpleNamespace()
    )

    next(hook)

    with pytest.raises(StopIteration):
        hook.send(outcome)

    captured = capsys.readouterr()
    assert "PRAMAN could not capture failure screenshot" in captured.out
    assert "Browser already closed" in captured.out
    assert report.failed is True
    assert not hasattr(item, "_praman_screenshot_path")

def test_screenshot_error_redacts_configured_secret(
    monkeypatch, capsys
    ):
    from types import SimpleNamespace
    from unittest.mock import Mock

    secret = "ScreenshotSecret_987"

    monkeypatch.setenv("PRAMAN_REDACT_VALUES", secret)

    page = Mock()
    item = SimpleNamespace(
        funcargs={"praman_page": page},
        nodeid="tests/test_checkout.py::test_checkout",
        _praman_phase_reports={},
        config=SimpleNamespace(_praman_test_results=[]),
    )

    monkeypatch.setattr(
        pytest_plugin,
        "_capture_failure_screenshot",
        Mock(side_effect=OSError(f"Screenshot failed: {secret}")),
    )

    report = SimpleNamespace(
        when="call",
        failed=True,
        longrepr="Checkout total was incorrect",
        duration=0.1,
        skipped=False,
    )

    outcome = SimpleNamespace(get_result=lambda: report)
    hook = pytest_plugin.pytest_runtest_makereport(
        item, SimpleNamespace()
    )

    next(hook)

    with pytest.raises(StopIteration):
        hook.send(outcome)

    captured = capsys.readouterr()

    assert "PRAMAN could not capture failure screenshot" in captured.out
    assert "[REDACTED]" in captured.out
    assert secret not in captured.out
    assert report.failed is True

def test_write_json_report_redacts_configured_secret(
    monkeypatch, tmp_path, capsys
    ):
    from pathlib import Path
    from types import SimpleNamespace

    secret = "ReportWriteSecret_987"

    monkeypatch.setenv("PRAMAN_REDACT_VALUES", secret)

    report_path = tmp_path / "praman-report.json"
    monkeypatch.setenv("PRAMAN_REPORT_PATH", str(report_path))

    def fail_replace(*args, **kwargs):
        raise OSError(f"Permission denied: {secret}")

    monkeypatch.setattr(pytest_plugin.os, "replace", fail_replace)

    existing_results = [
        {
            "test_id": "test_checkout",
            "outcome": "failed",
            "duration_seconds": 0.25,
            "failure_details": "AssertionError: incorrect total",
            "failure_message": "incorrect total",
            "screenshot_path": None,
        }
    ]

    session = SimpleNamespace(
        config=SimpleNamespace(
            _praman_test_results=existing_results
        )
    )

    pytest_plugin.pytest_sessionfinish(session, exitstatus=1)

    captured = capsys.readouterr()

    assert "PRAMAN could not write JSON report" in captured.out
    assert "[REDACTED]" in captured.out
    assert secret not in captured.out
    assert session.config._praman_test_results == existing_results
    assert not report_path.exists()

def test_failure_report_redacts_secret_in_test_id(monkeypatch):
    from types import SimpleNamespace

    secret = "TestIdSecret_987"
    monkeypatch.setenv("PRAMAN_REDACT_VALUES", secret)

    item = SimpleNamespace(
        nodeid=f"tests/test_login.py::test_login[password={secret}]",
        _praman_phase_reports={},
        config=SimpleNamespace(_praman_test_results=[]),
    )

    call_report = SimpleNamespace(
        when="call",
        failed=True,
        skipped=False,
        longrepr="Login failed",
        duration=0.1,
    )

    teardown_report = SimpleNamespace(
        when="teardown",
        failed=False,
        skipped=False,
        longrepr=None,
        duration=0.01,
    )

    item._praman_phase_reports["call"] = call_report

    hook = pytest_plugin.pytest_runtest_makereport(
        item, SimpleNamespace()
    )
    next(hook)

    with pytest.raises(StopIteration):
        hook.send(
            SimpleNamespace(get_result=lambda: teardown_report)
        )

    results = item.config._praman_test_results

    assert len(results) == 1
    assert "[REDACTED]" in results[0]["test_id"]
    assert secret not in results[0]["test_id"]
    assert "tests/test_login.py::test_login" in results[0]["test_id"]


def test_setup_failure_is_recorded_in_json_results():
    from types import SimpleNamespace

    item = SimpleNamespace(
        nodeid="tests/test_checkout.py::test_checkout",
        _praman_phase_reports={},
        config=SimpleNamespace(_praman_test_results=[]),
    )

    setup_report = SimpleNamespace(
        when="setup",
        failed=True,
        skipped=False,
        longrepr="Browser fixture failed to initialize",
        duration=0.2,
    )

    teardown_report = SimpleNamespace(
        when="teardown",
        failed=False,
        skipped=False,
        longrepr=None,
        duration=0.01,
    )

    item._praman_phase_reports["setup"] = setup_report

    hook = pytest_plugin.pytest_runtest_makereport(
        item, SimpleNamespace()
    )
    next(hook)

    with pytest.raises(StopIteration):
        hook.send(
            SimpleNamespace(get_result=lambda: teardown_report)
        )

    results = item.config._praman_test_results

    assert len(results) == 1
    assert results[0]["test_id"] == item.nodeid
    assert results[0]["outcome"] == "failed"
    assert "Browser fixture failed to initialize" in (
        results[0]["failure_details"]
    )
    assert results[0]["failure_message"] == (
        "Browser fixture failed to initialize"
    )


def test_capture_failure_screenshot_avoids_filename_collisions(
    monkeypatch, tmp_path
    ):
    from unittest.mock import Mock

    monkeypatch.setenv("PRAMAN_ARTIFACTS_DIR", str(tmp_path))

    first_path = pytest_plugin._capture_failure_screenshot(
        Mock(),
        "tests/test a.py::test_example",
    )
    second_path = pytest_plugin._capture_failure_screenshot(
        Mock(),
        "tests/test@a.py::test_example",
    )

    assert first_path != second_path


def test_setup_skip_is_recorded_in_json_results():
    from types import SimpleNamespace

    item = SimpleNamespace(
        nodeid="tests/test_checkout.py::test_checkout",
        _praman_phase_reports={},
        config=SimpleNamespace(_praman_test_results=[]),
    )

    setup_report = SimpleNamespace(
        when="setup",
        failed=False,
        skipped=True,
        longrepr="Skipped: prerequisite is unavailable",
        duration=0.01,
    )

    teardown_report = SimpleNamespace(
        when="teardown",
        failed=False,
        skipped=False,
        longrepr=None,
        duration=0.01,
    )

    item._praman_phase_reports["setup"] = setup_report

    hook = pytest_plugin.pytest_runtest_makereport(
        item, SimpleNamespace()
    )
    next(hook)

    with pytest.raises(StopIteration):
        hook.send(
            SimpleNamespace(get_result=lambda: teardown_report)
        )

    results = item.config._praman_test_results

    assert len(results) == 1
    assert results[0]["test_id"] == item.nodeid
    assert results[0]["outcome"] == "skipped"
    assert results[0]["failure_details"] is None
    assert results[0]["failure_message"] is None

def test_teardown_failure_is_recorded_in_json_results():
    from types import SimpleNamespace

    item = SimpleNamespace(
        nodeid="tests/test_checkout.py::test_checkout",
        _praman_phase_reports={},
        config=SimpleNamespace(_praman_test_results=[]),
    )

    call_report = SimpleNamespace(
        when="call",
        failed=False,
        skipped=False,
        longrepr=None,
        duration=0.1,
    )

    teardown_report = SimpleNamespace(
        when="teardown",
        failed=True,
        skipped=False,
        longrepr="RuntimeError: Browser cleanup failed",
        duration=0.02,
    )

    item._praman_phase_reports["call"] = call_report

    hook = pytest_plugin.pytest_runtest_makereport(
        item, SimpleNamespace()
    )
    next(hook)

    with pytest.raises(StopIteration):
        hook.send(
            SimpleNamespace(get_result=lambda: teardown_report)
        )

    results = item.config._praman_test_results

    assert len(results) == 1
    assert results[0]["test_id"] == item.nodeid
    assert results[0]["outcome"] == "failed"
    assert "TEARDOWN FAILURE" in results[0]["failure_details"]
    assert "Browser cleanup failed" in results[0]["failure_details"]


def test_call_and_teardown_failures_are_both_recorded():
    from types import SimpleNamespace

    item = SimpleNamespace(
        nodeid="tests/test_checkout.py::test_checkout",
        _praman_phase_reports={},
        config=SimpleNamespace(_praman_test_results=[]),
        funcargs={},
    )

    call_report = SimpleNamespace(
        when="call",
        failed=True,
        skipped=False,
        longrepr="AssertionError: Checkout total was incorrect",
        duration=0.1,
    )

    teardown_report = SimpleNamespace(
        when="teardown",
        failed=True,
        skipped=False,
        longrepr="RuntimeError: Browser cleanup failed",
        duration=0.02,
    )

    item._praman_phase_reports["call"] = call_report

    hook = pytest_plugin.pytest_runtest_makereport(
        item, SimpleNamespace()
    )
    next(hook)

    with pytest.raises(StopIteration):
        hook.send(
            SimpleNamespace(get_result=lambda: teardown_report)
        )

    results = item.config._praman_test_results

    assert len(results) == 1
    assert results[0]["test_id"] == item.nodeid
    assert results[0]["outcome"] == "failed"

    details = results[0]["failure_details"]
    assert "CALL FAILURE" in details
    assert "Checkout total was incorrect" in details
    assert "TEARDOWN FAILURE" in details
    assert "Browser cleanup failed" in details

    assert results[0]["failure_message"] is not None
    assert results[0]["duration_seconds"] == 0.12

def test_extract_failure_message_returns_assertion_error():
    details = (
        "CALL FAILURE:\n"
        "AssertionError: Total was incorrect\n"
        "E assert 100 == 120"
    )

    message = pytest_plugin._extract_failure_message(details)

    assert message == "assert 100 == 120"


def test_extract_failure_message_returns_last_line_when_no_error_marker():
    details = "CALL FAILURE:\nRuntimeError: Browser closed"

    message = pytest_plugin._extract_failure_message(details)

    assert message == "RuntimeError: Browser closed"


def test_extract_failure_message_returns_none_for_empty_details():
    assert pytest_plugin._extract_failure_message(None) is None
    assert pytest_plugin._extract_failure_message("") is None
    assert pytest_plugin._extract_failure_message(" \n ") is None


def test_extract_failure_message_ignores_ansi_colored_diff_lines():
    details = (
        "CALL FAILURE:\n"
        "AssertionError: Expected page title to match\n"
        "\x1b[31mE       AssertionError: Expected page title to match\x1b[0m\n"
        "\x1b[32mE       + Screenshot Probe\x1b[0m\n"
        "\x1b[31mE       - Expected Title\x1b[0m"
    )

    message = pytest_plugin._extract_failure_message(details)

    assert message == "AssertionError: Expected page title to match"

def test_pytest_addoption_registers_praman_browser_options():
    registered_options = {}

    class FakeGroup:
        def addoption(self, *args, **kwargs):
            registered_options[kwargs["dest"]] = {
                "args": args,
                "kwargs": kwargs,
            }

    class FakeParser:
        def getgroup(self, *args, **kwargs):
            return FakeGroup()

    pytest_plugin.pytest_addoption(FakeParser())

    expected_options = {
        "base_url",
        "browser",
        "headless",
        "timeout",
        "version_policy",
        "browser_viewport_width",
        "browser_viewport_height",
        "browser_locale",
        "browser_timezone_id",
        "browser_ignore_https_errors",
    }

    assert expected_options.issubset(registered_options)


def test_record_browser_evidence_swallows_collector_failure():
    collector = Mock()
    collector.record.side_effect = RuntimeError(
        "Evidence storage unavailable"
    )

    # Recording diagnostic evidence must not raise an exception.
    pytest_plugin._record_browser_evidence(
        collector,
        event="page_error",
        message="Browser error",
    )

    collector.record.assert_called_once_with(
        source="browser",
        event="page_error",
        message="Browser error",
    )

def test_browser_evidence_listener_registration_failure_is_swallowed():
    collector = Mock()
    page = Mock()

    page.on.side_effect = RuntimeError(
        "Listener registration unavailable"
    )

    # Instrumentation failure must not escape into fixture execution.
    pytest_plugin._attach_browser_evidence(page, collector)

    assert page.on.call_count == 4
    collector.record.assert_not_called()


def test_browser_evidence_registration_continues_after_one_listener_fails():
    collector = Mock()
    page = Mock()

    registered_events = []

    def register_listener(event, handler):
        registered_events.append(event)

        if event == "console":
            raise RuntimeError("Console listener unavailable")

    page.on.side_effect = register_listener

    pytest_plugin._attach_browser_evidence(page, collector)

    assert registered_events == [
        "console",
        "pageerror",
        "requestfailed",
        "response",
    ]

    collector.record.assert_not_called()


def test_browser_event_handler_swallows_event_extraction_failure():
    collector = Mock()
    page = Mock()

    pytest_plugin._attach_browser_evidence(page, collector)

    registered_handler = next(
        call.args[1]
        for call in page.on.call_args_list
        if call.args[0] == "console"
    )

    class BrokenConsoleMessage:
        @property
        def type(self):
            raise RuntimeError("Message unavailable")

    # The event handler must swallow the extraction failure.
    registered_handler(BrokenConsoleMessage())

    collector.record.assert_not_called()

def test_evidence_collector_is_reused_within_same_test_item():
    item = SimpleNamespace()
    request = SimpleNamespace(node=item)

    first_collector = pytest_plugin._get_evidence_collector(request)
    second_collector = pytest_plugin._get_evidence_collector(request)

    assert first_collector is second_collector

    first_collector.record(
        source="browser",
        event="page_error",
        message="Test-specific browser error",
    )

    snapshot = second_collector.snapshot()

    assert len(snapshot["events"]) == 1
    assert (
        snapshot["events"][0]["message"]
        == "Test-specific browser error"
    )


def test_evidence_collectors_are_isolated_between_test_items():
    first_request = SimpleNamespace(node=SimpleNamespace())
    second_request = SimpleNamespace(node=SimpleNamespace())

    first_collector = pytest_plugin._get_evidence_collector(
        first_request
    )
    second_collector = pytest_plugin._get_evidence_collector(
        second_request
    )

    assert first_collector is not second_collector

    first_collector.record(
        source="api",
        event="response",
        message="First test response",
    )

    assert len(first_collector.snapshot()["events"]) == 1
    assert second_collector.snapshot()["events"] == []

def test_praman_playwright_fixture_manages_one_shared_runtime(monkeypatch):
    runtime = object()

    mock_manager = MagicMock()
    mock_manager.__enter__.return_value = runtime
    mock_manager.__exit__.return_value = False

    mock_sync_playwright = Mock(return_value=mock_manager)

    monkeypatch.setattr(
        pytest_plugin,
        "sync_playwright",
        mock_sync_playwright,
    )

    fixture = pytest_plugin.praman_playwright.__wrapped__()

    # The fixture should start Playwright and yield its runtime.
    assert next(fixture) is runtime

    mock_sync_playwright.assert_called_once_with()
    mock_manager.__enter__.assert_called_once_with()

    # The runtime should remain active until fixture teardown.
    mock_manager.__exit__.assert_not_called()

    # Advance the generator to trigger fixture teardown.
    with pytest.raises(StopIteration):
        next(fixture)

    mock_manager.__exit__.assert_called_once_with(None, None, None)