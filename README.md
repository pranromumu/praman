# PRAMAN

**An extensible Python QA engineering platform for browser automation, API testing, evidence-driven quality analysis, and controlled AI-assisted testing workflows.**

PRAMAN provides a reusable foundation for QA engineers and development teams. Built around Pytest and Playwright, it combines browser automation, API testing, environment configuration, test evidence reporting, repository inspection, knowledge retrieval, and foundational AI-assisted planning and controlled execution capabilities. Its automatically loaded Pytest plugin provides the `praman_page` fixture.

PRAMAN is designed to integrate into an existing client repository rather than require a separate, standalone SaaS platform.

> **Development status:** PRAMAN is under active development. The latest verified local repository test suite passed with **3,047 tests passed and 29 skipped**. The wheel and source distribution were independently built, installed, and verified in isolated Python environments, including external-client smoke tests. The current Phase 6 changes have passed local test and packaging checks, but have not yet been verified by a hosted GitHub Actions run. Broader platform compatibility, production security, production readiness, and release readiness have not yet been established.

## Current capabilities

- **Browser sessions:** Context-managed Playwright browser-page management.
- **Pytest integration:** Automatically loaded plugin providing the `praman_page` fixture.
- **Environment configuration:** YAML configuration organized by environment.
- **Configuration overrides:** YAML, environment-variable, and command-line configuration sources.
- **Configuration validation:** Validation of required fields, supported browser names, positive timeouts, and version-policy values.
- **Extensible architecture:** Configuration sources, contracts, dependency injection, version negotiation, normalization, and registry-related components.
- **Repository inspection:** Foundational repository discovery, Git-aware verification, and controlled snapshot creation.
- **Knowledge management:** Local knowledge ingestion, chunking, and retrieval foundations.
- **AI QA agent:** Local-first deterministic planning with optional provider integration and explicit external-data controls.
- **Approval and audit:** Approval workflows, audit records, and one-time execution authorization foundations.
- **Controlled execution:** Execution contracts, worker orchestration, and preliminary runtime-inspection components.
- **Automated tests:** Tests covering browser sessions, configuration, compatibility, security controls, agents, knowledge, repository verification, approval, audit, and execution foundations.
- **Continuous integration:** A GitHub Actions workflow at `.github/workflows/ci.yml` that runs tests and verifies wheel and source-distribution packaging.

These capabilities represent implemented foundations, not a claim of production-ready autonomous execution. In particular, a production execution backend and independently verified operating-system-level workload isolation have not yet been established.

PRAMAN also provides optional AI-assisted analysis of completed test evidence through the standalone `praman-ai` command. This existing analysis feature is separate from the AI QA agent and its planning and controlled-execution architecture.

## Requirements

- Python 3.12 or newer.
- Pytest for running tests.
- Playwright and its required browser binaries for browser-based tests.
- PyYAML for YAML configuration.

The package declares its runtime dependencies in `pyproject.toml`. Pytest is available through the development extra or can be installed separately in a client test environment.

## Installation

There are two primary ways to work with PRAMAN.

### Option 1: Set Up the PRAMAN Development Repository

Use this option if you want to contribute to PRAMAN, modify its source code, run the full test suite, or work on the framework itself.

**1. Clone the repository**

```powershell
git clone https://github.com/pranromumu/praman.git
cd praman
```

**2. Create and activate a virtual environment**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**3. Install PRAMAN in editable mode with development dependencies**

```powershell
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

Editable mode allows changes to the PRAMAN source code to take effect without reinstalling the package.

**4. Install the Playwright Chromium browser**

```powershell
python -m playwright install chromium
```

**5. Verify the installation**

```powershell
python -c "import framework; from importlib.metadata import version; print('PRAMAN', version('praman'), 'installation successful')"
```

**6. Run the test suite**

```powershell
python -m pytest -q
```

### Option 2: Install PRAMAN in a client project

Use this option when integrating PRAMAN into an existing client-owned repository.

**Current distribution status:** PRAMAN has been built and tested as a wheel, but this README does not claim that the package is published on PyPI. Until a public package release is available, obtain the wheel from your PRAMAN distribution or build process.

Install the wheel into the client's active virtual environment:

```powershell
python -m pip install "C:\path\to\praman-0.1.0-py3-none-any.whl"
```

Replace the example wheel path with the actual location of the supplied wheel.

Install Pytest:

```powershell
python -m pip install "pytest>=9.1.1"
```

Optional: Install the API schema validation dependency if your client project uses JSON Schema validation.

```powershell
python -m pip install "jsonschema>=4.23.0"
```

Install the required Playwright browser:

```powershell
python -m playwright install chromium
```

Once installed, the Pytest plugin is discovered through the package's registered `pytest11` entry point. Client projects do not need to copy PRAMAN's repository-level `conftest.py` to use the installed `praman_page` fixture.

For the complete client setup instructions, see [CLIENT_SETUP.md](CLIENT_SETUP.md).

## Configuration

PRAMAN uses YAML configuration organized by environment. The development repository includes `qa-engine.yaml` as an example.

Example configuration:

```yaml
environments:
  development:
    base_url: "https://dev.client.com"
    browser: "chromium"
    headless: true
    timeout: 30000

  staging:
    base_url: "https://staging.client.com"
    browser: "chromium"
    headless: true
    timeout: 30000

  production:
    base_url: "https://client.com"
    browser: "chromium"
    headless: true
    timeout: 30000
```

These URLs are examples. Replace them with authorized target environments before running tests. Production testing should only be performed with explicit authorization and appropriate safeguards.

### Configuration settings

| Setting | Purpose |
|---|---|
| `base_url` | Base URL for the target environment |
| `browser` | Browser selection; Chromium is the default |
| `headless` | Whether the browser runs without a visible window |
| `timeout` | Default browser-operation timeout in milliseconds |
| `version_policy` | Policy used by the compatibility and version-selection layer |

### Configuration validation

PRAMAN loads the selected environment from the `environments` mapping in the YAML configuration file. The configuration source checks that the file exists, can be parsed, and contains a mapping for the requested environment. The settings layer then validates the resulting configuration.

The current settings layer validates:

- **Required settings:** `base_url`, `headless`, and `timeout`.
- **Browser:** Defaults to `chromium`; supported values are `chromium`, `firefox`, and `webkit`.
- **Headless mode:** Must be a Boolean.
- **Timeout:** Must be a positive integer in milliseconds.
- **Version policy:** Defaults to `highest`. When a policy-name provider is used, the configured name must be supported by that provider.

Unknown configuration fields and missing required fields produce validation errors.

### Configuration precedence

The standard configuration pipeline merges sources in this order:

1. YAML configuration — required.
2. Environment variables — optional.
3. Command-line arguments — optional.

When multiple sources define the same setting, later sources override earlier ones. Failures from the required YAML source propagate; optional-source failures are logged and skipped.

### Command-line arguments

The CLI configuration source recognizes these arguments:

- `--base-url`
- `--browser`
- `--headless` — accepts `true` or `false`, case-insensitively.
- `--timeout` — expects an integer.
- `--version-policy`

The CLI source uses `parse_known_args()` so it can coexist with other command-line arguments. Invalid values are rejected by the relevant parsing or configuration-validation logic.

### Environment variables for settings

The settings layer recognizes these environment-variable names:

- `PRAMAN_BASE_URL`
- `PRAMAN_BROWSER`
- `PRAMAN_HEADLESS`
- `PRAMAN_TIMEOUT`
- `PRAMAN_VERSION_POLICY`

These settings variables are distinct from the two environment variables required to configure the `praman_page` fixture.

## Pytest integration

PRAMAN registers an automatically loaded Pytest plugin:

```text
framework.pytest_plugin
```

The plugin provides the `praman_page` fixture. It reads two environment variables:

- `PRAMAN_CONFIG_FILE` — the path to the YAML configuration file.
- `PRAMAN_ENVIRONMENT` — the environment key to load from that file.

### Configure the fixture on Windows

For example, in PowerShell:

```powershell
$env:PRAMAN_CONFIG_FILE = "D:\client-project\qa-engine.yaml"
$env:PRAMAN_ENVIRONMENT = "development"
```

Update these paths and the environment name to match the client project.

### Example client test

Create a test file such as `tests/test_homepage.py`:

```python
def test_homepage(praman_page):
    praman_page.goto("https://example.com")

    assert praman_page.title()
```

Replace `https://example.com` with an authorized test target.

Run the test from the client repository:

```powershell
python -m pytest -v
```

When PRAMAN is installed in the active Python environment, Pytest automatically discovers its registered plugin and makes `praman_page` available. The client project does not need a copy of PRAMAN's root `conftest.py`.

The fixture creates a browser page using the selected configuration and manages its browser-session lifecycle. Tests can interact with the returned Playwright page using normal Playwright APIs.

If the required environment variables are missing, the fixture raises a Pytest usage error explaining which values must be configured.

> **Important:** The root-level `conftest.py` in the PRAMAN development repository also provides a fixture for repository tests. The installed plugin is the integration mechanism intended for external client projects.

### API testing

The installed PRAMAN Pytest plugin provides the `praman_api` fixture, backed by PRAMAN's `ApiClient` abstraction and Playwright.

Supported methods include `get()`, `post()`, `put()`, `patch()`, and `delete()`. Request options are forwarded to Playwright, and responses retain the Playwright `APIResponse` interface.

See [API_TESTING.md](API_TESTING.md) for configuration, authentication, and usage examples.

### Failure screenshots

PRAMAN automatically attempts to capture a full-page screenshot when a test using the `praman_page` or `praman_authenticated_page` fixture fails during execution.

By default, screenshots are saved to:

```text
artifacts/failures/
```

To use a custom output directory, set the `PRAMAN_ARTIFACTS_DIR` environment variable. For example, in PowerShell:

```powershell
$env:PRAMAN_ARTIFACTS_DIR = "D:\client-project\test-artifacts"
```

PRAMAN creates the output directory if it does not exist. If screenshot capture fails, PRAMAN reports the error without masking the original test failure. API-only tests that do not use a browser-page fixture do not trigger browser screenshot capture.

**Security notice:** Failure screenshots capture visible browser content and may contain passwords, authentication tokens, personal information, or other sensitive data. Use test accounts and non-production data, restrict access to generated artifacts, and review screenshots before sharing them. PRAMAN's text redaction does not sanitize screenshot images. Disable automatic screenshot capture when visual evidence should not be retained.

To disable automatic failure screenshot capture, set:

```powershell
$env:PRAMAN_CAPTURE_FAILURE_SCREENSHOTS = "false"
```

Screenshot capture is enabled by default. Set this variable to `"true"` or omit it to keep the default behavior. Only `"true"` and `"false"` are accepted values.

## JSON test evidence report

PRAMAN generates a JSON report at the end of each pytest session. The report includes:

- Summary counts for total, passed, failed, and skipped tests.
- Test IDs and individual outcomes.
- Test durations in seconds.
- Failure details when available.
- Failure screenshot paths when captured.
- Pytest exit status.
- Report generation timestamp in UTC.

By default, the report is written to `artifacts/praman-report.json`.

To use a custom report path in PowerShell:

```powershell
$env:PRAMAN_REPORT_PATH = "artifacts/reports/test-report.json"
python -m pytest -q
```

PRAMAN creates the report directory if it does not exist. If report generation fails, PRAMAN prints an error message without replacing the original pytest exit status.

## AI-assisted test analysis

PRAMAN provides optional AI-assisted analysis of completed JSON test evidence. The analysis runs separately from pytest through the `praman-ai` command and currently supports the OpenAI provider.

AI functionality is disabled by default. The core PRAMAN framework does not require the OpenAI SDK or an OpenAI API key.

### Install the optional OpenAI dependency

For a development repository installation:

```powershell
python -m pip install -e ".[ai-openai]"
```

For a client project where PRAMAN is already installed from a supplied wheel:

```powershell
python -m pip install "openai>=2.0.0"
```

The OpenAI SDK is optional. Installing PRAMAN without this dependency does not prevent core browser and API testing or access to the `praman-ai --help` command.

### Configure AI analysis

Add an `ai` section inside the selected environment in `qa-engine.yaml`.

Example:

```yaml
environments:
  development:
    base_url: "https://dev.client.com"
    headless: false
    timeout: 30000

    ai:
      enabled: true
      provider: "openai"
      model: "YOUR_SUPPORTED_OPENAI_MODEL"
      timeout_seconds: 30
      max_evidence_events: 20
      max_output_tokens: 1500
      allow_external_data: true
```

Replace the model example with a model supported by your OpenAI account.

**External data consent:** `enabled` and `allow_external_data` are separate settings. Both must be explicitly set to `true` before analysis can proceed. Only enable external data sharing when your organization has approved sending the filtered evidence to the configured provider.

The following environment variables can override the corresponding YAML AI settings:

| Environment variable | Purpose |
|---|---|
| `PRAMAN_AI_ENABLED` | Enable or disable AI analysis |
| `PRAMAN_AI_PROVIDER` | Provider identifier |
| `PRAMAN_AI_MODEL` | Provider model |
| `PRAMAN_AI_TIMEOUT_SECONDS` | Request timeout |
| `PRAMAN_AI_MAX_EVIDENCE_EVENTS` | Maximum evidence events |
| `PRAMAN_AI_MAX_OUTPUT_TOKENS` | Maximum provider output tokens |
| `PRAMAN_AI_ALLOW_EXTERNAL_DATA` | Explicit external-data consent |

The configuration pipeline follows the standard precedence: YAML, environment variables, then command-line configuration overrides. The standalone AI command loads YAML and environment settings without applying pytest command-line arguments.

### Configure the OpenAI API key

Set the API key in the process environment. In PowerShell:

```powershell
$env:OPENAI_API_KEY = "YOUR_OPENAI_API_KEY"
```

Use your organization's approved secret-management mechanism in CI or production environments. Do not place API keys in YAML files, command-line arguments, test reports, or source control.

The OpenAI provider reads the key directly from the environment when analysis starts.

### Run AI analysis

First, run the normal PRAMAN pytest suite:

```powershell
python -m pytest -q
```

Then configure the two environment variables required by the standalone AI command:

```powershell
$env:PRAMAN_CONFIG_FILE = "qa-engine.yaml"
$env:PRAMAN_ENVIRONMENT = "development"
```

Run analysis against the completed JSON report:

```powershell
praman-ai analyze --report artifacts/praman-report.json
```

By default, the separate AI analysis report is written to:

```text
artifacts/praman-ai-report.json
```

To specify another output path:

```powershell
praman-ai analyze --report artifacts/praman-report.json --output artifacts/reports/ai-analysis.json
```

The input report and AI output must use different paths. PRAMAN writes the AI result separately and does not replace the original pytest report.

### Evidence filtering and privacy

Before external transmission, PRAMAN applies an evidence allowlist and limits the information included in the analysis request.

The current filtering implementation:

- Includes failed-test outcomes and bounded duration information.
- Includes only approved browser and API evidence event types.
- Retains selected fields such as HTTP method, status, duration, and constrained error type.
- Limits the number of failed tests and evidence events.
- Excludes raw failure messages, URLs, screenshots, timestamps, environment metadata, traceback content, source code, and credentials from the filtered request.

Evidence is treated as untrusted input. Provider output is validated against PRAMAN's structured response contract before being written.

### Analysis output and limitations

The AI analysis report contains:

- Provider and model identifiers.
- Evidence-grounded observations.
- Potential failure hypotheses with confidence values.
- Recommended checks.
- Analysis limitations.

AI-generated hypotheses are suggestions, not confirmed root causes. Review them against the original test report and application behavior.

AI analysis is an explicit operation performed after pytest as a separate command. Provider failures do not change the result or exit status of the completed pytest run. The standalone command returns a non-zero exit code if AI analysis fails. Provider error details are suppressed to reduce the risk of exposing sensitive information.

PRAMAN does not automatically modify client source code, generate and execute tests, or apply AI-suggested fixes.

## Running the PRAMAN test suite

From the PRAMAN development repository, with the development dependencies installed:

```powershell
python -m pytest -q
```

### Recorded verification

The following results have been observed during development:

- **Local repository test suite:** 3,047 tests passed and 29 tests skipped in the latest recorded full-suite run (327.28 seconds), using `python -m pytest tests -q`.
- **Wheel build and archive inspection:** The `praman-0.1.0` wheel was built successfully, and its required package modules and metadata were verified.
- **Source-distribution build and archive inspection:** The `praman-0.1.0` source distribution was built successfully, and its required package modules, documentation, and tests were verified.
- **Isolated installation:** The wheel and source distribution were installed separately into independent Python 3.12 virtual environments. Required module imports resolved from each environment's `site-packages`, pytest discovered the installed `praman-0.1.0` plugin, and dependency checks passed.
- **External wheel client tests:** 2 tests passed using the installed wheel in an external client project. The tests exercised the browser and API fixtures.
- **Phase 5 isolated distribution verification:** The wheel and source distribution were independently installed in clean Python 3.12 virtual environments. Core and AI imports, the `praman-ai --help` command, optional OpenAI SDK behavior, and dependency consistency checks passed. No live OpenAI API request was made.
- **External source-distribution client tests:** 2 tests passed using the installed source distribution in a separate external client environment. The tests exercised the browser and API fixtures.
- **Hosted CI:** A successful GitHub Actions run was recorded for an earlier commit `5dbe6319bb5e2b99979e52f5a8fa5b2f8b35c9c9`. This is historical evidence, not verification of the current uncommitted changes.

The local repository test result verifies the current local test suite. The isolated installation and external-client results independently verify the built wheel and source distribution outside the PRAMAN source repository. The current CI workflow has been inspected, and its YAML and embedded smoke-test logic have been checked locally, but the revised workflow has not yet been verified by a hosted GitHub Actions run.

These are recorded test results, not guarantees that every environment, browser version, or future run will behave identically.

## Continuous integration

The workflow at `.github/workflows/ci.yml` runs on GitHub-hosted Ubuntu 24.04 runners. It is configured for pushes and pull requests targeting `main`, as well as manual dispatch, and grants the workflow read-only repository contents permission.

The workflow contains two jobs:

- **Python and Playwright tests:** Runs the full pytest suite on GitHub-hosted Ubuntu 24.04 runners with Python 3.12 and 3.13, installs Chromium, and uploads PRAMAN test reports and failure evidence when the job fails.
- **Build and verify distributions:** Uses Python 3.12 to build the wheel and source distribution, validates the source archive, installs each distribution into an independent virtual environment, verifies core and Phase 6 package imports, checks pytest plugin discovery and the `praman-ai` CLI, confirms that the core installation does not require the optional OpenAI SDK, and runs external-client smoke tests against both installed distributions.

The current workflow has passed local structural and embedded-script checks. A successful run on an earlier commit does not automatically verify subsequent changes. The current workflow still requires a hosted GitHub Actions run before its CI results can be described as verified.

## Project structure

The following is a high-level view of the main repository components:

```text
praman/
|-- .github/
|   `-- workflows/
|       `-- ci.yml
|-- docs/
|   `-- architecture/
|       `-- phase-6.5-execution-backend-security.md
|-- framework/
|   |-- agents/                # AI QA agent and planning
|   |-- api/                   # API client, authentication, and validation
|   |-- approval/              # Human approval and authorization foundations
|   |-- audit/                 # Audit records and integrity controls
|   |-- browser/
|   |   |-- components/        # Reusable browser components
|   |   |-- pages/             # Page objects
|   |   `-- session.py         # Browser session and context management
|   |-- compatibility/        # Version negotiation and compatibility policies
|   |-- config/               # Configuration sources, settings, and resolution
|   |-- contracts/            # Framework interfaces and capability contracts
|   |-- data/                 # Environment-specific test-data loading
|   |-- execution/            # Execution authorization and worker foundations
|   |   `-- worker/            # Worker orchestration and runtime inspection
|   |-- knowledge/            # Knowledge ingestion, chunking, and retrieval
|   |-- reporting/            # Test evidence and sensitive-data redaction
|   |-- repository/           # Repository inspection and snapshot verification
|   |-- http_headers.py       # HTTP header utilities
|   |-- pytest_plugin.py      # Pytest fixtures and plugin integration
|   `-- __init__.py
|-- tests/                    # Development test suite
|-- conftest.py
|-- qa-engine.yaml
|-- requirements.txt
|-- pytest.ini
|-- pyproject.toml
|-- MANIFEST.in
|-- LICENSE
|-- README.md
`-- CLIENT_SETUP.md
```

Individual files and local development artifacts may vary. The `framework` package contains the reusable implementation, while the repository's `tests` directory contains the development test suite.

## Development scope and roadmap

PRAMAN is an evolving framework, not a claim of a fully autonomous enterprise QA platform. Its current implementation provides foundations for browser automation, API testing, configuration management, evidence reporting, repository inspection, knowledge retrieval, AI-assisted planning, approval, audit, and controlled execution.

The next development priorities include:

- **Production execution backend:** Implement and independently validate a production-grade execution backend with enforceable workload isolation and resource controls.
- **Security verification:** Expand adversarial testing, Linux integration testing, runtime verification, and security evidence for execution boundaries.
- **AI-assisted test engineering:** Develop evidence-grounded test creation, test improvement, and suggested code changes with human review.
- **Controlled execution lifecycle:** Extend approval, authorization, execution, and audit foundations into a fully verified end-to-end workflow.
- **External integrations:** Add carefully controlled integrations with source-control, issue-tracking, notification, and artifact-storage systems.
- **Installation and release maturity:** Improve cross-platform compatibility, independent installation verification, hosted CI coverage, documentation, and release processes.
- **Real-world validation:** Conduct pilot usage and collect feedback before making broader professional or enterprise-readiness claims.

These are development priorities, not claims that the capabilities are already complete. Each area must be implemented, tested, and independently verified before being described as production-ready.

## Contributing

Contributions, bug reports, and reproducible test cases are welcome.

When reporting an issue, include the relevant Python version, operating system, reproduction steps, and error output. Avoid including credentials, access tokens, private client data, or other sensitive information.

## License

PRAMAN is distributed under the MIT License. See [LICENSE](LICENSE) for details.
