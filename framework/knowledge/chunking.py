
"""Deterministic, source-aware document chunking for PRAMAN."""

from dataclasses import dataclass
import hashlib

from framework.knowledge.ingestion import KnowledgeDocument


DEFAULT_CHUNK_SIZE_LINES = 80
DEFAULT_CHUNK_OVERLAP_LINES = 10

MAX_CHUNK_SIZE_LINES = 200
MAX_CHUNK_OVERLAP_LINES = 40
MAX_CHUNKS_PER_DOCUMENT = 10_000


@dataclass(frozen=True)
class KnowledgeChunk:
    """An immutable document chunk with source line references."""

    chunk_id: str
    source_path: str
    content: str
    start_line: int
    end_line: int
    chunk_index: int


def _validate_chunk_settings(
    chunk_size_lines: int,
    overlap_lines: int,
) -> None:
    """Validate chunk size and overlap configuration."""

    if (
        not isinstance(chunk_size_lines, int)
        or isinstance(chunk_size_lines, bool)
    ):
        raise ValueError("Chunk size must be an integer.")

    if not 1 <= chunk_size_lines <= MAX_CHUNK_SIZE_LINES:
        raise ValueError(
            f"Chunk size must be between 1 and "
            f"{MAX_CHUNK_SIZE_LINES} lines."
        )

    if (
        not isinstance(overlap_lines, int)
        or isinstance(overlap_lines, bool)
    ):
        raise ValueError("Chunk overlap must be an integer.")

    if not 0 <= overlap_lines <= MAX_CHUNK_OVERLAP_LINES:
        raise ValueError(
            f"Chunk overlap must be between 0 and "
            f"{MAX_CHUNK_OVERLAP_LINES} lines."
        )

    if overlap_lines >= chunk_size_lines:
        raise ValueError(
            "Chunk overlap must be smaller than chunk size."
        )


def _build_chunk_id(
    source_path: str,
    start_line: int,
    end_line: int,
    content: str,
) -> str:
    """Build a deterministic identifier for a document chunk."""

    identity = (
        f"{source_path}\0"
        f"{start_line}\0"
        f"{end_line}\0"
        f"{content}"
    )

    return hashlib.sha256(
        identity.encode("utf-8")
    ).hexdigest()


def chunk_document(
    document: KnowledgeDocument,
    chunk_size_lines: int = DEFAULT_CHUNK_SIZE_LINES,
    overlap_lines: int = DEFAULT_CHUNK_OVERLAP_LINES,
) -> tuple[KnowledgeChunk, ...]:
    """
    Split one document into deterministic, source-aware line chunks.

    Line numbers are one-based and inclusive.
    Overlapping lines are intentionally repeated between adjacent chunks.
    """

    if type(document) is not KnowledgeDocument:
        raise ValueError(
            "Document must be a KnowledgeDocument instance."
        )

    _validate_chunk_settings(
        chunk_size_lines,
        overlap_lines,
    )

    if not document.content:
        return ()

    lines = document.content.splitlines(keepends=True)

    if not lines:
        return ()

    step = chunk_size_lines - overlap_lines

    if len(lines) <= chunk_size_lines:
        expected_chunk_count = 1
    else:
        remaining_lines = len(lines) - chunk_size_lines
        expected_chunk_count = (
            (remaining_lines + step - 1) // step
        ) + 1

    if expected_chunk_count > MAX_CHUNKS_PER_DOCUMENT:
        raise ValueError(
            "Document exceeds the maximum of "
            f"{MAX_CHUNKS_PER_DOCUMENT} chunks."
        )

    chunks = []

    for start_index in range(0, len(lines), step):
        end_index = min(
            start_index + chunk_size_lines,
            len(lines),
        )

        chunk_lines = lines[start_index:end_index]
        content = "".join(chunk_lines)

        start_line = start_index + 1
        end_line = end_index

        chunk_id = _build_chunk_id(
            document.source_path,
            start_line,
            end_line,
            content,
        )

        chunks.append(
            KnowledgeChunk(
                chunk_id=chunk_id,
                source_path=document.source_path,
                content=content,
                start_line=start_line,
                end_line=end_line,
                chunk_index=len(chunks),
            )
        )

        if end_index == len(lines):
            break

    return tuple(chunks)
