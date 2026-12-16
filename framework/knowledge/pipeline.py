
"""Local-first knowledge ingestion, chunking and retrieval pipeline."""

from dataclasses import dataclass
from pathlib import Path

from framework.knowledge.chunking import (
    DEFAULT_CHUNK_OVERLAP_LINES,
    DEFAULT_CHUNK_SIZE_LINES,
    MAX_CHUNKS_PER_DOCUMENT,
    KnowledgeChunk,
    chunk_document,
)
from framework.knowledge.ingestion import ingest_documents
from framework.knowledge.retrieval import (
    DEFAULT_MAX_RESULTS,
    MAX_CHUNKS_PER_SEARCH,
    RetrievalResult,
    retrieve,
    validate_retrieval_options,
)


@dataclass(frozen=True)
class KnowledgeSearchResult:
    """A complete local knowledge search result."""

    results: tuple[RetrievalResult, ...]
    document_count: int
    chunk_count: int


def search_knowledge(
    root_directory: str | Path,
    file_paths: list[str | Path] | tuple[str | Path, ...],
    query: str,
    max_results: int = DEFAULT_MAX_RESULTS,
    chunk_size_lines: int = DEFAULT_CHUNK_SIZE_LINES,
    overlap_lines: int = DEFAULT_CHUNK_OVERLAP_LINES,
) -> KnowledgeSearchResult:
    """
    Ingest explicitly selected documents and retrieve relevant chunks.

    This operation is local and synchronous. It does not scan directories,
    persist an index, execute document content or contact AI providers.
    """

    validate_retrieval_options(query, max_results)
    documents = ingest_documents(
        root_directory=root_directory,
        file_paths=file_paths,
    )

    chunks: list[KnowledgeChunk] = []

    for document in documents:
        document_chunks = chunk_document(
            document,
            chunk_size_lines=chunk_size_lines,
            overlap_lines=overlap_lines,
        )

        if len(chunks) + len(document_chunks) > MAX_CHUNKS_PER_SEARCH:
            raise ValueError(
                "Knowledge search exceeds the maximum of "
                f"{MAX_CHUNKS_PER_SEARCH} chunks."
            )

        chunks.extend(document_chunks)

    if not chunks:
        return KnowledgeSearchResult(
            results=(),
            document_count=len(documents),
            chunk_count=0,
        )

    results = retrieve(
        query=query,
        chunks=chunks,
        max_results=max_results,
    )

    return KnowledgeSearchResult(
        results=results,
        document_count=len(documents),
        chunk_count=len(chunks),
    )
