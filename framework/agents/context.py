
"""Normalized evidence context for the PRAMAN AI QA Agent.

This module converts already-retrieved knowledge and already-inspected
repository content into bounded, immutable agent evidence.

It does not discover files, inspect repositories, execute code, or
communicate with external providers.
"""

import hashlib
from dataclasses import dataclass

from framework.agents.models import (
    MAX_EVIDENCE_ITEMS,
    MAX_TOTAL_EVIDENCE_BYTES,
    AgentEvidence,
)
from framework.knowledge.chunking import KnowledgeChunk
from framework.knowledge.retrieval import RetrievalResult
from framework.repository.models import RepositoryInspection


MAX_CONTEXT_OBJECTIVE_LENGTH = 2_000
MAX_CONTEXT_EVIDENCE_ITEMS = MAX_EVIDENCE_ITEMS
MAX_CONTEXT_CONTENT_BYTES = MAX_TOTAL_EVIDENCE_BYTES


@dataclass(frozen=True)
class AgentContext:
    """A bounded, immutable collection of normalized QA evidence."""

    objective: str
    evidence: tuple[AgentEvidence, ...]
    repository_revision: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.objective, str):
            raise ValueError("Context objective must be a string.")

        if (
            not self.objective.strip()
            or len(self.objective) > MAX_CONTEXT_OBJECTIVE_LENGTH
        ):
            raise ValueError(
                "Context objective must be non-empty and within "
                "the supported length."
            )

        if not isinstance(self.evidence, tuple):
            raise ValueError("Context evidence must be a tuple.")

        if len(self.evidence) > MAX_CONTEXT_EVIDENCE_ITEMS:
            raise ValueError(
                "Context contains too many evidence items."
            )

        evidence_ids = set()
        total_content_bytes = 0

        for item in self.evidence:
            if type(item) is not AgentEvidence:
                raise ValueError(
                    "Context evidence must contain exact AgentEvidence objects."
                )

            if item.evidence_id in evidence_ids:
                raise ValueError(
                    f"Duplicate context evidence ID: {item.evidence_id}"
                )

            evidence_ids.add(item.evidence_id)
            total_content_bytes += len(item.content.encode("utf-8"))

        if total_content_bytes > MAX_CONTEXT_CONTENT_BYTES:
            raise ValueError(
                "Context evidence exceeds the total content limit."
            )

        if self.repository_revision is not None:
            if (
                not isinstance(self.repository_revision, str)
                or not self.repository_revision.strip()
                or len(self.repository_revision) > 128
            ):
                raise ValueError(
                    "Repository revision must be non-empty "
                    "and within 128 characters."
                )


def knowledge_result_to_evidence(
    result: RetrievalResult,
) -> AgentEvidence:
    """Convert one retrieved knowledge chunk into agent evidence."""

    if type(result) is not RetrievalResult:
        raise TypeError("result must be an exact RetrievalResult instance.")

    chunk = result.chunk

    if type(chunk) is not KnowledgeChunk:
        raise TypeError("result.chunk must be an exact KnowledgeChunk instance.")

    if not isinstance(chunk.chunk_id, str) or not chunk.chunk_id:
        raise ValueError("Knowledge chunk ID must be non-empty.")

    if not isinstance(chunk.source_path, str) or not chunk.source_path:
        raise ValueError("Knowledge source path must be non-empty.")

    if not isinstance(chunk.content, str):
        raise ValueError("Knowledge chunk content must be a string.")

    if (
        not isinstance(chunk.start_line, int)
        or isinstance(chunk.start_line, bool)
        or chunk.start_line < 1
    ):
        raise ValueError("Knowledge chunk start line must be positive.")

    if (
        not isinstance(chunk.end_line, int)
        or isinstance(chunk.end_line, bool)
        or chunk.end_line < chunk.start_line
    ):
        raise ValueError(
            "Knowledge chunk end line must be greater than or equal "
            "to its start line."
        )

    return AgentEvidence(
        evidence_id=f"knowledge:{chunk.chunk_id}",
        source_type="knowledge",
        source_path=chunk.source_path,
        start_line=chunk.start_line,
        end_line=chunk.end_line,
        content=chunk.content,
    )


def repository_inspection_to_evidence(
    inspection: RepositoryInspection,
) -> AgentEvidence:
    """Convert one inspected repository file into agent evidence."""

    if type(inspection) is not RepositoryInspection:
        raise TypeError(
            "inspection must be an exact RepositoryInspection instance."
        )

    if not isinstance(inspection.relative_path, str):
        raise ValueError("Repository path must be a string.")

    if not isinstance(inspection.content, str):
        raise ValueError("Repository content must be a string.")

    if not inspection.content:
        raise ValueError(
            "Empty repository inspections cannot become evidence."
        )

    line_count = len(inspection.content.splitlines())

    if line_count < 1:
        raise ValueError(
            "Repository inspection must contain at least one line."
        )

    identity = (
        f"{inspection.relative_path}:1-{line_count}:"
        f"{inspection.content}"
    )

    digest = hashlib.sha256(
        identity.encode("utf-8")
    ).hexdigest()

    return AgentEvidence(
        evidence_id=f"repository:{digest}",
        source_type="repository",
        source_path=inspection.relative_path,
        start_line=1,
        end_line=line_count,
        content=inspection.content,
    )


def build_agent_context(
    objective: str,
    knowledge_results: tuple[RetrievalResult, ...] = (),
    repository_inspections: tuple[RepositoryInspection, ...] = (),
    repository_revision: str | None = None,
) -> AgentContext:
    """Build a bounded context from supplied, pre-inspected evidence.

    Inputs are explicitly supplied tuples. This function does not
    retrieve additional knowledge or inspect additional repository files.

    Knowledge evidence is placed before repository evidence. Input order
    is preserved within each source collection.
    """

    if not isinstance(knowledge_results, tuple):
        raise ValueError("Knowledge results must be supplied as a tuple.")

    if not isinstance(repository_inspections, tuple):
        raise ValueError(
            "Repository inspections must be supplied as a tuple."
        )

    if len(knowledge_results) + len(repository_inspections) > (
        MAX_CONTEXT_EVIDENCE_ITEMS
    ):
        raise ValueError(
            "Context input contains too many evidence items."
        )

    evidence = []

    for result in knowledge_results:
        evidence.append(knowledge_result_to_evidence(result))

    for inspection in repository_inspections:
        evidence.append(
            repository_inspection_to_evidence(inspection)
        )

    total_content_bytes = sum(
        len(item.content.encode("utf-8"))
        for item in evidence
    )

    if total_content_bytes > MAX_CONTEXT_CONTENT_BYTES:
        raise ValueError(
            "Context evidence exceeds the total content limit."
        )

    return AgentContext(
        objective=objective,
        evidence=tuple(evidence),
        repository_revision=repository_revision,
    )
