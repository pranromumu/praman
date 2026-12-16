
"""Tests for local knowledge retrieval."""

from dataclasses import FrozenInstanceError

import pytest

from framework.knowledge.chunking import KnowledgeChunk
from framework.knowledge.retrieval import (
    DEFAULT_MAX_RESULTS,
    MAX_CHUNKS_PER_SEARCH,
    MAX_QUERY_LENGTH,
    MAX_QUERY_TERMS,
    MAX_RESULTS,
    RetrievalResult,
    retrieve,
)

def make_chunk(
    content: str,
    source_path: str = "docs/example.md",
    start_line: int = 1,
    end_line: int = 1,
    chunk_index: int = 0,
) -> KnowledgeChunk:
    """Build a knowledge chunk for retrieval tests."""

    return KnowledgeChunk(
        chunk_id=f"chunk-{source_path}-{start_line}",
        source_path=source_path,
        content=content,
        start_line=start_line,
        end_line=end_line,
        chunk_index=chunk_index,
    )


def test_retrieve_returns_matching_chunk():
    chunk = make_chunk("Playwright browser automation")

    results = retrieve("Playwright", [chunk])

    assert len(results) == 1
    assert results[0].chunk == chunk
    assert results[0].score > 0


def test_retrieve_returns_no_results_for_unmatched_query():
    chunks = [
        make_chunk("Playwright browser automation"),
        make_chunk("Python testing framework"),
    ]

    assert retrieve("database", chunks) == ()


def test_retrieve_ranks_more_relevant_chunk_first():
    chunks = [
        make_chunk(
            "Python is useful for general development.",
            "docs/python.md",
        ),
        make_chunk(
            "Python Python Python testing automation.",
            "docs/testing.md",
        ),
    ]

    results = retrieve("Python", chunks)

    assert len(results) == 2
    assert results[0].chunk.source_path == "docs/testing.md"
    assert results[0].score > results[1].score


def test_retrieve_is_case_insensitive():
    chunk = make_chunk("Playwright Browser Automation")

    results = retrieve("PLAYWRIGHT", [chunk])

    assert len(results) == 1


def test_retrieve_normalizes_repeated_query_terms():
    chunk = make_chunk("Python testing framework")

    single = retrieve("Python", [chunk])
    repeated = retrieve("Python Python", [chunk])

    assert single[0].score == repeated[0].score


def test_retrieve_ignores_punctuation():
    chunk = make_chunk("Playwright browser automation")

    results = retrieve("Playwright, browser!", [chunk])

    assert len(results) == 1


def test_retrieve_returns_source_references():
    chunk = make_chunk(
        "API authentication testing",
        source_path="framework/api/auth.py",
        start_line=20,
        end_line=35,
        chunk_index=2,
    )

    results = retrieve("authentication", [chunk])

    result = results[0]

    assert result.chunk.source_path == "framework/api/auth.py"
    assert result.chunk.start_line == 20
    assert result.chunk.end_line == 35
    assert result.chunk.chunk_index == 2
    assert result.chunk.chunk_id == chunk.chunk_id


def test_retrieve_uses_default_result_limit():
    chunks = [
        make_chunk(
            "Python testing automation",
            f"docs/file_{index}.md",
        )
        for index in range(DEFAULT_MAX_RESULTS + 3)
    ]

    results = retrieve("Python", chunks)

    assert len(results) == DEFAULT_MAX_RESULTS


def test_retrieve_respects_custom_result_limit():
    chunks = [
        make_chunk(
            "Python testing automation",
            f"docs/file_{index}.md",
        )
        for index in range(5)
    ]

    results = retrieve("Python", chunks, max_results=2)

    assert len(results) == 2


def test_retrieve_orders_equal_scores_deterministically():
    chunks = [
        make_chunk("Python testing", "docs/z.md"),
        make_chunk("Python testing", "docs/a.md"),
    ]

    results = retrieve("Python", chunks)

    assert [result.chunk.source_path for result in results] == [
        "docs/a.md",
        "docs/z.md",
    ]


def test_retrieve_returns_immutable_result_records():
    chunk = make_chunk("Python testing")

    result = retrieve("Python", [chunk])[0]

    assert isinstance(result, RetrievalResult)

    with pytest.raises(FrozenInstanceError):
        result.score = 10.0


def test_retrieve_rejects_empty_query():
    chunk = make_chunk("Python testing")

    with pytest.raises(ValueError, match="cannot be empty"):
        retrieve("", [chunk])


@pytest.mark.parametrize(
    "query",
    [
        "!!!",
        "...",
        "@@@",
    ],
)
def test_retrieve_rejects_queries_without_searchable_terms(query):
    chunk = make_chunk("Python testing")

    with pytest.raises(ValueError, match="searchable terms"):
        retrieve(query, [chunk])


@pytest.mark.parametrize(
    "query",
    [
        "",
        "   ",
        "\t\n",
    ],
)
def test_retrieve_rejects_empty_queries(query):
    chunk = make_chunk("Python testing")

    with pytest.raises(ValueError, match="cannot be empty"):
        retrieve(query, [chunk])


@pytest.mark.parametrize(
    "query",
    [
        None,
        123,
        [],
        {},
    ],
)
def test_retrieve_rejects_invalid_query_types(query):
    chunk = make_chunk("Python testing")

    with pytest.raises(ValueError, match="must be a string"):
        retrieve(query, [chunk])


def test_retrieve_rejects_query_over_maximum_length():
    chunk = make_chunk("Python testing")
    query = "a" * (MAX_QUERY_LENGTH + 1)

    with pytest.raises(ValueError, match="cannot exceed"):
        retrieve(query, [chunk])


def test_retrieve_rejects_too_many_query_terms():
    chunk = make_chunk("Python testing")
    query = " ".join(["python"] * (MAX_QUERY_TERMS + 1))

    with pytest.raises(ValueError, match="cannot contain more than"):
        retrieve(query, [chunk])


def test_retrieve_rejects_empty_chunk_collection():
    with pytest.raises(ValueError, match="At least one"):
        retrieve("Python", [])

def test_retrieve_rejects_too_many_chunks():
    chunk = make_chunk("Python testing")
    chunks = [chunk] * (MAX_CHUNKS_PER_SEARCH + 1)

    with pytest.raises(
        ValueError,
        match="exceeds the maximum",
    ):
        retrieve("Python", chunks)


@pytest.mark.parametrize(
    "chunks",
    [
        None,
        "not a collection",
        {},
        123,
    ],
)
def test_retrieve_rejects_invalid_chunk_collection(chunks):
    with pytest.raises(ValueError, match="list or tuple"):
        retrieve("Python", chunks)


def test_retrieve_rejects_invalid_chunk_items():
    with pytest.raises(ValueError, match="Every item"):
        retrieve("Python", [make_chunk("Python"), "invalid"])


def test_retrieve_rejects_invalid_max_results():
    chunk = make_chunk("Python testing")

    with pytest.raises(ValueError, match="Maximum results"):
        retrieve("Python", [chunk], max_results=0)


@pytest.mark.parametrize(
    "max_results",
    [
        -1,
        MAX_RESULTS + 1,
        True,
        1.5,
        "5",
        None,
    ],
)
def test_retrieve_rejects_invalid_max_result_values(max_results):
    chunk = make_chunk("Python testing")

    with pytest.raises(ValueError):
        retrieve("Python", [chunk], max_results=max_results)


def test_retrieve_returns_empty_when_all_chunks_have_no_searchable_text():
    chunks = [
        make_chunk("!!!"),
        make_chunk("   ", "docs/empty.md"),
    ]

    assert retrieve("Python", chunks) == ()


def test_retrieve_returns_results_in_tuple():
    chunks = [make_chunk("Python testing")]

    results = retrieve("Python", chunks)

    assert isinstance(results, tuple)


def test_retrieve_does_not_modify_input_chunks():
    chunks = [
        make_chunk("Python testing"),
        make_chunk("Playwright automation", "docs/browser.md"),
    ]

    original = tuple(chunks)

    retrieve("Python", chunks)

    assert tuple(chunks) == original


@pytest.mark.parametrize(
    ("field", "value", "error"),
    [
        ("chunk_id", "", "Chunk ID"),
        ("chunk_id", None, "Chunk ID"),
        ("source_path", "", "source path"),
        ("source_path", None, "source path"),
        ("content", None, "content"),
        ("start_line", 0, "start line"),
        ("start_line", True, "start line"),
        ("end_line", 0, "end line"),
        ("end_line", True, "end line"),
        ("chunk_index", -1, "Chunk index"),
        ("chunk_index", True, "Chunk index"),
    ],
)
def test_retrieve_rejects_malformed_chunk_fields(
    field,
    value,
    error,
):
    valid_chunk = make_chunk("Python testing")

    invalid_chunk = KnowledgeChunk(
        chunk_id=value if field == "chunk_id" else valid_chunk.chunk_id,
        source_path=(
            value if field == "source_path" else valid_chunk.source_path
        ),
        content=value if field == "content" else valid_chunk.content,
        start_line=(
            value if field == "start_line" else valid_chunk.start_line
        ),
        end_line=(
            value if field == "end_line" else valid_chunk.end_line
        ),
        chunk_index=(
            value if field == "chunk_index" else valid_chunk.chunk_index
        ),
    )

    with pytest.raises(ValueError, match=error):
        retrieve("Python", [invalid_chunk])


def test_retrieve_rejects_end_line_before_start_line():
    chunk = KnowledgeChunk(
        chunk_id="invalid-range",
        source_path="docs/example.md",
        content="Python testing",
        start_line=5,
        end_line=4,
        chunk_index=0,
    )
    with pytest.raises(ValueError, match="end line"):
        retrieve("Python", [chunk])