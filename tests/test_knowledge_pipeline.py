
"""Tests for the local knowledge pipeline."""

from pathlib import Path

import pytest

from framework.knowledge.pipeline import (
    MAX_CHUNKS_PER_SEARCH,
    KnowledgeSearchResult,
    search_knowledge,
)


def test_pipeline_retrieves_relevant_document(tmp_path):
    (tmp_path / "python.md").write_text(
        "Python is a programming language.\n"
        "It supports automated testing.\n",
        encoding="utf-8",
    )

    (tmp_path / "browser.md").write_text(
        "Playwright automates browser interactions.\n",
        encoding="utf-8",
    )

    result = search_knowledge(
        root_directory=tmp_path,
        file_paths=["python.md", "browser.md"],
        query="Python testing",
    )

    assert isinstance(result, KnowledgeSearchResult)
    assert result.document_count == 2
    assert result.chunk_count == 2
    assert len(result.results) == 1
    assert result.results[0].chunk.source_path == "python.md"
    assert result.results[0].score > 0


def test_pipeline_preserves_source_line_references(tmp_path):
    content = "\n".join(
        f"Unrelated content line {index}"
        for index in range(1, 6)
    )
    content += "\nPython authentication testing\n"

    (tmp_path / "auth.md").write_text(
        content,
        encoding="utf-8",
    )

    result = search_knowledge(
        root_directory=tmp_path,
        file_paths=["auth.md"],
        query="authentication",
        chunk_size_lines=3,
        overlap_lines=1,
    )

    assert len(result.results) == 1

    chunk = result.results[0].chunk

    assert chunk.source_path == "auth.md"
    assert chunk.start_line == 5
    assert chunk.end_line == 6


def test_pipeline_respects_result_limit(tmp_path):
    file_paths = []

    for index in range(4):
        filename = f"document_{index}.md"
        (tmp_path / filename).write_text(
            "Python testing automation\n",
            encoding="utf-8",
        )
        file_paths.append(filename)

    result = search_knowledge(
        root_directory=tmp_path,
        file_paths=file_paths,
        query="Python",
        max_results=2,
    )

    assert result.document_count == 4
    assert result.chunk_count == 4
    assert len(result.results) == 2


def test_pipeline_returns_empty_results_for_unmatched_query(tmp_path):
    (tmp_path / "python.md").write_text(
        "Python testing automation\n",
        encoding="utf-8",
    )

    result = search_knowledge(
        root_directory=tmp_path,
        file_paths=["python.md"],
        query="database",
    )

    assert result.results == ()
    assert result.document_count == 1
    assert result.chunk_count == 1


def test_pipeline_handles_empty_documents(tmp_path):
    (tmp_path / "empty.md").write_text(
        "",
        encoding="utf-8",
    )

    result = search_knowledge(
        root_directory=tmp_path,
        file_paths=["empty.md"],
        query="Python",
    )

    assert result.results == ()
    assert result.document_count == 1
    assert result.chunk_count == 0


def test_pipeline_rejects_missing_document(tmp_path):
    with pytest.raises(ValueError, match="does not exist"):
        search_knowledge(
            root_directory=tmp_path,
            file_paths=["missing.md"],
            query="Python",
        )


def test_pipeline_rejects_invalid_query(tmp_path):
    (tmp_path / "python.md").write_text(
        "Python testing\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="cannot be empty"):
        search_knowledge(
            root_directory=tmp_path,
            file_paths=["python.md"],
            query="",
        )


def test_pipeline_rejects_invalid_chunk_settings(tmp_path):
    (tmp_path / "python.md").write_text(
        "Python testing\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Chunk size"):
        search_knowledge(
            root_directory=tmp_path,
            file_paths=["python.md"],
            query="Python",
            chunk_size_lines=0,
        )


def test_pipeline_rejects_invalid_result_limit(tmp_path):
    (tmp_path / "python.md").write_text(
        "Python testing\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Maximum results"):
        search_knowledge(
            root_directory=tmp_path,
            file_paths=["python.md"],
            query="Python",
            max_results=0,
        )


def test_pipeline_does_not_read_unselected_files(tmp_path):
    (tmp_path / "selected.md").write_text(
        "Python testing\n",
        encoding="utf-8",
    )

    (tmp_path / "unselected.md").write_text(
        "Secret unrelated content\n",
        encoding="utf-8",
    )

    result = search_knowledge(
        root_directory=tmp_path,
        file_paths=["selected.md"],
        query="Python",
    )

    assert result.document_count == 1
    assert all(
        item.chunk.source_path == "selected.md"
        for item in result.results
    )


def test_pipeline_rejects_empty_file_selection(tmp_path):
    with pytest.raises(ValueError, match="At least one"):
        search_knowledge(
            root_directory=tmp_path,
            file_paths=[],
            query="Python",
        )


def test_pipeline_preserves_result_immutability(tmp_path):
    (tmp_path / "python.md").write_text(
        "Python testing\n",
        encoding="utf-8",
    )

    result = search_knowledge(
        root_directory=tmp_path,
        file_paths=["python.md"],
        query="Python",
    )

    with pytest.raises(AttributeError):
        result.document_count = 10


def test_pipeline_accepts_path_objects(tmp_path):
    filename = tmp_path / "python.md"
    filename.write_text(
        "Python testing\n",
        encoding="utf-8",
    )

    result = search_knowledge(
        root_directory=Path(tmp_path),
        file_paths=[Path("python.md")],
        query="Python",
    )

    assert result.document_count == 1
    assert len(result.results) == 1

@pytest.mark.parametrize(
    "query",
    [
        "",
        "   ",
        "!!!",
    ],
)
def test_pipeline_validates_query_when_documents_are_empty(
    tmp_path,
    query,
):
    (tmp_path / "empty.md").write_text("", encoding="utf-8")

    with pytest.raises(ValueError):
        search_knowledge(
            root_directory=tmp_path,
            file_paths=["empty.md"],
            query=query,
        )


@pytest.mark.parametrize(
    "max_results",
    [
        0,
        True,
        1.5,
    ],
)
def test_pipeline_validates_result_limit_when_documents_are_empty(
    tmp_path,
    max_results,
):
    (tmp_path / "empty.md").write_text("", encoding="utf-8")

    with pytest.raises(ValueError, match="Maximum results"):
        search_knowledge(
            root_directory=tmp_path,
            file_paths=["empty.md"],
            query="Python",
            max_results=max_results,
        )


def test_pipeline_rejects_protected_files(tmp_path):
    (tmp_path / ".env").write_text(
        "SECRET=value\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Protected document"):
        search_knowledge(
            root_directory=tmp_path,
            file_paths=[".env"],
            query="SECRET",
        )


@pytest.mark.parametrize(
    "overlap_lines",
    [
        -1,
        41,
        True,
        1.5,
    ],
)
def test_pipeline_rejects_invalid_overlap_settings(
    tmp_path,
    overlap_lines,
):
    (tmp_path / "python.md").write_text(
        "Python testing\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Chunk overlap"):
        search_knowledge(
            root_directory=tmp_path,
            file_paths=["python.md"],
            query="Python",
            chunk_size_lines=10,
            overlap_lines=overlap_lines,
        )


def test_pipeline_returns_deterministic_results(tmp_path):
    (tmp_path / "zebra.md").write_text(
        "Python testing automation\n",
        encoding="utf-8",
    )

    (tmp_path / "alpha.md").write_text(
        "Python testing automation\n",
        encoding="utf-8",
    )

    first_result = search_knowledge(
        root_directory=tmp_path,
        file_paths=["zebra.md", "alpha.md"],
        query="Python testing",
    )

    second_result = search_knowledge(
        root_directory=tmp_path,
        file_paths=["zebra.md", "alpha.md"],
        query="Python testing",
    )

    first_ids = tuple(
        item.chunk.chunk_id
        for item in first_result.results
    )

    second_ids = tuple(
        item.chunk.chunk_id
        for item in second_result.results
    )

    assert first_ids == second_ids
    assert tuple(
        item.chunk.source_path
        for item in first_result.results
    ) == ("alpha.md", "zebra.md")

def test_pipeline_rejects_too_many_chunks_across_documents(tmp_path):
    line_count = (MAX_CHUNKS_PER_SEARCH // 2) + 1

    content = "".join(
        f"Python testing line {number}\n"
        for number in range(line_count)
    )

    (tmp_path / "first.md").write_text(
        content,
        encoding="utf-8",
    )
    (tmp_path / "second.md").write_text(
        content,
        encoding="utf-8",
    )

    with pytest.raises(
        ValueError,
        match="exceeds the maximum",
    ):
        search_knowledge(
            root_directory=tmp_path,
            file_paths=["first.md", "second.md"],
            query="Python",
            chunk_size_lines=1,
            overlap_lines=0,
        )