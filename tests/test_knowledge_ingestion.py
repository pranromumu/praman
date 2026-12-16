
from dataclasses import FrozenInstanceError

import pytest

from framework.knowledge.ingestion import (
    KnowledgeDocument,
    MAX_FILE_SIZE_BYTES,
    MAX_FILES_PER_INGESTION,
    MAX_TOTAL_INGESTION_BYTES,
    SUPPORTED_EXTENSIONS,
    ingest_documents,
)


def test_ingest_single_document(tmp_path):
    document_path = tmp_path / "README.md"
    document_path.write_text(
        "# PRAMAN\n\nKnowledge foundation.\n",
        encoding="utf-8",
    )

    documents = ingest_documents(tmp_path, ["README.md"])

    assert len(documents) == 1
    assert documents[0].source_path == "README.md"
    assert documents[0].extension == ".md"
    assert documents[0].content == document_path.read_bytes().decode("utf-8")
    assert documents[0].line_count == 3


def test_ingest_multiple_documents(tmp_path):
    (tmp_path / "README.md").write_text(
        "# Project",
        encoding="utf-8",
    )
    (tmp_path / "config.yaml").write_text(
        "enabled: true",
        encoding="utf-8",
    )

    documents = ingest_documents(
        tmp_path,
        ["README.md", "config.yaml"],
    )

    assert len(documents) == 2
    assert documents[0].source_path == "README.md"
    assert documents[1].source_path == "config.yaml"


def test_ingestion_returns_immutable_tuple(tmp_path):
    (tmp_path / "README.md").write_text(
        "PRAMAN",
        encoding="utf-8",
    )

    documents = ingest_documents(tmp_path, ["README.md"])

    assert isinstance(documents, tuple)
    assert isinstance(documents[0], KnowledgeDocument)

    with pytest.raises(FrozenInstanceError):
        documents[0].content = "Modified"


@pytest.mark.parametrize(
    "extension",
    sorted(SUPPORTED_EXTENSIONS),
)
def test_supported_extensions_can_be_ingested(tmp_path, extension):
    document_path = tmp_path / f"document{extension}"
    document_path.write_text(
        "Valid UTF-8 content",
        encoding="utf-8",
    )

    documents = ingest_documents(
        tmp_path,
        [document_path.name],
    )

    assert documents[0].extension == extension


def test_empty_file_is_ingested(tmp_path):
    (tmp_path / "empty.txt").write_text(
        "",
        encoding="utf-8",
    )

    documents = ingest_documents(tmp_path, ["empty.txt"])

    assert documents[0].content == ""
    assert documents[0].line_count == 0


def test_empty_document_selection_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="At least one"):
        ingest_documents(tmp_path, [])


@pytest.mark.parametrize(
    "invalid_path",
    [
        "../outside.md",
        "folder/../../outside.md",
        "C:/outside.md",
        "C:\\outside.md",
        "/outside.md",
        "",
        ".",
        "folder//document.md",
        "folder/./document.md",
    ],
)
def test_invalid_document_paths_are_rejected(tmp_path, invalid_path):
    with pytest.raises(ValueError):
        ingest_documents(tmp_path, [invalid_path])


def test_missing_document_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="does not exist"):
        ingest_documents(tmp_path, ["missing.md"])


def test_directory_is_rejected_as_document(tmp_path):
    (tmp_path / "folder").mkdir()

    with pytest.raises(ValueError, match="does not exist"):
        ingest_documents(tmp_path, ["folder"])


def test_path_outside_knowledge_root_is_rejected(tmp_path):
    root = tmp_path / "knowledge"
    root.mkdir()

    outside_file = tmp_path / "outside.md"
    outside_file.write_text("outside", encoding="utf-8")

    link = root / "outside.md"

    try:
        link.symlink_to(outside_file)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation is not supported.")

    with pytest.raises(ValueError, match="inside the knowledge root"):
        ingest_documents(root, ["outside.md"])

def test_symlink_to_file_inside_knowledge_root_is_rejected(tmp_path):
    target = tmp_path / "actual.md"
    target.write_text("internal content", encoding="utf-8")

    link = tmp_path / "linked.md"

    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation is not supported.")

    with pytest.raises(ValueError, match="Symbolic links"):
        ingest_documents(tmp_path, ["linked.md"])


def test_symlink_into_protected_directory_is_rejected(tmp_path):
    protected_dir = tmp_path / ".venv"
    protected_dir.mkdir()

    protected_file = protected_dir / "internal.md"
    protected_file.write_text("protected", encoding="utf-8")

    link = tmp_path / "public.md"

    try:
        link.symlink_to(protected_file)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation is not supported.")

    with pytest.raises(ValueError, match="Protected document"):
        ingest_documents(tmp_path, ["public.md"])


@pytest.mark.parametrize(
    "filename",
    [
        ".env",
        ".env.local",
        ".env.test",
        "credentials",
        "credentials.json",
        "secrets.yaml",
        "secrets.yml",
        "secrets.json",
        "secrets.toml",
        "private.pem",
        "private.key",
        "certificate.p12",
        "certificate.pfx",
        "id_rsa",
        "id_ed25519",
        ".netrc",
        ".npmrc",
        ".pypirc",
        ".git-credentials",
    ],
)
def test_protected_files_are_rejected(tmp_path, filename):
    document_path = tmp_path / filename
    document_path.write_text(
        "sensitive content",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Protected document"):
        ingest_documents(tmp_path, [filename])


@pytest.mark.parametrize(
    "directory",
    [
        ".git",
        ".venv",
        "venv",
        "__pycache__",
        "node_modules",
        "artifacts",
        "dist",
        "build",
        "playwright",
        ".ssh",
        ".aws",
        ".docker",
    ],
)
def test_protected_directories_are_rejected(tmp_path, directory):
    protected_dir = tmp_path / directory
    protected_dir.mkdir()

    document_path = protected_dir / "document.md"
    document_path.write_text(
        "protected content",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Protected document"):
        ingest_documents(
            tmp_path,
            [f"{directory}/document.md"],
        )


@pytest.mark.parametrize(
    "filename",
    [
        "document.pdf",
        "document.docx",
        "document.exe",
        "document",
    ],
)
def test_unsupported_extensions_are_rejected(tmp_path, filename):
    (tmp_path / filename).write_text(
        "content",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Unsupported document extension"):
        ingest_documents(tmp_path, [filename])


def test_invalid_utf8_document_is_rejected(tmp_path):
    document_path = tmp_path / "invalid.txt"
    document_path.write_bytes(b"\xff\xfe\xfa")

    with pytest.raises(ValueError, match="valid UTF-8"):
        ingest_documents(tmp_path, ["invalid.txt"])


def test_oversized_document_is_rejected(tmp_path):
    document_path = tmp_path / "large.txt"
    document_path.write_bytes(
        b"a" * (MAX_FILE_SIZE_BYTES + 1)
    )

    with pytest.raises(ValueError, match="maximum size"):
        ingest_documents(tmp_path, ["large.txt"])


def test_document_at_size_limit_is_accepted(tmp_path):
    document_path = tmp_path / "maximum.txt"
    document_path.write_bytes(
        b"a" * MAX_FILE_SIZE_BYTES
    )

    documents = ingest_documents(
        tmp_path,
        ["maximum.txt"],
    )

    assert len(documents[0].content) == MAX_FILE_SIZE_BYTES


def test_too_many_documents_are_rejected(tmp_path):
    file_paths = [
        f"document-{index}.txt"
        for index in range(MAX_FILES_PER_INGESTION + 1)
    ]

    with pytest.raises(ValueError, match="At most"):
        ingest_documents(tmp_path, file_paths)


def test_duplicate_document_paths_are_rejected(tmp_path):
    (tmp_path / "document.txt").write_text(
        "content",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Duplicate"):
        ingest_documents(
            tmp_path,
            ["document.txt", "document.txt"],
        )


def test_case_insensitive_duplicate_paths_are_rejected(tmp_path):
    (tmp_path / "document.txt").write_text(
        "content",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Duplicate"):
        ingest_documents(
            tmp_path,
            ["document.txt", "DOCUMENT.TXT"],
        )


@pytest.mark.parametrize(
    "root_directory",
    [
        None,
        123,
        [],
    ],
)
def test_invalid_root_directory_types_are_rejected(root_directory):
    with pytest.raises(ValueError, match="Knowledge root"):
        ingest_documents(root_directory, ["document.txt"])


@pytest.mark.parametrize(
    "root_directory",
    [
        "",
        "   ",
    ],
)
def test_empty_knowledge_root_is_rejected(root_directory):
    with pytest.raises(ValueError, match="cannot be empty"):
        ingest_documents(root_directory, ["document.txt"])


def test_knowledge_root_with_null_character_is_rejected():
    with pytest.raises(ValueError, match="invalid character"):
        ingest_documents("invalid\x00root", ["document.txt"])


@pytest.mark.parametrize(
    "file_paths",
    [
        None,
        "document.txt",
        123,
        {},
    ],
)
def test_invalid_file_path_collections_are_rejected(tmp_path, file_paths):
    with pytest.raises(ValueError, match="list or tuple"):
        ingest_documents(tmp_path, file_paths)


def test_invalid_individual_path_type_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="Document path"):
        ingest_documents(tmp_path, [123])


def test_nonexistent_knowledge_root_is_rejected(tmp_path):
    missing_root = tmp_path / "missing"

    with pytest.raises(ValueError, match="existing directory"):
        ingest_documents(missing_root, ["document.txt"])


def test_total_ingestion_size_limit_is_enforced(tmp_path):
    file_paths = []

    for index in range(11):
        filename = f"document-{index}.txt"
        (tmp_path / filename).write_bytes(
            b"a" * MAX_FILE_SIZE_BYTES
        )
        file_paths.append(filename)

    assert 11 * MAX_FILE_SIZE_BYTES > MAX_TOTAL_INGESTION_BYTES

    with pytest.raises(ValueError, match="Total ingestion size"):
        ingest_documents(tmp_path, file_paths)


def test_leading_spaces_in_filename_are_preserved(tmp_path):
    filename = " leading.md"
    (tmp_path / filename).write_text(
        "PRAMAN knowledge",
        encoding="utf-8",
    )

    documents = ingest_documents(
        tmp_path,
        [filename],
    )

    assert documents[0].source_path == filename
    assert documents[0].content == "PRAMAN knowledge"


def test_whitespace_only_path_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="cannot be empty"):
        ingest_documents(tmp_path, ["   "])
