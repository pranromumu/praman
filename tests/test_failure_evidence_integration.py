import json
import os
import subprocess
import sys
from pathlib import Path
from PIL import Image



PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_real_browser_failure_creates_screenshot_and_json_report(
    tmp_path,
):
    test_project = tmp_path / "failure_probe"
    test_project.mkdir()

    config_file = test_project / "qa-engine.yaml"
    config_file.write_text(
        """
environments:
  development:
    base_url: "http://local.test"
    browser: chromium
    headless: true
    timeout: 10000
""".strip(),
        encoding="utf-8",
    )

    test_secret = "PRAMAN_IntegrationSecret_789"

    probe_file = test_project / "test_browser_failure.py"
    probe_file.write_text(
        f"""
def test_browser_failure(praman_page):
    praman_page.set_content(
        "<title>PRAMAN Evidence Probe</title>"
        "<h1>Browser Evidence Test</h1>"
    )

    assert praman_page.title() == "password={test_secret}"
""".strip(),
        encoding="utf-8",
    )

    artifacts_dir = test_project / f"screenshots-{test_secret}"
    report_path = test_project / "praman-report.json"

    environment = os.environ.copy()
    environment.update(
        {
            "PRAMAN_CONFIG_FILE": str(config_file),
            "PRAMAN_ENVIRONMENT": "development",
            "PRAMAN_ARTIFACTS_DIR": str(artifacts_dir),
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

    assert result.returncode == 1, (
        f"Expected one intentional test failure.\n"
        f"STDOUT:\n{result.stdout}\n"
        f"STDERR:\n{result.stderr}"
    )

    assert report_path.is_file(), (
        f"JSON report was not created.\n"
        f"STDOUT:\n{result.stdout}\n"
        f"STDERR:\n{result.stderr}"
    )

    report = json.loads(report_path.read_text(encoding="utf-8"))

    assert report["summary"] == {
        "total": 1,
        "passed": 0,
        "failed": 1,
        "skipped": 0,
    }

    assert report["exit_status"] == 1

    test_result = report["tests"][0]

    assert test_result["outcome"] == "failed"
    assert test_result["failure_message"] is not None
    assert "password=" in test_result["failure_details"]
    assert "[REDACTED]" in test_result["failure_details"]
    assert test_secret not in test_result["failure_details"]
    assert test_secret not in test_result["failure_message"]

    reported_screenshot_path = test_result["screenshot_path"]

    assert test_secret not in reported_screenshot_path
    assert "[REDACTED]" in reported_screenshot_path

    screenshot_files = list(artifacts_dir.glob("*.png"))

    assert len(screenshot_files) == 1

    screenshot_path = screenshot_files[0]

    assert screenshot_path.is_file()
    assert screenshot_path.parent == artifacts_dir
    assert screenshot_path.stat().st_size > 0

    with Image.open(screenshot_path) as screenshot:
        assert screenshot.format == "PNG"
        assert screenshot.width > 0
        assert screenshot.height > 0
        screenshot.verify()


def test_browser_failure_creates_json_report_without_screenshot(
    tmp_path,
):
    test_project = tmp_path / "failure_without_screenshot_probe"
    test_project.mkdir()

    config_file = test_project / "qa-engine.yaml"
    config_file.write_text(
        """
environments:
  development:
    base_url: "http://local.test"
    browser: chromium
    headless: true
    timeout: 10000
""".strip(),
        encoding="utf-8",
    )

    probe_file = test_project / "test_browser_failure.py"
    probe_file.write_text(
        """
def test_browser_failure(praman_page):
    praman_page.set_content("<h1>Failure Probe</h1>")
    assert praman_page.title() == "Expected Title"
""".strip(),
        encoding="utf-8",
    )

    artifacts_dir = test_project / "artifacts"
    report_path = test_project / "praman-report.json"

    environment = os.environ.copy()
    environment.update(
        {
            "PRAMAN_CONFIG_FILE": str(config_file),
            "PRAMAN_ENVIRONMENT": "development",
            "PRAMAN_ARTIFACTS_DIR": str(artifacts_dir),
            "PRAMAN_REPORT_PATH": str(report_path),
            "PRAMAN_CAPTURE_FAILURE_SCREENSHOTS": "false",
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

    assert result.returncode == 1, (
        "Expected one intentional test failure.\n"
        f"STDOUT:\n{result.stdout}\n"
        f"STDERR:\n{result.stderr}"
    )

    assert report_path.is_file(), (
        "JSON report was not created when screenshot capture was disabled.\n"
        f"STDOUT:\n{result.stdout}\n"
        f"STDERR:\n{result.stderr}"
    )

    report = json.loads(report_path.read_text(encoding="utf-8"))

    assert report["summary"] == {
        "total": 1,
        "passed": 0,
        "failed": 1,
        "skipped": 0,
    }

    assert report["exit_status"] == 1

    test_result = report["tests"][0]

    assert test_result["outcome"] == "failed"
    assert test_result["failure_message"] is not None
    assert "Expected Title" in test_result["failure_details"]
    assert test_result["screenshot_path"] is None

    assert not list(artifacts_dir.glob("*.png"))


def test_authenticated_browser_failure_creates_screenshot_and_json_report(
    tmp_path,
):
    test_project = tmp_path / "authenticated_failure_probe"
    test_project.mkdir()

    config_file = test_project / "qa-engine.yaml"
    config_file.write_text(
        """
environments:
  development:
    base_url: "http://local.test"
    browser: chromium
    headless: true
    timeout: 10000
""".strip(),
        encoding="utf-8",
    )

    storage_state_file = test_project / "storage-state.json"
    storage_state_file.write_text(
        json.dumps(
            {
                "cookies": [
                    {
                        "name": "session_id",
                        "value": "authenticated-test-session",
                        "url": "http://local.test",
                    }
                ],
                "origins": [],
            }
        ),
        encoding="utf-8",
    )

    probe_file = test_project / "test_authenticated_browser_failure.py"
    probe_file.write_text(
        """
def test_authenticated_browser_failure(praman_authenticated_page):
    cookies = praman_authenticated_page.context.cookies(
        "http://local.test"
    )

    assert any(
        cookie["name"] == "session_id"
        and cookie["value"] == "authenticated-test-session"
        for cookie in cookies
    )

    praman_authenticated_page.set_content(
        "<title>Authenticated Evidence Probe</title>"
        "<h1>Authenticated Browser Evidence</h1>"
    )

    assert praman_authenticated_page.title() == "Expected Title"
""".strip(),
        encoding="utf-8",
    )

    artifacts_dir = test_project / "artifacts"
    report_path = test_project / "praman-report.json"

    environment = os.environ.copy()
    environment.update(
        {
            "PRAMAN_CONFIG_FILE": str(config_file),
            "PRAMAN_ENVIRONMENT": "development",
            "PRAMAN_STORAGE_STATE": str(storage_state_file),
            "PRAMAN_ARTIFACTS_DIR": str(artifacts_dir),
            "PRAMAN_REPORT_PATH": str(report_path),
            "PRAMAN_CAPTURE_FAILURE_SCREENSHOTS": "true",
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

    assert result.returncode == 1, (
        "Expected one intentional test failure.\n"
        f"STDOUT:\n{result.stdout}\n"
        f"STDERR:\n{result.stderr}"
    )

    assert report_path.is_file(), (
        "JSON report was not created for the authenticated browser failure.\n"
        f"STDOUT:\n{result.stdout}\n"
        f"STDERR:\n{result.stderr}"
    )

    report = json.loads(report_path.read_text(encoding="utf-8"))

    assert report["summary"] == {
        "total": 1,
        "passed": 0,
        "failed": 1,
        "skipped": 0,
    }

    assert report["exit_status"] == 1

    test_result = report["tests"][0]

    assert test_result["outcome"] == "failed"
    assert test_result["failure_message"] is not None
    assert "Expected Title" in test_result["failure_details"]

    reported_screenshot_path = Path(test_result["screenshot_path"])

    assert reported_screenshot_path.is_file()
    assert reported_screenshot_path.parent == artifacts_dir

    screenshot_files = list(artifacts_dir.glob("*.png"))

    assert len(screenshot_files) == 1

    screenshot_path = screenshot_files[0]

    assert screenshot_path.is_file()
    assert screenshot_path.parent == artifacts_dir
    assert screenshot_path.stat().st_size > 0

    with Image.open(screenshot_path) as screenshot:
        assert screenshot.format == "PNG"
        assert screenshot.width > 0
        assert screenshot.height > 0
        screenshot.verify()