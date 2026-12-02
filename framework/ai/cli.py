
"""Standalone command-line interface for PRAMAN AI analysis."""

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

from framework.ai.evidence_filter import build_ai_evidence
from framework.ai.models import AnalysisRequest
from framework.ai.openai_provider import OpenAIProvider
from framework.ai.registry import ProviderRegistry
from framework.config.environment import Environment
from framework.config.settings import Settings


_MAX_REPORT_BYTES = 10 * 1024 * 1024


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="praman-ai",
        description="Run optional AI-assisted analysis on a PRAMAN report.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    analyze_parser = subparsers.add_parser(
        "analyze",
        help="Analyze a completed PRAMAN JSON report.",
    )
    analyze_parser.add_argument(
        "--report",
        required=True,
        help="Path to the completed PRAMAN JSON report.",
    )
    analyze_parser.add_argument(
        "--output",
        default="artifacts/praman-ai-report.json",
        help="Path for the separate AI analysis report.",
    )

    return parser


def _build_default_registry() -> ProviderRegistry:
    """Create the registry of implemented production providers."""

    registry = ProviderRegistry()
    registry.register("openai", OpenAIProvider)
    return registry


def _load_settings() -> Settings:
    config_file = os.environ.get("PRAMAN_CONFIG_FILE")
    environment_name = os.environ.get("PRAMAN_ENVIRONMENT")

    if not config_file or not environment_name:
        raise ValueError(
            "Set both PRAMAN_CONFIG_FILE and PRAMAN_ENVIRONMENT "
            "before running PRAMAN AI analysis."
        )

    environment = Environment.from_string(environment_name)

    return Settings.from_config_file(
        file_path=config_file,
        env=environment,
        cli_args=[],
    )


def _read_report(report_path: Path) -> dict:
    if not report_path.is_file():
        raise ValueError(f"Report file does not exist: {report_path}")

    if report_path.stat().st_size > _MAX_REPORT_BYTES:
        raise ValueError(
            "The report exceeds the maximum supported size of 10 MiB."
        )

    try:
        report_text = report_path.read_text(encoding="utf-8")
        report = json.loads(report_text)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError(
            "The report could not be read as valid UTF-8 JSON."
        ) from None

    if not isinstance(report, dict):
        raise ValueError("The report root must be a JSON object.")

    return report


def _write_result(output_path: Path, result: dict) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)

    serialized = json.dumps(
        result,
        ensure_ascii=True,
        allow_nan=False,
        indent=2,
    )

    temporary_path = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=output_path.parent,
            prefix=f".{output_path.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            temporary_file.write(serialized)
            temporary_file.write("\n")

        os.replace(temporary_path, output_path)

    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def _run_analysis(
    report_path: Path,
    output_path: Path,
    registry: ProviderRegistry,
) -> int:
    if report_path.resolve() == output_path.resolve():
        raise ValueError(
            "The AI output path must be different from the source report path."
        )

    settings = _load_settings()

    if not settings.AI.ENABLED:
        raise ValueError(
            "AI analysis is disabled. Enable it explicitly in PRAMAN "
            "configuration before continuing."
        )

    if not settings.AI.ALLOW_EXTERNAL_DATA:
        raise ValueError(
            "External data sharing has not been explicitly approved."
        )

    report = _read_report(report_path)

    filtered_evidence = build_ai_evidence(
        report,
        settings.AI,
    )
    request = AnalysisRequest.from_filtered_evidence(filtered_evidence)

    provider = registry.create(settings.AI)

    try:
        response = provider.analyze(request)
    except Exception:
        raise RuntimeError(
            "AI analysis failed. Provider error details were suppressed "
            "to avoid exposing sensitive information."
        ) from None

    result = {
        "provider": settings.AI.PROVIDER,
        "model": settings.AI.MODEL,
        "analysis": response.to_dict(),
    }

    _write_result(output_path, result)

    print(f"PRAMAN AI analysis report written to: {output_path}")
    return 0


def main(
    argv: list[str] | None = None,
    registry: ProviderRegistry | None = None,
) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if registry is None:
        registry = _build_default_registry()

    try:
        return _run_analysis(
            report_path=Path(args.report),
            output_path=Path(args.output),
            registry=registry,
        )
    except (
        ImportError,
        OSError,
        TypeError,
        ValueError,
        RuntimeError,
    ) as exc:
        print(f"PRAMAN AI error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
