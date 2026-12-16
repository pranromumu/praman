
"""Deterministic, local lexical retrieval for PRAMAN knowledge."""

from collections import Counter
from dataclasses import dataclass
import math
import re

from framework.knowledge.chunking import KnowledgeChunk


DEFAULT_MAX_RESULTS = 5
MAX_RESULTS = 20
MAX_CHUNKS_PER_SEARCH = 10_000
MAX_QUERY_LENGTH = 1_000
MAX_QUERY_TERMS = 100

_TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_]+")


@dataclass(frozen=True)
class RetrievalResult:
    """A ranked knowledge chunk with its relevance score."""

    chunk: KnowledgeChunk
    score: float


def _tokenize(text: str) -> tuple[str, ...]:
    """Normalize text into deterministic lowercase search terms."""

    return tuple(
        token.casefold()
        for token in _TOKEN_PATTERN.findall(text)
    )


def _validate_query(query: str) -> tuple[str, ...]:
    """Validate and tokenize a retrieval query."""

    if not isinstance(query, str):
        raise ValueError("Search query must be a string.")

    if not query.strip():
        raise ValueError("Search query cannot be empty.")

    if len(query) > MAX_QUERY_LENGTH:
        raise ValueError(
            f"Search query cannot exceed {MAX_QUERY_LENGTH} characters."
        )

    terms = _tokenize(query)

    if not terms:
        raise ValueError("Search query must contain searchable terms.")

    if len(terms) > MAX_QUERY_TERMS:
        raise ValueError(
            f"Search query cannot contain more than "
            f"{MAX_QUERY_TERMS} terms."
        )

    return tuple(dict.fromkeys(terms))

def _validate_chunks(
    chunks: tuple[KnowledgeChunk, ...] | list[KnowledgeChunk],
) -> tuple[KnowledgeChunk, ...]:
    """Validate the supplied collection of knowledge chunks."""

    if not isinstance(chunks, (tuple, list)):
        raise ValueError("Chunks must be a list or tuple.")

    if not chunks:
        raise ValueError("At least one knowledge chunk is required.")

    if len(chunks) > MAX_CHUNKS_PER_SEARCH:
        raise ValueError(
            "Knowledge retrieval exceeds the maximum of "
            f"{MAX_CHUNKS_PER_SEARCH} chunks."
        )

    for chunk in chunks:
        if type(chunk) is not KnowledgeChunk:
            raise ValueError(
                "Every item must be a KnowledgeChunk instance."
            )

        if not isinstance(chunk.chunk_id, str) or not chunk.chunk_id:
            raise ValueError("Chunk ID must be a non-empty string.")

        if (
            not isinstance(chunk.source_path, str)
            or not chunk.source_path
        ):
            raise ValueError("Chunk source path must be a non-empty string.")

        if not isinstance(chunk.content, str):
            raise ValueError("Chunk content must be a string.")

        if (
            not isinstance(chunk.start_line, int)
            or isinstance(chunk.start_line, bool)
            or chunk.start_line < 1
        ):
            raise ValueError("Chunk start line must be a positive integer.")

        if (
            not isinstance(chunk.end_line, int)
            or isinstance(chunk.end_line, bool)
            or chunk.end_line < chunk.start_line
        ):
            raise ValueError(
                "Chunk end line must be an integer "
                "greater than or equal to its start line."
            )

        if (
            not isinstance(chunk.chunk_index, int)
            or isinstance(chunk.chunk_index, bool)
            or chunk.chunk_index < 0
        ):
            raise ValueError(
                "Chunk index must be a non-negative integer."
            )

    return tuple(chunks)

def _validate_max_results(max_results: int) -> None:
    """Validate the maximum number of returned results."""

    if (
        not isinstance(max_results, int)
        or isinstance(max_results, bool)
    ):
        raise ValueError("Maximum results must be an integer.")

    if not 1 <= max_results <= MAX_RESULTS:
        raise ValueError(
            f"Maximum results must be between 1 and {MAX_RESULTS}."
        )

def validate_retrieval_options(
    query: str,
    max_results: int,
) -> tuple[str, ...]:
    """Validate query and result-limit settings for retrieval."""

    terms = _validate_query(query)
    _validate_max_results(max_results)

    return terms

def retrieve(
    query: str,
    chunks: tuple[KnowledgeChunk, ...] | list[KnowledgeChunk],
    max_results: int = DEFAULT_MAX_RESULTS,
) -> tuple[RetrievalResult, ...]:
    """
    Rank knowledge chunks using a local BM25-style lexical score.

    No files are read, no content is transmitted, and no external
    dependencies or AI providers are required.
    """

    terms = validate_retrieval_options(query, max_results)
    documents = _validate_chunks(chunks)

    tokenized_documents = tuple(
        _tokenize(chunk.content)
        for chunk in documents
    )

    document_count = len(documents)

    average_length = (
        sum(len(tokens) for tokens in tokenized_documents)
        / document_count
    )

    if average_length == 0:
        return ()

    document_frequencies = Counter()

    for tokens in tokenized_documents:
        document_frequencies.update(set(tokens))

    k1 = 1.5
    b = 0.75
    ranked_results = []

    for chunk, tokens in zip(documents, tokenized_documents):
        if not tokens:
            continue

        term_frequencies = Counter(tokens)
        document_length = len(tokens)
        score = 0.0

        for term in terms:
            frequency = term_frequencies.get(term, 0)

            if frequency == 0:
                continue

            frequency_in_documents = document_frequencies[term]

            inverse_document_frequency = math.log(
                1
                + (
                    document_count
                    - frequency_in_documents
                    + 0.5
                )
                / (frequency_in_documents + 0.5)
            )

            length_normalization = (
                frequency
                * (k1 + 1)
                / (
                    frequency
                    + k1
                    * (
                        1
                        - b
                        + b * document_length / average_length
                    )
                )
            )

            score += inverse_document_frequency * length_normalization

        if score > 0:
            ranked_results.append(
                RetrievalResult(
                    chunk=chunk,
                    score=score,
                )
            )

    ranked_results.sort(
        key=lambda result: (
            -result.score,
            result.chunk.source_path,
            result.chunk.start_line,
            result.chunk.chunk_index,
        )
    )

    return tuple(ranked_results[:max_results])
