
import pytest

from framework.agents.external_data import (
    ExternalDataPreparation,
    prepare_external_request,
    restore_local_plan,
)
from framework.agents.models import (
    AgentEvidence,
    AgentRequest,
    QAPlan,
    QAPlanStep,
)


def _make_request():
    return AgentRequest(
        objective="Investigate authentication failure",
        evidence=(
            AgentEvidence(
                evidence_id="knowledge:chunk-001",
                source_type="knowledge",
                source_path="internal/security/authentication.md",
                start_line=10,
                end_line=20,
                content="Authentication requires a valid token.",
            ),
            AgentEvidence(
                evidence_id="repository:file-001",
                source_type="repository",
                source_path="framework/auth/client.py",
                start_line=5,
                end_line=15,
                content="password=secret123",
            ),
        ),
        repository_revision="private-revision-123",
        constraints=("api_key=private-key-456",),
    )


def test_redacts_credentials_from_objective_evidence_and_constraints():
    request = AgentRequest(
        objective="Investigate password=objective-secret",
        evidence=(
            AgentEvidence(
                evidence_id="repository:file-001",
                source_type="repository",
                source_path="framework/auth/client.py",
                start_line=1,
                end_line=2,
                content="api_key=evidence-secret",
            ),
        ),
        constraints=("token=constraint-secret",),
    )

    result = prepare_external_request(request)
    sanitized = result.request

    assert "objective-secret" not in sanitized.objective
    assert "evidence-secret" not in sanitized.evidence[0].content
    assert "constraint-secret" not in sanitized.constraints[0]

    assert "[REDACTED]" in sanitized.objective
    assert "[REDACTED]" in sanitized.evidence[0].content
    assert "[REDACTED]" in sanitized.constraints[0]


def test_does_not_modify_original_request():
    request = _make_request()

    original_objective = request.objective
    original_evidence = request.evidence
    original_revision = request.repository_revision
    original_constraints = request.constraints

    prepare_external_request(request)

    assert request.objective == original_objective
    assert request.evidence == original_evidence
    assert request.repository_revision == original_revision
    assert request.constraints == original_constraints


def test_replaces_local_source_paths_with_neutral_references():
    request = _make_request()

    result = prepare_external_request(request)

    external_paths = tuple(
        evidence.source_path
        for evidence in result.request.evidence
    )

    assert external_paths == (
        "external/knowledge/source-0001",
        "external/repository/source-0001",
    )

    assert "internal/security/authentication.md" not in external_paths
    assert "framework/auth/client.py" not in external_paths


def test_replaces_evidence_ids_and_neutralizes_line_references():
    request = _make_request()

    result = prepare_external_request(request)

    assert tuple(
        evidence.evidence_id
        for evidence in result.request.evidence
    ) == (
        "external-evidence-0001",
        "external-evidence-0002",
    )

    assert result.evidence_id_map == (
        ("external-evidence-0001", "knowledge:chunk-001"),
        ("external-evidence-0002", "repository:file-001"),
    )

    assert tuple(
        (evidence.start_line, evidence.end_line)
        for evidence in result.request.evidence
    ) == (
        (1, 1),
        (1, 1),
    )

    # Original local evidence must retain its precise line references.
    assert tuple(
        (evidence.start_line, evidence.end_line)
        for evidence in request.evidence
    ) == (
        (10, 20),
        (5, 15),
    )

def test_excludes_repository_revision():
    request = _make_request()

    result = prepare_external_request(request)

    assert result.request.repository_revision is None
    assert "private-revision-123" not in repr(result.request)

def test_external_request_preserves_constraints_count():
    request = _make_request()

    result = prepare_external_request(request)

    assert len(result.request.constraints) == len(request.constraints)


def test_rejects_invalid_request_type():
    with pytest.raises(
        TypeError,
        match="Request must be an exact AgentRequest instance.",
    ):
        prepare_external_request(None)


def test_preserves_harmless_content():
    request = AgentRequest(
        objective="Check the checkout workflow",
        evidence=(
            AgentEvidence(
                evidence_id="repository:file-002",
                source_type="repository",
                source_path="framework/checkout.py",
                start_line=1,
                end_line=3,
                content="def checkout():\n    return True",
            ),
        ),
    )

    result = prepare_external_request(request)

    assert result.request.objective == request.objective
    assert result.request.evidence[0].content == (
        request.evidence[0].content
    )

def test_neutralizes_evidence_id_containing_configured_secret(monkeypatch):
    monkeypatch.setenv(
        "PRAMAN_REDACT_VALUES",
        "private-secret-987",
    )

    request = AgentRequest(
        objective="Review repository security.",
        evidence=(
            AgentEvidence(
                evidence_id="repo-private-secret-987",
                source_type="repository",
                source_path="src/security.py",
                start_line=1,
                end_line=2,
                content="Authentication check.",
            ),
        ),
    )

    result = prepare_external_request(request)

    external_id = result.request.evidence[0].evidence_id

    assert external_id == "external-evidence-0001"
    assert "private-secret-987" not in external_id
    assert result.evidence_id_map == (
        ("external-evidence-0001", "repo-private-secret-987"),
    )


def test_restores_provider_plan_evidence_references():
    request = _make_request()
    preparation = prepare_external_request(request)

    external_plan = QAPlan(
        summary="Provider-generated QA plan.",
        steps=(
            QAPlanStep(
                step_id="step-1",
                step_type="manual_test",
                title="Review authentication",
                description="Review the supplied authentication evidence.",
                rationale="The evidence describes authentication behaviour.",
                expected_result="Authentication behaviour is verified.",
                priority="high",
                evidence_refs=("external-evidence-0001",),
            ),
            QAPlanStep(
                step_id="step-2",
                step_type="inspection",
                title="Inspect repository evidence",
                description="Inspect the supplied repository evidence.",
                rationale="The evidence identifies implementation details.",
                expected_result="The implementation is understood.",
                priority="medium",
                evidence_refs=("external-evidence-0002",),
            ),
        ),
        limitations=("Provider output requires human review.",),
    )

    restored = restore_local_plan(external_plan, preparation)

    assert restored.steps[0].evidence_refs == ("knowledge:chunk-001",)
    assert restored.steps[1].evidence_refs == ("repository:file-001",)
    assert restored.summary == external_plan.summary
    assert restored.limitations == external_plan.limitations

    restored.validate_against(request)


def test_rejects_unknown_external_evidence_reference():
    request = _make_request()
    preparation = prepare_external_request(request)

    invalid_plan = QAPlan(
        summary="Invalid provider plan.",
        steps=(
            QAPlanStep(
                step_id="step-1",
                step_type="manual_test",
                title="Review unknown evidence",
                description="This plan references unknown evidence.",
                rationale="The reference was not supplied to the provider.",
                expected_result="The unknown reference is rejected.",
                priority="high",
                evidence_refs=("external-evidence-9999",),
            ),
        ),
    )

    with pytest.raises(ValueError, match="unknown external evidence ID"):
        restore_local_plan(invalid_plan, preparation)


def test_rejects_incomplete_evidence_id_mapping():
    request = _make_request()
    preparation = prepare_external_request(request)

    invalid_preparation = ExternalDataPreparation(
        request=preparation.request,
        evidence_id_map=preparation.evidence_id_map[:1],
    )

    plan = QAPlan(
        summary="Test plan.",
        steps=(
            QAPlanStep(
                step_id="step-1",
                step_type="inspection",
                title="Inspect authentication",
                description="Inspect the supplied authentication evidence.",
                rationale="Authentication requires verification.",
                expected_result="Authentication behaviour is understood.",
                priority="high",
                evidence_refs=("external-evidence-0001",),
            ),
        ),
    )

    with pytest.raises(
        ValueError,
        match="do not match the sanitized request",
    ):
        restore_local_plan(plan, invalid_preparation)


def test_rejects_duplicate_original_evidence_ids():
    request = _make_request()
    preparation = prepare_external_request(request)

    invalid_preparation = ExternalDataPreparation(
        request=preparation.request,
        evidence_id_map=(
            ("external-evidence-0001", "knowledge:chunk-001"),
            ("external-evidence-0002", "knowledge:chunk-001"),
        ),
    )

    plan = QAPlan(
        summary="Test plan.",
        steps=(
            QAPlanStep(
                step_id="step-1",
                step_type="inspection",
                title="Inspect authentication",
                description="Inspect the supplied authentication evidence.",
                rationale="Authentication requires verification.",
                expected_result="Authentication behaviour is understood.",
                priority="high",
                evidence_refs=("external-evidence-0001",),
            ),
        ),
    )

    with pytest.raises(
        ValueError,
        match="Original evidence ID mapping contains duplicates",
    ):
        restore_local_plan(plan, invalid_preparation)


def test_rejects_mapping_for_unknown_sanitized_evidence():
    request = _make_request()
    preparation = prepare_external_request(request)

    invalid_preparation = ExternalDataPreparation(
        request=preparation.request,
        evidence_id_map=(
            ("external-evidence-0001", "knowledge:chunk-001"),
            ("external-evidence-9999", "repository:file-001"),
        ),
    )

    plan = QAPlan(
        summary="Test plan.",
        steps=(
            QAPlanStep(
                step_id="step-1",
                step_type="inspection",
                title="Inspect authentication",
                description="Inspect the supplied authentication evidence.",
                rationale="Authentication requires verification.",
                expected_result="Authentication behaviour is understood.",
                priority="high",
                evidence_refs=("external-evidence-0001",),
            ),
        ),
    )

    with pytest.raises(
        ValueError,
        match="do not match the sanitized request",
    ):
        restore_local_plan(plan, invalid_preparation)


def test_rejects_empty_external_evidence_id_mapping():
    preparation = prepare_external_request(_make_request())

    invalid_preparation = ExternalDataPreparation(
        request=preparation.request,
        evidence_id_map=(
            ("", "knowledge:chunk-001"),
            ("external-evidence-0002", "repository:file-001"),
        ),
    )

    plan = QAPlan(
        summary="Test plan.",
        steps=(),
    )

    with pytest.raises(
        ValueError,
        match="must not contain empty IDs",
    ):
        restore_local_plan(plan, invalid_preparation)


def test_rejects_whitespace_only_original_evidence_id_mapping():
    preparation = prepare_external_request(_make_request())

    invalid_preparation = ExternalDataPreparation(
        request=preparation.request,
        evidence_id_map=(
            ("external-evidence-0001", "   "),
            ("external-evidence-0002", "repository:file-001"),
        ),
    )

    plan = QAPlan(
        summary="Test plan.",
        steps=(),
    )

    with pytest.raises(
        ValueError,
        match="must not contain empty IDs",
    ):
        restore_local_plan(plan, invalid_preparation)