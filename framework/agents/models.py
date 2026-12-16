
"""Immutable, validated data contracts for the PRAMAN AI QA Agent.

These models describe supplied evidence and proposed QA work.
They do not execute commands, modify repository files, or authorize actions.
"""

from dataclasses import dataclass
import re
from pathlib import PurePosixPath, PureWindowsPath


MAX_EVIDENCE_ITEMS = 50
MAX_EVIDENCE_CONTENT_BYTES = 16_384
MAX_TOTAL_EVIDENCE_BYTES = 131_072
MAX_OBJECTIVE_LENGTH = 2_000
MAX_CONSTRAINTS = 20
MAX_CONSTRAINT_LENGTH = 500
MAX_PLAN_STEPS = 20
MAX_PLAN_LIMITATIONS = 20

_ALLOWED_EVIDENCE_SOURCES = frozenset(
    {
        "knowledge",
        "repository",
    }
)

_ALLOWED_STEP_TYPES = frozenset(
    {
        "inspection",
        "manual_test",
        "automated_test",
        "regression_test",
    }
)

_ALLOWED_PRIORITIES = frozenset(
    {
        "low",
        "medium",
        "high",
    }
)

_IDENTIFIER_PATTERN = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}"
)

_STEP_ID_PATTERN = re.compile(r"step-[1-9][0-9]*")


def _validate_text(
    value: str,
    name: str,
    maximum: int,
) -> None:
    """Validate a non-empty, bounded text value."""

    if not isinstance(value, str):
        raise ValueError(f"{name} must be a string.")

    if not value.strip():
        raise ValueError(f"{name} cannot be empty.")

    if len(value) > maximum:
        raise ValueError(
            f"{name} cannot exceed {maximum} characters."
        )


def _validate_source_path(source_path: str) -> None:
    """Require a normalized, repository-relative POSIX source path."""

    _validate_text(
        source_path,
        "Source path",
        1_024,
    )

    if "\\" in source_path or "\x00" in source_path:
        raise ValueError("Source path contains an invalid character.")

    windows_path = PureWindowsPath(source_path)
    posix_path = PurePosixPath(source_path)

    if (
        posix_path.is_absolute()
        or windows_path.is_absolute()
        or windows_path.drive
        or ":" in source_path
    ):
        raise ValueError("Source path must be relative.")

    if any(
        part in {"", ".", ".."}
        for part in source_path.split("/")
    ):
        raise ValueError("Source path contains an invalid component.")


def _validate_identifier(value: str, name: str) -> None:
    """Validate a bounded identifier."""

    if (
        not isinstance(value, str)
        or not _IDENTIFIER_PATTERN.fullmatch(value)
    ):
        raise ValueError(f"{name} must be a valid identifier.")


@dataclass(frozen=True)
class AgentEvidence:
    """A bounded evidence item with a precise source reference."""

    evidence_id: str
    source_type: str
    source_path: str
    start_line: int
    end_line: int
    content: str

    def __post_init__(self) -> None:
        _validate_identifier(self.evidence_id, "Evidence ID")

        if not isinstance(self.source_type, str):
            raise ValueError("Evidence source type must be a string.")

        if self.source_type not in _ALLOWED_EVIDENCE_SOURCES:
            raise ValueError(
                "Evidence source type must be 'knowledge' "
                "or 'repository'."
            )

        _validate_source_path(self.source_path)

        if (
            not isinstance(self.start_line, int)
            or isinstance(self.start_line, bool)
            or self.start_line < 1
        ):
            raise ValueError(
                "Evidence start line must be a positive integer."
            )

        if (
            not isinstance(self.end_line, int)
            or isinstance(self.end_line, bool)
            or self.end_line < self.start_line
        ):
            raise ValueError(
                "Evidence end line must be an integer "
                "greater than or equal to its start line."
            )

        if not isinstance(self.content, str):
            raise ValueError("Evidence content must be a string.")

        try:
            content_size = len(self.content.encode("utf-8"))
        except UnicodeEncodeError:
            raise ValueError(
                "Evidence content must contain valid UTF-8 text."
            ) from None

        if content_size > MAX_EVIDENCE_CONTENT_BYTES:
            raise ValueError(
                "Evidence content exceeds the maximum supported size."
            )


@dataclass(frozen=True)
class AgentRequest:
    """A bounded QA objective and its explicitly supplied evidence."""

    objective: str
    evidence: tuple[AgentEvidence, ...]
    repository_revision: str | None = None
    constraints: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _validate_text(
            self.objective,
            "Agent objective",
            MAX_OBJECTIVE_LENGTH,
        )

        if not isinstance(self.evidence, tuple):
            raise ValueError("Evidence must be supplied as a tuple.")

        if len(self.evidence) > MAX_EVIDENCE_ITEMS:
            raise ValueError(
                f"At most {MAX_EVIDENCE_ITEMS} evidence items are allowed."
            )

        evidence_ids = set()
        total_evidence_bytes = 0

        for item in self.evidence:
            if type(item) is not AgentEvidence:
                raise ValueError(
                    "Every evidence item must be an exact AgentEvidence instance."
                )

            if item.evidence_id in evidence_ids:
                raise ValueError(
                    f"Duplicate evidence ID: {item.evidence_id}"
                )

            evidence_ids.add(item.evidence_id)
            total_evidence_bytes += len(item.content.encode("utf-8"))

        if total_evidence_bytes > MAX_TOTAL_EVIDENCE_BYTES:
            raise ValueError(
                "Total evidence content exceeds the maximum "
                "supported size."
            )

        if self.repository_revision is not None:
            _validate_text(
                self.repository_revision,
                "Repository revision",
                128,
            )

        if not isinstance(self.constraints, tuple):
            raise ValueError("Constraints must be supplied as a tuple.")

        if len(self.constraints) > MAX_CONSTRAINTS:
            raise ValueError(
                f"At most {MAX_CONSTRAINTS} constraints are allowed."
            )

        for constraint in self.constraints:
            _validate_text(
                constraint,
                "Constraint",
                MAX_CONSTRAINT_LENGTH,
            )


@dataclass(frozen=True)
class QAPlanStep:
    """One proposed QA activity; it is descriptive, not executable."""

    step_id: str
    step_type: str
    title: str
    description: str
    rationale: str
    expected_result: str
    priority: str
    evidence_refs: tuple[str, ...]

    def __post_init__(self) -> None:
        if (
            not isinstance(self.step_id, str)
            or not _STEP_ID_PATTERN.fullmatch(self.step_id)
        ):
            raise ValueError(
                "Step ID must use the format 'step-1', 'step-2', etc."
            )

        if not isinstance(self.step_type, str):
            raise TypeError("Step type must be a string.")

        if self.step_type not in _ALLOWED_STEP_TYPES:
            raise ValueError("Unsupported QA plan step type.")

        _validate_text(self.title, "Step title", 160)
        _validate_text(self.description, "Step description", 2_000)
        _validate_text(self.rationale, "Step rationale", 1_000)
        _validate_text(
            self.expected_result,
            "Expected result",
            1_000,
        )

        if not isinstance(self.priority, str):
            raise TypeError("Step priority must be a string.")

        if self.priority not in _ALLOWED_PRIORITIES:
            raise ValueError(
                "Step priority must be low, medium, or high."
            )

        if not isinstance(self.evidence_refs, tuple):
            raise ValueError("Evidence references must be a tuple.")

        if not self.evidence_refs:
            raise ValueError(
                "Every QA plan step must cite at least one evidence item."
            )

        evidence_ref_ids = set()

        for evidence_ref in self.evidence_refs:
            _validate_identifier(
                evidence_ref,
                "Evidence reference",
            )

            if evidence_ref in evidence_ref_ids:
                raise ValueError(
                    "Evidence references cannot contain duplicates."
                )

            evidence_ref_ids.add(evidence_ref)


@dataclass(frozen=True)
class QAPlan:
    """A structured QA proposal awaiting independent validation."""

    summary: str
    steps: tuple[QAPlanStep, ...]
    limitations: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _validate_text(self.summary, "Plan summary", 2_000)

        if not isinstance(self.steps, tuple):
            raise ValueError("Plan steps must be supplied as a tuple.")

        if len(self.steps) > MAX_PLAN_STEPS:
            raise ValueError(
                f"At most {MAX_PLAN_STEPS} plan steps are allowed."
            )

        step_ids = set()

        for step in self.steps:
            if type(step) is not QAPlanStep:
                raise ValueError(
                    "Every plan step must be an exact QAPlanStep instance."
                )

            if step.step_id in step_ids:
                raise ValueError(f"Duplicate plan step ID: {step.step_id}")

            step_ids.add(step.step_id)

        if not isinstance(self.limitations, tuple):
            raise ValueError("Plan limitations must be supplied as a tuple.")

        if len(self.limitations) > MAX_PLAN_LIMITATIONS:
            raise ValueError(
                f"At most {MAX_PLAN_LIMITATIONS} limitations are allowed."
            )

        for limitation in self.limitations:
            _validate_text(
                limitation,
                "Plan limitation",
                500,
            )

    def validate_against(self, request: AgentRequest) -> None:
        """Reject plans that cite evidence absent from the original request."""

        if type(request) is not AgentRequest:
            raise TypeError(
                "request must be an exact AgentRequest instance."
            )

        supplied_evidence_ids = {
            item.evidence_id
            for item in request.evidence
        }

        for step in self.steps:
            unknown_refs = (
                set(step.evidence_refs) - supplied_evidence_ids
            )

            if unknown_refs:
                raise ValueError(
                    f"Plan step '{step.step_id}' references evidence "
                    "that was not supplied in the agent request."
                )
