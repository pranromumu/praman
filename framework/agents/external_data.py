
"""Privacy boundary for preparing agent requests for external AI providers.

Credential redaction is best-effort. It does not guarantee detection of all
secrets, personal information, or confidential business information.
"""

from dataclasses import dataclass

from framework.agents.models import (
    AgentEvidence,
    AgentRequest,
    QAPlan,
    QAPlanStep,
)
from framework.reporting.redaction import redact_sensitive_data


@dataclass(frozen=True)
class ExternalDataPreparation:
    """Sanitized provider request and local-only evidence ID mapping."""

    request: AgentRequest

    # (external_evidence_id, original_local_evidence_id)
    evidence_id_map: tuple[tuple[str, str], ...]


def prepare_external_request(
    request: AgentRequest,
) -> ExternalDataPreparation:
    """Create a sanitized copy of an agent request for external transmission.

    The original request is never modified.

    Evidence IDs and source paths are replaced with neutral identifiers.
    Original evidence IDs remain available only in the local mapping.

    Repository revisions are deliberately excluded.

    Redaction is best-effort and must not be treated as a complete privacy
    or data-loss-prevention guarantee.
    """
    if type(request) is not AgentRequest:
        raise TypeError(
            "Request must be an exact AgentRequest instance."
        )

    sanitized_evidence = []
    evidence_id_map = []

    source_counters = {
        "knowledge": 0,
        "repository": 0,
    }

    for index, evidence in enumerate(request.evidence, start=1):
        if type(evidence) is not AgentEvidence:
            raise TypeError(
                "Request evidence must contain exact AgentEvidence instances."
            )

        source_counters[evidence.source_type] += 1

        external_id = f"external-evidence-{index:04d}"

        external_path = (
            f"external/{evidence.source_type}/"
            f"source-{source_counters[evidence.source_type]:04d}"
        )

        sanitized_evidence.append(
            AgentEvidence(
                evidence_id=external_id,
                source_type=evidence.source_type,
                source_path=external_path,
                start_line=1,
                end_line=1,
                content=redact_sensitive_data(evidence.content),
            )
        )

        evidence_id_map.append(
            (external_id, evidence.evidence_id)
        )

    sanitized_request = AgentRequest(
        objective=redact_sensitive_data(request.objective),
        evidence=tuple(sanitized_evidence),
        repository_revision=None,
        constraints=tuple(
            redact_sensitive_data(constraint)
            for constraint in request.constraints
        ),
    )

    return ExternalDataPreparation(
        request=sanitized_request,
        evidence_id_map=tuple(evidence_id_map),
    )


def restore_local_plan(
    plan: QAPlan,
    preparation: ExternalDataPreparation,
) -> QAPlan:
    """Restore provider evidence references using validated local mappings.

    Every external evidence ID must correspond to an item in the
    sanitized request, and every sanitized item must have exactly one
    mapping to a unique, valid local evidence ID.
    """
    if type(plan) is not QAPlan:
        raise TypeError("plan must be an exact QAPlan instance.")

    if type(preparation) is not ExternalDataPreparation:
        raise TypeError(
            "preparation must be an exact ExternalDataPreparation instance."
        )

    if type(preparation.request) is not AgentRequest:
        raise TypeError(
            "preparation.request must be an exact AgentRequest instance."
        )

    mappings = preparation.evidence_id_map

    if type(mappings) is not tuple:
        raise TypeError("Evidence ID mappings must be a tuple.")

    sanitized_ids = set()

    for evidence in preparation.request.evidence:
        if type(evidence) is not AgentEvidence:
            raise TypeError(
                "Sanitized request evidence must contain exact "
                "AgentEvidence instances."
            )

        sanitized_ids.add(evidence.evidence_id)

    evidence_id_map = {}

    for mapping in mappings:
        if (
            type(mapping) is not tuple
            or len(mapping) != 2
            or any(type(value) is not str for value in mapping)
        ):
            raise ValueError("Evidence ID mapping is malformed.")


        external_id, original_id = mapping

        if not external_id.strip() or not original_id.strip():
            raise ValueError(
                "Evidence ID mapping must not contain empty IDs."
            )

        if external_id in evidence_id_map:
            raise ValueError(
                "External evidence ID mapping contains duplicates."
            )

        if original_id in evidence_id_map.values():
            raise ValueError(
                "Original evidence ID mapping contains duplicates."
            )

        evidence_id_map[external_id] = original_id

    if set(evidence_id_map) != sanitized_ids:
        raise ValueError(
            "Evidence ID mappings do not match the sanitized request."
        )

    restored_steps = []

    for step in plan.steps:
        restored_refs = []

        for external_ref in step.evidence_refs:
            original_ref = evidence_id_map.get(external_ref)

            if original_ref is None:
                raise ValueError(
                    f"Plan step '{step.step_id}' references an unknown "
                    "external evidence ID."
                )

            restored_refs.append(original_ref)

        restored_steps.append(
            QAPlanStep(
                step_id=step.step_id,
                step_type=step.step_type,
                title=step.title,
                description=step.description,
                rationale=step.rationale,
                expected_result=step.expected_result,
                priority=step.priority,
                evidence_refs=tuple(restored_refs),
            )
        )

    return QAPlan(
        summary=plan.summary,
        steps=tuple(restored_steps),
        limitations=plan.limitations,
    )
