
"""Tests for normalized AI QA agent evidence context."""

from dataclasses import FrozenInstanceError

import pytest
import hashlib

from framework.agents.context import (
    AgentContext,
    build_agent_context,
    knowledge_result_to_evidence,
    repository_inspection_to_evidence,
)
from framework.knowledge.chunking import KnowledgeChunk
from framework.knowledge.retrieval import RetrievalResult
from framework.repository.models import RepositoryInspection


def make_knowledge_result(
    chunk_id="chunk-abc123",
    source_path="docs/qa-strategy.md",
    content="Verify authentication behavior.",
    start_line=10,
    end_line=15,
    score=1.25,
):
    chunk = KnowledgeChunk(
        chunk_id=chunk_id,
        source_path=source_path,
        content=content,
        start_line=start_line,
        end_line=end_line,
        chunk_index=0,
    )

    return RetrievalResult(
        chunk=chunk,
        score=score,
    )


def make_repository_inspection(
    relative_path="framework/auth.py",
    content="def authenticate():\n    return True\n",
):
    return RepositoryInspection(
        relative_path=relative_path,
        content=content,
        line_count=len(content.splitlines()),
        size_bytes=len(content.encode("utf-8")),
    )


class TestKnowledgeResultConversion:
    def test_preserves_knowledge_chunk_identity(self):
        result = make_knowledge_result()

        evidence = knowledge_result_to_evidence(result)

        assert evidence.evidence_id == "knowledge:chunk-abc123"
        assert evidence.source_type == "knowledge"
        assert evidence.source_path == "docs/qa-strategy.md"

    def test_preserves_original_line_range(self):
        result = make_knowledge_result(
            start_line=20,
            end_line=35,
        )

        evidence = knowledge_result_to_evidence(result)

        assert evidence.start_line == 20
        assert evidence.end_line == 35

    def test_preserves_original_content(self):
        content = "Authentication must reject invalid credentials."

        evidence = knowledge_result_to_evidence(
            make_knowledge_result(content=content)
        )

        assert evidence.content == content

    def test_does_not_use_relevance_score_as_confidence(self):
        result = make_knowledge_result(score=99.5)

        evidence = knowledge_result_to_evidence(result)

        assert not hasattr(evidence, "confidence")
        assert not hasattr(evidence, "score")

    def test_rejects_wrong_input_type(self):
        with pytest.raises(TypeError):
            knowledge_result_to_evidence("not a retrieval result")

    def test_rejects_retrieval_result_subclass(self):
        class CustomRetrievalResult(RetrievalResult):
            pass

        result = CustomRetrievalResult(
            chunk=make_knowledge_result().chunk,
            score=1.0,
        )

        with pytest.raises(TypeError, match="exact RetrievalResult"):
            knowledge_result_to_evidence(result)

    def test_rejects_knowledge_chunk_subclass(self):
        class CustomKnowledgeChunk(KnowledgeChunk):
            pass

        result = make_knowledge_result()
        custom_chunk = CustomKnowledgeChunk(
            chunk_id=result.chunk.chunk_id,
            source_path=result.chunk.source_path,
            content=result.chunk.content,
            start_line=result.chunk.start_line,
            end_line=result.chunk.end_line,
            chunk_index=result.chunk.chunk_index,
        )

        custom_result = RetrievalResult(
            chunk=custom_chunk,
            score=result.score,
        )

        with pytest.raises(TypeError, match="exact KnowledgeChunk"):
            knowledge_result_to_evidence(custom_result)

    def test_rejects_empty_chunk_id(self):
        result = make_knowledge_result(chunk_id="")

        with pytest.raises(ValueError, match="chunk ID"):
            knowledge_result_to_evidence(result)

    def test_rejects_empty_source_path(self):
        result = make_knowledge_result(source_path="")

        with pytest.raises(ValueError, match="source path"):
            knowledge_result_to_evidence(result)

    def test_rejects_non_string_content(self):
        result = make_knowledge_result()
        object.__setattr__(result.chunk, "content", None)

        with pytest.raises(ValueError, match="content"):
            knowledge_result_to_evidence(result)


    def test_rejects_invalid_knowledge_chunk_line_range(self):
        result = make_knowledge_result()

        object.__setattr__(result.chunk, "start_line", 0)

        with pytest.raises(ValueError, match="start line"):
            knowledge_result_to_evidence(result)

class TestRepositoryInspectionConversion:
    def test_converts_repository_inspection(self):
        inspection = make_repository_inspection()

        evidence = repository_inspection_to_evidence(inspection)

        assert evidence.source_type == "repository"
        assert evidence.source_path == "framework/auth.py"
        assert evidence.evidence_id.startswith("repository:")
        assert len(evidence.evidence_id) == 75

    def test_uses_one_based_line_numbers(self):
        inspection = make_repository_inspection(
            content="first line\nsecond line\nthird line\n"
        )

        evidence = repository_inspection_to_evidence(inspection)

        assert evidence.start_line == 1
        assert evidence.end_line == 3

    def test_preserves_repository_content(self):
        inspection = make_repository_inspection()

        evidence = repository_inspection_to_evidence(inspection)

        assert evidence.content == inspection.content

    def test_rejects_wrong_input_type(self):
        with pytest.raises(TypeError):
            repository_inspection_to_evidence("not an inspection")

    def test_rejects_repository_inspection_subclass(self):
        class CustomRepositoryInspection(RepositoryInspection):
            pass

        inspection = make_repository_inspection()

        custom_inspection = CustomRepositoryInspection(
            relative_path=inspection.relative_path,
            content=inspection.content,
            line_count=inspection.line_count,
            size_bytes=inspection.size_bytes,
        )

        with pytest.raises(
            TypeError,
            match="exact RepositoryInspection",
        ):
            repository_inspection_to_evidence(custom_inspection)

    def test_rejects_non_string_content(self):
        inspection = make_repository_inspection()
        object.__setattr__(inspection, "content", None)

        with pytest.raises(ValueError, match="content"):
            repository_inspection_to_evidence(inspection)

    def test_rejects_empty_repository_content(self):
        inspection = make_repository_inspection(content="")

        with pytest.raises(ValueError, match="Empty"):
            repository_inspection_to_evidence(inspection)


class TestAgentContext:
    def test_accepts_valid_context(self):
        evidence = knowledge_result_to_evidence(
            make_knowledge_result()
        )

        context = AgentContext(
            objective="Review authentication.",
            evidence=(evidence,),
        )

        assert context.objective == "Review authentication."
        assert len(context.evidence) == 1

    def test_rejects_empty_objective(self):
        with pytest.raises(ValueError):
            AgentContext(
                objective=" ",
                evidence=(),
            )
    def test_rejects_oversized_objective(self):
        with pytest.raises(ValueError):
            AgentContext(
                objective="x" * 2_001,
                evidence=(),
            )

    def test_rejects_non_tuple_evidence(self):
        with pytest.raises(ValueError):
            AgentContext(
                objective="Review authentication.",
                evidence=[],
            )

    def test_rejects_invalid_evidence_items(self):
        with pytest.raises(ValueError):
            AgentContext(
                objective="Review authentication.",
                evidence=("not evidence",),
            )

    def test_rejects_duplicate_evidence_ids(self):
        evidence = knowledge_result_to_evidence(
            make_knowledge_result()
        )

        with pytest.raises(ValueError, match="Duplicate"):
            AgentContext(
                objective="Review authentication.",
                evidence=(evidence, evidence),
            )

    def test_rejects_invalid_repository_revision(self):
        with pytest.raises(ValueError):
            AgentContext(
                objective="Review authentication.",
                evidence=(),
                repository_revision=" ",
            )

    def test_preserves_repository_revision(self):
        revision = "a" * 40

        context = AgentContext(
            objective="Review authentication.",
            evidence=(),
            repository_revision=revision,
        )

        assert context.repository_revision == revision

    def test_context_is_immutable(self):
        context = AgentContext(
            objective="Review authentication.",
            evidence=(),
        )

        with pytest.raises(FrozenInstanceError):
            context.objective = "Changed"


class TestBuildAgentContext:
    def test_builds_context_from_knowledge(self):
        result = make_knowledge_result()

        context = build_agent_context(
            objective="Review authentication.",
            knowledge_results=(result,),
        )

        assert len(context.evidence) == 1
        assert context.evidence[0].source_type == "knowledge"

    def test_builds_context_from_repository(self):
        inspection = make_repository_inspection()

        context = build_agent_context(
            objective="Review authentication.",
            repository_inspections=(inspection,),
        )

        assert len(context.evidence) == 1
        assert context.evidence[0].source_type == "repository"

    def test_combines_knowledge_and_repository_evidence(self):
        result = make_knowledge_result()
        inspection = make_repository_inspection()

        context = build_agent_context(
            objective="Review authentication.",
            knowledge_results=(result,),
            repository_inspections=(inspection,),
        )

        assert len(context.evidence) == 2
        assert context.evidence[0].source_type == "knowledge"
        assert context.evidence[1].source_type == "repository"

    def test_preserves_input_order_within_each_source(self):
        first = make_knowledge_result(
            chunk_id="first",
            source_path="docs/first.md",
        )
        second = make_knowledge_result(
            chunk_id="second",
            source_path="docs/second.md",
        )

        context = build_agent_context(
            objective="Review authentication.",
            knowledge_results=(first, second),
        )

        assert context.evidence[0].evidence_id == "knowledge:first"
        assert context.evidence[1].evidence_id == "knowledge:second"

    def test_preserves_repository_revision(self):
        revision = "b" * 40

        context = build_agent_context(
            objective="Review authentication.",
            repository_revision=revision,
        )

        assert context.repository_revision == revision

    def test_accepts_empty_evidence_collections(self):
        context = build_agent_context(
            objective="Review authentication.",
        )

        assert context.evidence == ()

    def test_rejects_non_tuple_knowledge_results(self):
        with pytest.raises(ValueError):
            build_agent_context(
                objective="Review authentication.",
                knowledge_results=[],
            )

    def test_rejects_non_tuple_repository_inspections(self):
        with pytest.raises(ValueError):
            build_agent_context(
                objective="Review authentication.",
                repository_inspections=[],
            )

    def test_rejects_too_many_input_items(self):
        results = tuple(
            make_knowledge_result(
                chunk_id=f"chunk-{index}",
            )
            for index in range(51)
        )
        with pytest.raises(ValueError, match="too many"):
            build_agent_context(
                objective="Review authentication.",
                knowledge_results=results,
            )

    def test_keeps_knowledge_and_repository_ids_distinct(self):
        knowledge = make_knowledge_result(
            chunk_id="same-id",
        )

        repository = make_repository_inspection(
            relative_path="docs/knowledge.md",
        )

        context = build_agent_context(
            objective="Review authentication.",
            knowledge_results=(knowledge,),
            repository_inspections=(repository,),
        )

        assert (
            context.evidence[0].evidence_id
            != context.evidence[1].evidence_id
        )

        assert context.evidence[0].evidence_id.startswith("knowledge:")
        assert context.evidence[1].evidence_id.startswith("repository:")

    def test_rejects_total_context_content_over_limit(self):
        content = "x" * 15_000

        results = tuple(
            make_knowledge_result(
                chunk_id=f"chunk-{index}",
                source_path=f"docs/file-{index}.md",
                content=content,
            )
            for index in range(9)
        )

        with pytest.raises(ValueError, match="total content limit"):
            build_agent_context(
                objective="Review authentication.",
                knowledge_results=results,
            )
