
"""Security policy tests for the PRAMAN AI QA Agent."""

from dataclasses import FrozenInstanceError

import pytest

from framework.agents.models import AgentEvidence
from framework.agents.policies import AgentPolicy


def make_evidence(
    evidence_id="repository:example",
    source_type="repository",
    source_path="src/example.py",
):
    """Create valid evidence for policy tests."""

    return AgentEvidence(
        evidence_id=evidence_id,
        source_type=source_type,
        source_path=source_path,
        start_line=1,
        end_line=2,
        content="Example evidence content.",
    )


def test_all_external_permissions_are_disabled_by_default():
    policy = AgentPolicy()

    assert policy.allow_external_ai is False
    assert policy.allow_external_repository_data is False
    assert policy.allow_external_knowledge_data is False


def test_default_policy_rejects_external_request():
    policy = AgentPolicy()
    evidence = (make_evidence(),)

    with pytest.raises(PermissionError, match="External AI access"):
        policy.validate_external_request(evidence)


def test_external_ai_permission_does_not_authorize_repository_data():
    policy = AgentPolicy(
        allow_external_ai=True,
    )

    with pytest.raises(
        PermissionError,
        match="repository evidence",
    ):
        policy.validate_external_request((make_evidence(),))


def test_external_ai_permission_does_not_authorize_knowledge_data():
    policy = AgentPolicy(
        allow_external_ai=True,
    )

    evidence = make_evidence(
        evidence_id="knowledge:requirements",
        source_type="knowledge",
        source_path="docs/requirements.md",
    )

    with pytest.raises(
        PermissionError,
        match="knowledge evidence",
    ):
        policy.validate_external_request((evidence,))


def test_repository_data_requires_independent_permission():
    policy = AgentPolicy(
        allow_external_ai=True,
        allow_external_repository_data=True,
    )

    policy.validate_external_request((make_evidence(),))


def test_knowledge_data_requires_independent_permission():
    policy = AgentPolicy(
        allow_external_ai=True,
        allow_external_knowledge_data=True,
    )

    evidence = make_evidence(
        evidence_id="knowledge:requirements",
        source_type="knowledge",
        source_path="docs/requirements.md",
    )

    policy.validate_external_request((evidence,))


def test_mixed_evidence_requires_both_data_permissions():
    repository_evidence = make_evidence()

    knowledge_evidence = make_evidence(
        evidence_id="knowledge:requirements",
        source_type="knowledge",
        source_path="docs/requirements.md",
    )

    evidence = (repository_evidence, knowledge_evidence)

    policy = AgentPolicy(
        allow_external_ai=True,
        allow_external_repository_data=True,
    )

    with pytest.raises(
        PermissionError,
        match="knowledge evidence",
    ):
        policy.validate_external_request(evidence)


def test_mixed_evidence_is_allowed_when_all_permissions_are_enabled():
    evidence = (
        make_evidence(),
        make_evidence(
            evidence_id="knowledge:requirements",
            source_type="knowledge",
            source_path="docs/requirements.md",
        ),
    )

    policy = AgentPolicy(
        allow_external_ai=True,
        allow_external_repository_data=True,
        allow_external_knowledge_data=True,
    )

    policy.validate_external_request(evidence)


def test_external_ai_disabled_even_when_data_permissions_are_enabled():
    policy = AgentPolicy(
        allow_external_repository_data=True,
        allow_external_knowledge_data=True,
    )

    with pytest.raises(PermissionError, match="External AI access"):
        policy.validate_external_request((make_evidence(),))


@pytest.mark.parametrize(
    "field",
    [
        "allow_external_ai",
        "allow_external_repository_data",
        "allow_external_knowledge_data",
    ],
)
@pytest.mark.parametrize("invalid_value", [1, 0, "true", None])
def test_policy_rejects_non_boolean_permissions(field, invalid_value):
    with pytest.raises(TypeError, match="must be a boolean"):
        AgentPolicy(**{field: invalid_value})


def test_policy_rejects_non_tuple_evidence():
    policy = AgentPolicy(allow_external_ai=True)

    with pytest.raises(TypeError, match="must be a tuple"):
        policy.validate_external_request([])


def test_policy_rejects_invalid_evidence_items():
    policy = AgentPolicy(allow_external_ai=True)

    with pytest.raises(TypeError, match="AgentEvidence"):
        policy.validate_external_request(("untrusted evidence",))


def test_policy_is_immutable():
    policy = AgentPolicy()

    with pytest.raises(FrozenInstanceError):
        policy.allow_external_ai = True


def test_empty_evidence_requires_external_ai_permission():
    denied_policy = AgentPolicy()

    with pytest.raises(PermissionError, match="External AI access"):
        denied_policy.validate_external_request(())

    allowed_policy = AgentPolicy(allow_external_ai=True)

    allowed_policy.validate_external_request(())
