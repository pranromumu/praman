
"""Immutable approval contracts and canonical fingerprints for PRAMAN.

These models describe approval requests and decisions. They do not
authenticate users, authorize execution, or execute repository code.

Approval fingerprints bind the exact validated request and QA plan.
They are integrity identifiers, not authentication credentials.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import re
from uuid import UUID

from framework.agents.models import (
    AgentEvidence,
    AgentRequest,
    QAPlan,
    QAPlanStep,
)


_FINGERPRINT_PATTERN = re.compile(r"^[0-9a-f]{64}$")
_GIT_REVISION_PATTERN = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")

MAX_REPOSITORY_ID_LENGTH = 256
MAX_POLICY_VERSION_LENGTH = 64
MAX_APPROVER_SUBJECT_LENGTH = 256
MAX_IDENTITY_PROVIDER_LENGTH = 128
MAX_DECISION_REASON_LENGTH = 1000


def _require_nonempty_string(value: object, name: str, maximum: int) -> None:
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a string.")
    if not value or not value.strip():
        raise ValueError(f"{name} must not be empty.")
    if len(value) > maximum:
        raise ValueError(f"{name} exceeds the maximum length of {maximum}.")


def _require_fingerprint(value: object, name: str) -> None:
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a string.")
    if not _FINGERPRINT_PATTERN.fullmatch(value):
        raise ValueError(f"{name} must be a lowercase SHA-256 fingerprint.")


def _require_uuid(value: object, name: str) -> None:
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a string.")
    try:
        parsed = UUID(value)
    except (ValueError, AttributeError) as exc:
        raise ValueError(f"{name} must be a valid UUID.") from exc
    if str(parsed) != value:
        raise ValueError(f"{name} must use canonical lowercase UUID format.")


def _require_utc_datetime(value: object, name: str) -> None:
    if not isinstance(value, datetime):
        raise TypeError(f"{name} must be a datetime.")
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware.")
    if value.utcoffset() != timezone.utc.utcoffset(value):
        raise ValueError(f"{name} must use UTC.")


def _canonical_json_fingerprint(payload: dict) -> str:
    """Return a deterministic SHA-256 fingerprint for validated JSON data."""
    try:
        encoded = json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError, UnicodeEncodeError) as exc:
        raise ValueError("Unable to create a canonical fingerprint.") from exc

    return hashlib.sha256(encoded).hexdigest()



def fingerprint_agent_request(request: AgentRequest) -> str:
    """Fingerprint every meaningful field in a validated AgentRequest."""
    request = _validated_agent_request(request)

    evidence = []
    for item in request.evidence:
        evidence.append(
            {
                "evidence_id": item.evidence_id,
                "source_type": item.source_type,
                "source_path": item.source_path,
                "start_line": item.start_line,
                "end_line": item.end_line,
                "content": item.content,
            }
        )

    payload = {
        "objective": request.objective,
        "repository_revision": request.repository_revision,
        "constraints": list(request.constraints),
        "evidence": evidence,
    }
    return _canonical_json_fingerprint(payload)



def fingerprint_qa_plan(plan: QAPlan) -> str:
    """Fingerprint every meaningful field in a validated QAPlan."""
    plan = _validated_qa_plan(plan)

    steps = []
    for step in plan.steps:
        steps.append(
            {
                "step_id": step.step_id,
                "step_type": step.step_type,
                "title": step.title,
                "description": step.description,
                "rationale": step.rationale,
                "expected_result": step.expected_result,
                "priority": step.priority,
                "evidence_refs": list(step.evidence_refs),
            }
        )

    payload = {
        "summary": plan.summary,
        "steps": steps,
        "limitations": list(plan.limitations),
    }
    return _canonical_json_fingerprint(payload)


@dataclass(frozen=True)
class ApprovalRequest:
    """Immutable binding between a proposed plan and its execution scope."""

    request_id: str
    request_fingerprint: str
    plan_fingerprint: str
    repository_fingerprint: str
    repository_revision: str
    execution_manifest_fingerprint: str
    policy_version: str
    created_at: datetime
    expires_at: datetime

    def __post_init__(self) -> None:
        _require_uuid(self.request_id, "request_id")
        _require_fingerprint(self.request_fingerprint, "request_fingerprint")
        _require_fingerprint(self.plan_fingerprint, "plan_fingerprint")
        _require_fingerprint(
            self.repository_fingerprint,
            "repository_fingerprint",
        )
        _require_fingerprint(
            self.execution_manifest_fingerprint,
            "execution_manifest_fingerprint",
        )

        if not isinstance(self.repository_revision, str):
            raise TypeError("repository_revision must be a string.")
        if not _GIT_REVISION_PATTERN.fullmatch(self.repository_revision):
            raise ValueError(
                "repository_revision must be a full lowercase Git commit hash."
            )

        _require_nonempty_string(
            self.policy_version,
            "policy_version",
            MAX_POLICY_VERSION_LENGTH,
        )
        _require_utc_datetime(self.created_at, "created_at")
        _require_utc_datetime(self.expires_at, "expires_at")

        if self.expires_at <= self.created_at:
            raise ValueError("expires_at must be later than created_at.")


@dataclass(frozen=True)
class ApprovalDecision:
    """A human decision associated with an approval request."""

    decision: str
    decided_at: datetime
    reason: str = ""

    def __post_init__(self) -> None:
        if type(self.decision) is not str:
            raise TypeError("decision must be a string.")

        if self.decision not in ("approved", "rejected"):
            raise ValueError("decision must be 'approved' or 'rejected'.")

        _require_utc_datetime(self.decided_at, "decided_at")

        if not isinstance(self.reason, str):
            raise TypeError("reason must be a string.")
        if len(self.reason) > MAX_DECISION_REASON_LENGTH:
            raise ValueError(
                "reason exceeds the maximum length of "
                f"{MAX_DECISION_REASON_LENGTH}."
            )


@dataclass(frozen=True)
class ApprovalRecord:
    """Immutable record of a decision and the identity assertion used.

    approver_subject and identity_provider are descriptive identity
    metadata. These strings do not authenticate the approver by themselves.
    A trusted identity provider must validate the principal before an
    ApprovalRecord is created or accepted by the approval engine.
    """

    record_id: str
    approval_request: ApprovalRequest
    decision: ApprovalDecision
    approver_subject: str
    identity_provider: str

    def __post_init__(self) -> None:
        _require_uuid(self.record_id, "record_id")

        if type(self.approval_request) is not ApprovalRequest:
            raise TypeError(
                "approval_request must be an exact ApprovalRequest instance."
            )
        if type(self.decision) is not ApprovalDecision:
            raise TypeError(
                "decision must be an exact ApprovalDecision instance."
            )

        _require_nonempty_string(
            self.approver_subject,
            "approver_subject",
            MAX_APPROVER_SUBJECT_LENGTH,
        )
        _require_nonempty_string(
            self.identity_provider,
            "identity_provider",
            MAX_IDENTITY_PROVIDER_LENGTH,
        )


def _validated_agent_request(request: AgentRequest) -> AgentRequest:
    """Reconstruct an agent request and all nested evidence defensively."""
    if type(request) is not AgentRequest:
        raise TypeError("request must be an exact AgentRequest instance.")

    if type(request.evidence) is not tuple:
        raise ValueError("Evidence must be supplied as a tuple.")

    if type(request.constraints) is not tuple:
        raise ValueError("Constraints must be supplied as a tuple.")

    evidence = []

    for item in request.evidence:
        if type(item) is not AgentEvidence:
            raise ValueError(
                "Every evidence item must be an exact AgentEvidence."
            )

        evidence.append(
            AgentEvidence(
                evidence_id=item.evidence_id,
                source_type=item.source_type,
                source_path=item.source_path,
                start_line=item.start_line,
                end_line=item.end_line,
                content=item.content,
            )
        )

    return AgentRequest(
        objective=request.objective,
        evidence=tuple(evidence),
        repository_revision=request.repository_revision,
        constraints=request.constraints,
    )


def _validated_qa_plan(plan: QAPlan) -> QAPlan:
    """Reconstruct a QA plan and all nested steps defensively."""
    if type(plan) is not QAPlan:
        raise TypeError("plan must be an exact QAPlan instance.")

    if type(plan.steps) is not tuple:
        raise ValueError("Plan steps must be supplied as a tuple.")

    if type(plan.limitations) is not tuple:
        raise ValueError("Plan limitations must be supplied as a tuple.")

    steps = []

    for step in plan.steps:
        if type(step) is not QAPlanStep:
            raise ValueError(
                "Every plan step must be an exact QAPlanStep."
            )

        if type(step.evidence_refs) is not tuple:
            raise ValueError(
                "Evidence references must be supplied as a tuple."
            )

        steps.append(
            QAPlanStep(
                step_id=step.step_id,
                step_type=step.step_type,
                title=step.title,
                description=step.description,
                rationale=step.rationale,
                expected_result=step.expected_result,
                priority=step.priority,
                evidence_refs=step.evidence_refs,
            )
        )

    return QAPlan(
        summary=plan.summary,
        steps=tuple(steps),
        limitations=plan.limitations,
    )

def validated_approval_request(
    request: ApprovalRequest,
) -> ApprovalRequest:
    """Return a reconstructed approval request after revalidation."""
    if type(request) is not ApprovalRequest:
        raise TypeError("request must be an exact ApprovalRequest.")

    return ApprovalRequest(
        request_id=request.request_id,
        request_fingerprint=request.request_fingerprint,
        plan_fingerprint=request.plan_fingerprint,
        repository_fingerprint=request.repository_fingerprint,
        repository_revision=request.repository_revision,
        execution_manifest_fingerprint=(
            request.execution_manifest_fingerprint
        ),
        policy_version=request.policy_version,
        created_at=request.created_at,
        expires_at=request.expires_at,
    )


def validated_approval_decision(
    decision: ApprovalDecision,
) -> ApprovalDecision:
    """Return a reconstructed approval decision after revalidation."""
    if type(decision) is not ApprovalDecision:
        raise TypeError("decision must be an exact ApprovalDecision.")

    return ApprovalDecision(
        decision=decision.decision,
        decided_at=decision.decided_at,
        reason=decision.reason,
    )


def validated_approval_record(
    record: ApprovalRecord,
) -> ApprovalRecord:
    """Reconstruct an approval record and revalidate all nested models."""
    if type(record) is not ApprovalRecord:
        raise TypeError("record must be an exact ApprovalRecord.")

    return ApprovalRecord(
        record_id=record.record_id,
        approval_request=validated_approval_request(
            record.approval_request
        ),
        decision=validated_approval_decision(record.decision),
        approver_subject=record.approver_subject,
        identity_provider=record.identity_provider,
    )
