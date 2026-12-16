
from dataclasses import FrozenInstanceError

import pytest

from framework.knowledge.chunking import (
    DEFAULT_CHUNK_OVERLAP_LINES,
    DEFAULT_CHUNK_SIZE_LINES,
    MAX_CHUNKS_PER_DOCUMENT,
    KnowledgeChunk,
    chunk_document,
)

from framework.knowledge.ingestion import KnowledgeDocument


def make_document(content, source_path="docs/example.md"):
    return KnowledgeDocument(
        source_path=source_path,
        extension=".md",
        content=content,
        line_count=len(content.splitlines()),
    )


def test_empty_document_returns_no_chunks():
    document = make_document("")

    assert chunk_document(document) == ()


def test_document_smaller_than_chunk_size_returns_one_chunk():
    content = "line 1\nline 2\nline 3\n"
    document = make_document(content)

    chunks = chunk_document(
        document,
        chunk_size_lines=5,
        overlap_lines=1,
    )

    assert len(chunks) == 1
    assert chunks[0].content == content
    assert chunks[0].start_line == 1
    assert chunks[0].end_line == 3
    assert chunks[0].chunk_index == 0


def test_document_equal_to_chunk_size_returns_one_chunk():
    document = make_document("line 1\nline 2\nline 3\n")

    chunks = chunk_document(
        document,
        chunk_size_lines=3,
        overlap_lines=1,
    )

    assert len(chunks) == 1
    assert chunks[0].start_line == 1
    assert chunks[0].end_line == 3


def test_document_larger_than_chunk_size_is_split():
    document = make_document(
        "".join(f"line {number}\n" for number in range(1, 8))
    )

    chunks = chunk_document(
        document,
        chunk_size_lines=3,
        overlap_lines=1,
    )

    assert len(chunks) == 3

    assert chunks[0].start_line == 1
    assert chunks[0].end_line == 3

    assert chunks[1].start_line == 3
    assert chunks[1].end_line == 5

    assert chunks[2].start_line == 5
    assert chunks[2].end_line == 7


def test_chunk_overlap_preserves_shared_lines():
    document = make_document(
        "one\ntwo\nthree\nfour\nfive\n"
    )

    chunks = chunk_document(
        document,
        chunk_size_lines=3,
        overlap_lines=1,
    )

    assert chunks[0].content == "one\ntwo\nthree\n"
    assert chunks[1].content == "three\nfour\nfive\n"


def test_chunk_source_references_are_preserved():
    document = make_document(
        "one\ntwo\nthree\nfour\n",
        source_path="framework/example.py",
    )

    chunks = chunk_document(
        document,
        chunk_size_lines=2,
        overlap_lines=0,
    )

    assert all(
        chunk.source_path == "framework/example.py"
        for chunk in chunks
    )


def test_chunk_indexes_are_sequential():
    document = make_document(
        "".join(f"line {number}\n" for number in range(1, 8))
    )

    chunks = chunk_document(
        document,
        chunk_size_lines=3,
        overlap_lines=1,
    )

    assert [chunk.chunk_index for chunk in chunks] == [0, 1, 2]


def test_chunk_ids_are_deterministic():
    document = make_document("one\ntwo\nthree\n")

    first = chunk_document(document, 2, 0)
    second = chunk_document(document, 2, 0)

    assert [chunk.chunk_id for chunk in first] == [
        chunk.chunk_id for chunk in second
    ]


def test_different_sources_produce_different_chunk_ids():
    first_document = make_document(
        "same content\n",
        source_path="docs/first.md",
    )
    second_document = make_document(
        "same content\n",
        source_path="docs/second.md",
    )

    first = chunk_document(first_document)
    second = chunk_document(second_document)

    assert first[0].chunk_id != second[0].chunk_id


def test_chunks_are_immutable():
    document = make_document("one\ntwo\n")

    chunks = chunk_document(document)

    assert isinstance(chunks, tuple)
    assert isinstance(chunks[0], KnowledgeChunk)

    with pytest.raises(FrozenInstanceError):
        chunks[0].content = "changed"


def test_default_chunk_settings_are_used():
    document = make_document(
        "".join(
            f"line {number}\n"
            for number in range(1, DEFAULT_CHUNK_SIZE_LINES + 1)
        )
    )

    chunks = chunk_document(document)

    assert len(chunks) == 1
    assert chunks[0].end_line == DEFAULT_CHUNK_SIZE_LINES
    assert DEFAULT_CHUNK_OVERLAP_LINES == 10


from framework.knowledge.chunking import (
    MAX_CHUNK_OVERLAP_LINES,
    MAX_CHUNK_SIZE_LINES,
)


@pytest.mark.parametrize(
    "chunk_size",
    [
        0,
        -1,
        MAX_CHUNK_SIZE_LINES + 1,
        True,
        1.5,
        "10",
        None,
    ],
)
def test_invalid_chunk_sizes_are_rejected(chunk_size):
    document = make_document("one\ntwo\n")

    with pytest.raises(ValueError, match="Chunk size"):
        chunk_document(document, chunk_size_lines=chunk_size)


@pytest.mark.parametrize(
    "overlap",
    [
        -1,
        MAX_CHUNK_OVERLAP_LINES + 1,
        True,
        1.5,
        "2",
        None,
    ],
)
def test_invalid_overlap_values_are_rejected(overlap):
    document = make_document("one\ntwo\n")

    with pytest.raises(ValueError, match="Chunk overlap"):
        chunk_document(document, overlap_lines=overlap)


def test_overlap_equal_to_chunk_size_is_rejected():
    document = make_document("one\ntwo\n")

    with pytest.raises(ValueError, match="smaller than chunk size"):
        chunk_document(
            document,
            chunk_size_lines=5,
            overlap_lines=5,
        )


def test_non_knowledge_document_is_rejected():
    with pytest.raises(ValueError, match="KnowledgeDocument"):
        chunk_document("not a document")


def test_windows_crlf_line_endings_are_preserved():
    content = "one\r\ntwo\r\nthree\r\n"
    document = make_document(content)

    chunks = chunk_document(
        document,
        chunk_size_lines=2,
        overlap_lines=1,
    )

    assert chunks[0].content == "one\r\ntwo\r\n"
    assert chunks[1].content == "two\r\nthree\r\n"


def test_unix_lf_line_endings_are_preserved():
    content = "one\ntwo\nthree\n"
    document = make_document(content)

    chunks = chunk_document(
        document,
        chunk_size_lines=2,
        overlap_lines=1,
    )

    assert chunks[0].content == "one\ntwo\n"
    assert chunks[1].content == "two\nthree\n"


def test_missing_final_newline_is_preserved():
    content = "one\ntwo\nthree"
    document = make_document(content)

    chunks = chunk_document(
        document,
        chunk_size_lines=2,
        overlap_lines=1,
    )

    assert chunks[-1].content == "two\nthree"
    assert not chunks[-1].content.endswith("\n")


def test_blank_lines_are_preserved():
    content = "one\n\nthree\n"
    document = make_document(content)

    chunks = chunk_document(
        document,
        chunk_size_lines=3,
        overlap_lines=0,
    )

    assert chunks[0].content == content
    assert chunks[0].start_line == 1
    assert chunks[0].end_line == 3


def test_exact_multiple_of_chunk_step_has_no_empty_chunk():
    document = make_document(
        "one\ntwo\nthree\nfour\nfive\n"
    )

    chunks = chunk_document(
        document,
        chunk_size_lines=3,
        overlap_lines=1,
    )

    assert len(chunks) == 2
    assert chunks[-1].content == "three\nfour\nfive\n"


def test_single_line_document_produces_one_chunk():
    document = make_document("only one line")

    chunks = chunk_document(
        document,
        chunk_size_lines=1,
        overlap_lines=0,
    )

    assert len(chunks) == 1
    assert chunks[0].content == "only one line"
    assert chunks[0].start_line == 1
    assert chunks[0].end_line == 1

def test_chunk_document_rejects_too_many_chunks():
    content = "".join(
        f"line {number}\n"
        for number in range(MAX_CHUNKS_PER_DOCUMENT + 1)
    )
    document = make_document(content)

    with pytest.raises(
        ValueError,
        match="exceeds the maximum",
    ):
        chunk_document(
            document,
            chunk_size_lines=1,
            overlap_lines=0,
        )
