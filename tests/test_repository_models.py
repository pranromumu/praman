
from dataclasses import FrozenInstanceError

import pytest

from framework.repository.models import (
    RepositoryFile,
    RepositoryInspection,
    SourceReference,
)


def test_repository_file_can_be_created():
    repository_file = RepositoryFile(
        relative_path="framework/repository/models.py",
        extension=".py",
        size_bytes=512,
    )

    assert repository_file.relative_path == "framework/repository/models.py"
    assert repository_file.extension == ".py"
    assert repository_file.size_bytes == 512


def test_repository_file_is_immutable():
    repository_file = RepositoryFile(
        relative_path="README.md",
        extension=".md",
        size_bytes=100,
    )

    with pytest.raises(FrozenInstanceError):
        repository_file.size_bytes = 200


def test_repository_inspection_can_be_created():
    inspection = RepositoryInspection(
        relative_path="README.md",
        content="# PRAMAN\n\nRepository documentation.\n",
        line_count=3,
        size_bytes=36,
    )

    assert inspection.relative_path == "README.md"
    assert inspection.content.startswith("# PRAMAN")
    assert inspection.line_count == 3
    assert inspection.size_bytes == 36


def test_repository_inspection_is_immutable():
    inspection = RepositoryInspection(
        relative_path="README.md",
        content="# PRAMAN",
        line_count=1,
        size_bytes=8,
    )

    with pytest.raises(FrozenInstanceError):
        inspection.content = "Changed"


def test_source_reference_can_be_created():
    reference = SourceReference(
        relative_path="framework/config/settings.py",
        start_line=10,
        end_line=20,
    )

    assert reference.relative_path == "framework/config/settings.py"
    assert reference.start_line == 10
    assert reference.end_line == 20


def test_source_reference_is_immutable():
    reference = SourceReference(
        relative_path="framework/config/settings.py",
        start_line=10,
        end_line=20,
    )

    with pytest.raises(FrozenInstanceError):
        reference.start_line = 15


def test_repository_file_supports_equality():
    first = RepositoryFile("README.md", ".md", 100)
    second = RepositoryFile("README.md", ".md", 100)

    assert first == second


def test_repository_inspection_supports_equality():
    first = RepositoryInspection("README.md", "Hello\n", 1, 6)
    second = RepositoryInspection("README.md", "Hello\n", 1, 6)

    assert first == second


def test_source_reference_supports_equality():
    first = SourceReference("README.md", 1, 5)
    second = SourceReference("README.md", 1, 5)

    assert first == second


def test_empty_file_can_be_represented():
    inspection = RepositoryInspection(
        relative_path="empty.txt",
        content="",
        line_count=0,
        size_bytes=0,
    )

    assert inspection.content == ""
    assert inspection.line_count == 0
    assert inspection.size_bytes == 0


def test_single_line_source_reference_is_valid():
    reference = SourceReference(
        relative_path="framework/repository/models.py",
        start_line=5,
        end_line=5,
    )

    assert reference.start_line == reference.end_line
