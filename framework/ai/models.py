
"""Provider-neutral data contracts for AI-assisted analysis.

This module performs no network operations and never reads provider
credentials. Requests can only be created from privacy-filtered evidence.
"""

import json
import math
import re
from dataclasses import dataclass


_MAX_REQUEST_BYTES = 65_536
_MAX_RESPONSE_BYTES = 65_536
_MAX_FAILED_TESTS = 50
_MAX_REQUEST_EVENTS = 100
_MAX_RESPONSE_ITEMS = 30
_MAX_TEXT_LENGTH = 2_000
_MAX_LIMITATION_LENGTH = 1_000
_MAX_EVIDENCE_REFERENCES = 20
_MAX_DROPPED_EVENTS = 1_000_000

_EVIDENCE_REFERENCE_PATTERN = re.compile(
    r"failed_tests\[(\d+)\](?:\.evidence\[(\d+)\])?"
)
_ERROR_TYPE_PATTERN = re.compile(r"[A-Za-z][A-Za-z0-9_.]{0,63}")

_ALLOWED_EVENTS = {
    ("browser", "console"): {"error_type"},
    ("browser", "page_error"): {"error_type"},
    ("browser", "request_failed"): {"method"},
    ("browser", "http_error"): {"method", "status"},
    ("api", "request_failed"): {"method", "duration_ms", "error_type"},
    ("api", "response"): {"method", "status", "duration_ms"},
}

_ALLOWED_METHODS = {
    "GET",
    "POST",
    "PUT",
    "PATCH",
    "DELETE",
    "HEAD",
    "OPTIONS",
}


def _is_non_negative_integer(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _is_finite_number(value: object) -> bool:
    """Check numeric finiteness without leaking conversion errors."""

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False

    try:
        return math.isfinite(value)
    except (OverflowError, TypeError, ValueError):
        return False


def _is_non_negative_number(value: object) -> bool:
    return _is_finite_number(value) and value >= 0


def _serialize_json(value: object, maximum: int, description: str) -> str:
    try:
        serialized = json.dumps(
            value,
            ensure_ascii=True,
            allow_nan=False,
            separators=(",", ":"),
        )
    except (TypeError, ValueError, OverflowError, RecursionError) as exc:
        raise ValueError(f"{description} is not valid JSON data.") from exc

    if len(serialized.encode("utf-8")) > maximum:
        raise ValueError(f"{description} exceeds the maximum allowed size.")

    return serialized


def _validate_event(event: object) -> dict:
    if not isinstance(event, dict):
        raise ValueError("An evidence event must be an object.")

    source = event.get("source")
    name = event.get("event")

    if not isinstance(source, str) or not isinstance(name, str):
        raise ValueError("An evidence event has an invalid source or event name.")

    allowed_fields = _ALLOWED_EVENTS.get((source, name))
    if allowed_fields is None:
        raise ValueError("An evidence event has an unsupported source/event combination.")

    if set(event) - ({"source", "event"} | allowed_fields):
        raise ValueError("An evidence event contains unsupported fields.")

    validated = {"source": source, "event": name}

    if "method" in event:
        method = event["method"]
        if not isinstance(method, str) or method not in _ALLOWED_METHODS:
            raise ValueError("An evidence event has an invalid HTTP method.")
        validated["method"] = method

    if "status" in event:
        status = event["status"]
        if (
            not isinstance(status, int)
            or isinstance(status, bool)
            or not 100 <= status <= 599
        ):
            raise ValueError("An evidence event has an invalid HTTP status.")
        validated["status"] = status

    if "duration_ms" in event:
        duration = event["duration_ms"]
        if not _is_non_negative_number(duration):
            raise ValueError("An evidence event has an invalid duration.")
        validated["duration_ms"] = duration

    if "error_type" in event:
        error_type = event["error_type"]
        if (
            not isinstance(error_type, str)
            or not _ERROR_TYPE_PATTERN.fullmatch(error_type)
        ):
            raise ValueError("An evidence event has an invalid error type.")
        validated["error_type"] = error_type

    if name == "console" and validated.get("error_type") not in {
        "warning",
        "error",
    }:
        raise ValueError("A console event has an unsupported console type.")

    return validated


def _validate_evidence_payload(payload: object) -> dict:
    """Validate the exact output contract of build_ai_evidence()."""

    if not isinstance(payload, dict):
        raise ValueError("Filtered evidence must be an object.")

    expected_keys = {
        "summary",
        "failed_test_count",
        "failed_tests_truncated",
        "failed_tests",
    }
    if set(payload) != expected_keys:
        raise ValueError("Filtered evidence has an invalid structure.")

    summary = payload["summary"]
    if not isinstance(summary, dict) or set(summary) != {
        "total",
        "passed",
        "failed",
        "skipped",
    }:
        raise ValueError("Filtered evidence has an invalid summary.")

    for key in ("total", "passed", "failed", "skipped"):
        if not _is_non_negative_integer(summary[key]):
            raise ValueError(f"Filtered evidence has an invalid {key} count.")

    if summary["total"] != (
        summary["passed"] + summary["failed"] + summary["skipped"]
    ):
        raise ValueError("Filtered evidence summary counts are inconsistent.")

    failed_test_count = payload["failed_test_count"]
    if not _is_non_negative_integer(failed_test_count):
        raise ValueError("Filtered evidence has an invalid failed-test count.")

    if failed_test_count != summary["failed"]:
        raise ValueError("Filtered evidence failed-test count is inconsistent.")

    failed_tests = payload["failed_tests"]
    if not isinstance(failed_tests, list):
        raise ValueError("Filtered evidence failed_tests must be a list.")

    if len(failed_tests) > _MAX_FAILED_TESTS:
        raise ValueError("Filtered evidence contains too many failed tests.")

    if len(failed_tests) > failed_test_count:
        raise ValueError("Filtered evidence contains more failed tests than reported.")

    truncated = payload["failed_tests_truncated"]
    if not isinstance(truncated, bool):
        raise ValueError("Filtered evidence truncation flag must be a boolean.")

    if truncated != (failed_test_count > len(failed_tests)):
        raise ValueError("Filtered evidence truncation flag is inconsistent.")

    validated_tests = []
    total_events = 0

    for test in failed_tests:
        if not isinstance(test, dict):
            raise ValueError("A failed test must be an object.")

        allowed_test_keys = {
            "outcome",
            "duration_seconds",
            "evidence",
            "evidence_dropped_events",
        }
        if set(test) - allowed_test_keys:
            raise ValueError("A failed test contains unsupported fields.")

        if "outcome" not in test or test["outcome"] != "failed":
            raise ValueError("Only failed tests may be included in AI evidence.")

        validated_test = {"outcome": "failed"}

        if "duration_seconds" in test:
            duration = test["duration_seconds"]
            if not _is_non_negative_number(duration):
                raise ValueError("A failed test has an invalid duration.")
            validated_test["duration_seconds"] = duration

        if "evidence_dropped_events" in test:
            dropped_events = test["evidence_dropped_events"]
            if (
                not _is_non_negative_integer(dropped_events)
                or dropped_events > _MAX_DROPPED_EVENTS
            ):
                raise ValueError("A failed test has an invalid dropped-event count.")
            validated_test["evidence_dropped_events"] = dropped_events

        if "evidence" in test:
            events = test["evidence"]
            if not isinstance(events, list):
                raise ValueError("A failed test's evidence must be a list.")

            total_events += len(events)
            if total_events > _MAX_REQUEST_EVENTS:
                raise ValueError("Filtered evidence contains too many events.")

            validated_test["evidence"] = [
                _validate_event(event) for event in events
            ]

        validated_tests.append(validated_test)

    return {
        "summary": dict(summary),
        "failed_test_count": failed_test_count,
        "failed_tests_truncated": truncated,
        "failed_tests": validated_tests,
    }


@dataclass(frozen=True, slots=True)
class AnalysisRequest:
    """A validated, privacy-filtered evidence request."""

    _evidence_json: str

    def __post_init__(self) -> None:
        if not isinstance(self._evidence_json, str):
            raise ValueError("Analysis request evidence must be JSON text.")

        try:
            request_size = len(self._evidence_json.encode("utf-8"))
        except UnicodeEncodeError as exc:
            raise ValueError(
                "Analysis request evidence must contain valid UTF-8 text."
            ) from exc

        if request_size > _MAX_REQUEST_BYTES:
            raise ValueError(
                "Analysis request exceeds the maximum allowed size."
            )

        try:
            payload = json.loads(self._evidence_json)
        except (TypeError, ValueError, RecursionError) as exc:
            raise ValueError(
                "Analysis request evidence is not valid JSON."
            ) from exc

        validated = _validate_evidence_payload(payload)

        canonical = _serialize_json(
            validated,
            _MAX_REQUEST_BYTES,
            "Analysis request",
        )

        object.__setattr__(self, "_evidence_json", canonical)

    @classmethod
    def from_filtered_evidence(cls, evidence: object) -> "AnalysisRequest":
        """Create a request from the output of the privacy evidence filter."""
        validated = _validate_evidence_payload(evidence)
        serialized = _serialize_json(
            validated,
            _MAX_REQUEST_BYTES,
            "Analysis request",
        )
        return cls(_evidence_json=serialized)

    @property
    def evidence(self) -> dict:
        """Return a detached copy of the validated evidence."""
        return json.loads(self._evidence_json)

    def to_dict(self) -> dict:
        return {"evidence": self.evidence}

    def to_json(self) -> str:
        return self._evidence_json


def _validate_text(value: object, description: str, maximum: int) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{description} must be text.")

    value = value.strip()
    if not value:
        raise ValueError(f"{description} must not be empty.")

    if len(value) > maximum:
        raise ValueError(f"{description} exceeds the maximum length.")

    return value


def _validate_references(
    references: object,
    request: AnalysisRequest,
) -> tuple[str, ...]:
    if not isinstance(references, list) or not references:
        raise ValueError("Evidence references must be a non-empty list.")

    if len(references) > _MAX_EVIDENCE_REFERENCES:
        raise ValueError("Too many evidence references.")

    evidence = request.evidence
    failed_tests = evidence["failed_tests"]
    validated = []

    for reference in references:
        if not isinstance(reference, str):
            raise ValueError("An evidence reference must be text.")

        match = _EVIDENCE_REFERENCE_PATTERN.fullmatch(reference)
        if match is None:
            raise ValueError("An evidence reference has an invalid format.")

        test_index = int(match.group(1))
        if test_index >= len(failed_tests):
            raise ValueError("An evidence reference points to an unknown failed test.")

        event_index = match.group(2)
        if event_index is not None:
            events = failed_tests[test_index].get("evidence", [])
            if int(event_index) >= len(events):
                raise ValueError("An evidence reference points to an unknown event.")

        validated.append(reference)

    return tuple(validated)


@dataclass(frozen=True, slots=True)
class AnalysisObservation:
    text: str
    evidence_refs: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class AnalysisHypothesis:
    text: str
    confidence: float
    evidence_refs: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class RecommendedCheck:
    text: str
    evidence_refs: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class AnalysisResponse:
    """Validated structured output from an AI provider."""

    observations: tuple[AnalysisObservation, ...]
    hypotheses: tuple[AnalysisHypothesis, ...]
    recommended_checks: tuple[RecommendedCheck, ...]
    limitations: tuple[str, ...]

    @classmethod
    def from_dict(
        cls,
        payload: object,
        request: AnalysisRequest,
    ) -> "AnalysisResponse":
        if not isinstance(request, AnalysisRequest):
            raise ValueError("A valid analysis request is required.")

        if not isinstance(payload, dict):
            raise ValueError("Provider response must be an object.")

        expected_keys = {
            "observations",
            "hypotheses",
            "recommended_checks",
            "limitations",
        }
        if set(payload) != expected_keys:
            raise ValueError("Provider response has an invalid structure.")

        observations = payload["observations"]
        hypotheses = payload["hypotheses"]
        checks = payload["recommended_checks"]
        limitations = payload["limitations"]

        for name, items in (
            ("observations", observations),
            ("hypotheses", hypotheses),
            ("recommended_checks", checks),
            ("limitations", limitations),
        ):
            if not isinstance(items, list):
                raise ValueError(f"Provider response {name} must be a list.")
            if len(items) > _MAX_RESPONSE_ITEMS:
                raise ValueError(f"Provider response contains too many {name}.")

        validated_observations = []
        for item in observations:
            if not isinstance(item, dict) or set(item) != {
                "text",
                "evidence_refs",
            }:
                raise ValueError("An observation has an invalid structure.")

            validated_observations.append(
                AnalysisObservation(
                    text=_validate_text(
                        item["text"], "Observation text", _MAX_TEXT_LENGTH
                    ),
                    evidence_refs=_validate_references(
                        item["evidence_refs"], request
                    ),
                )
            )

        validated_hypotheses = []
        for item in hypotheses:
            if not isinstance(item, dict) or set(item) != {
                "text",
                "confidence",
                "evidence_refs",
            }:
                raise ValueError("A hypothesis has an invalid structure.")

            confidence = item["confidence"]
            if (
                not _is_finite_number(confidence)
                or not 0 <= confidence <= 1
            ):
                raise ValueError("A hypothesis has invalid confidence.")

            validated_hypotheses.append(
                AnalysisHypothesis(
                    text=_validate_text(
                        item["text"], "Hypothesis text", _MAX_TEXT_LENGTH
                    ),
                    confidence=float(confidence),
                    evidence_refs=_validate_references(
                        item["evidence_refs"], request
                    ),
                )
            )

        validated_checks = []
        for item in checks:
            if not isinstance(item, dict) or set(item) != {
                "text",
                "evidence_refs",
            }:
                raise ValueError("A recommended check has an invalid structure.")

            validated_checks.append(
                RecommendedCheck(
                    text=_validate_text(
                        item["text"], "Recommended check text", _MAX_TEXT_LENGTH
                    ),
                    evidence_refs=_validate_references(
                        item["evidence_refs"], request
                    ),
                )
            )

        validated_limitations = tuple(
            _validate_text(item, "Limitation", _MAX_LIMITATION_LENGTH)
            for item in limitations
        )

        response = cls(
            observations=tuple(validated_observations),
            hypotheses=tuple(validated_hypotheses),
            recommended_checks=tuple(validated_checks),
            limitations=validated_limitations,
        )

        _serialize_json(
            response.to_dict(),
            _MAX_RESPONSE_BYTES,
            "Provider response",
        )

        return response

    def to_dict(self) -> dict:
        return {
            "observations": [
                {
                    "text": item.text,
                    "evidence_refs": list(item.evidence_refs),
                }
                for item in self.observations
            ],
            "hypotheses": [
                {
                    "text": item.text,
                    "confidence": item.confidence,
                    "evidence_refs": list(item.evidence_refs),
                }
                for item in self.hypotheses
            ],
            "recommended_checks": [
                {
                    "text": item.text,
                    "evidence_refs": list(item.evidence_refs),
                }
                for item in self.recommended_checks
            ],
            "limitations": list(self.limitations),
        }
