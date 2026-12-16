
"""Secure, local-first document ingestion for PRAMAN knowledge."""

import os
import stat
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath


MAX_FILE_SIZE_BYTES = 1_048_576
MAX_TOTAL_INGESTION_BYTES = 10_485_760
MAX_FILES_PER_INGESTION = 100

SUPPORTED_EXTENSIONS = frozenset(
    {
        ".py",
        ".md",
        ".rst",
        ".txt",
        ".yaml",
        ".yml",
        ".json",
        ".toml",
    }
)

PROTECTED_DIRECTORIES = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".venv",
        "venv",
        "env",
        "__pycache__",
        "node_modules",
        ".idea",
        ".vscode",
        "dist",
        "build",
        "artifacts",
        "playwright",
        ".ssh",
        ".aws",
        ".docker",
    }
)

PROTECTED_FILENAMES = frozenset(
    {
        ".env",
        ".env.local",
        ".env.development",
        ".env.production",
        "id_rsa",
        "id_dsa",
        "id_ed25519",
        "id_ecdsa",
        "credentials",
        "credentials.json",
        "credentials.yaml",
        "credentials.yml",
        "credentials.toml",
        "secrets",
        "secrets.json",
        "secrets.yaml",
        "secrets.yml",
        "secrets.toml",
        ".netrc",
        ".npmrc",
        ".pypirc",
        ".git-credentials",
    }
)

PROTECTED_SUFFIXES = (
    ".pem",
    ".key",
    ".p12",
    ".pfx",
    ".keystore",
)


@dataclass(frozen=True)
class KnowledgeDocument:
    """A locally ingested document with a stable source reference."""

    source_path: str
    extension: str
    content: str
    line_count: int


def _validate_relative_path(file_path: str | Path) -> Path:
    """Validate and normalize a relative document path."""

    if not isinstance(file_path, (str, Path)):
        raise ValueError("Document path must be a string or Path.")

    raw_path = str(file_path)

    if not raw_path.strip():
        raise ValueError("Document path cannot be empty.")

    if "\x00" in raw_path:
        raise ValueError("Document path contains an invalid character.")

    windows_path = PureWindowsPath(raw_path)

    if (
        Path(raw_path).is_absolute()
        or windows_path.is_absolute()
        or windows_path.drive
    ):
        raise ValueError("Document path must be relative.")

    normalized_raw = raw_path.replace("\\", "/")
    components = normalized_raw.split("/")

    if any(part in {"", ".", ".."} for part in components):
        raise ValueError("Document path contains an invalid component.")

    if any(":" in part for part in components):
        raise ValueError("Document path contains an invalid component.")

    return Path(*components)


def _is_protected_path(relative_path: Path) -> bool:
    """Identify sensitive files and protected repository directories."""

    parts = tuple(part.lower() for part in relative_path.parts)
    filename = parts[-1]

    if any(part in PROTECTED_DIRECTORIES for part in parts[:-1]):
        return True

    if filename in PROTECTED_FILENAMES:
        return True

    if filename.startswith(".env."):
        return True

    if filename.endswith(PROTECTED_SUFFIXES):
        return True

    return False

def _reject_link_components(
    root: Path,
    relative_path: Path,
) -> None:
    """Reject symbolic links and filesystem reparse points."""

    current = root

    for component in relative_path.parts:
        current = current / component

        try:
            file_stat = current.lstat()
        except OSError:
            raise ValueError(
                f"Document does not exist or cannot be inspected: "
                f"{relative_path}"
            ) from None

        is_symbolic_link = stat.S_ISLNK(file_stat.st_mode)

        # Windows reparse points include symlinks, junctions,
        # and other filesystem redirections.
        reparse_attribute = getattr(
            stat,
            "FILE_ATTRIBUTE_REPARSE_POINT",
            0x400,
        )
        is_reparse_point = bool(
            getattr(file_stat, "st_file_attributes", 0)
            & reparse_attribute
        )

        if is_symbolic_link or is_reparse_point:
            raise ValueError(
                f"Symbolic links and filesystem reparse points "
                f"cannot be ingested: {relative_path}"
            )

    if not stat.S_ISREG(file_stat.st_mode):
        raise ValueError(
            f"Document does not exist or is not a regular file: "
            f"{relative_path}"
        )


def _read_document(
    root: Path,
    relative_path: Path,
) -> KnowledgeDocument:
    """Read one validated document without executing its contents."""

    if _is_protected_path(relative_path):
        raise ValueError(
            f"Protected document cannot be ingested: {relative_path}"
        )

    _reject_link_components(root, relative_path)

    resolved_path = (root / relative_path).resolve()

    if not resolved_path.is_relative_to(root):
        raise ValueError(
            "Document path must remain inside the knowledge root."
        )

    if not resolved_path.is_file():
        raise ValueError(
            f"Document does not exist or is not a regular file: "
            f"{relative_path}"
        )

    resolved_relative_path = resolved_path.relative_to(root)

    if _is_protected_path(resolved_relative_path):
        raise ValueError(
            f"Protected document cannot be ingested: "
            f"{resolved_relative_path}"
        )

    extension = relative_path.suffix.lower()

    if extension not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Unsupported document extension: {extension or '[none]'}"
        )

    try:
        with resolved_path.open("rb") as file:
            raw_content = file.read(MAX_FILE_SIZE_BYTES + 1)
    except OSError:
        raise ValueError(
            f"Unable to read document: {relative_path}"
        ) from None

    if len(raw_content) > MAX_FILE_SIZE_BYTES:
        raise ValueError(
            f"Document exceeds the maximum size of "
            f"{MAX_FILE_SIZE_BYTES} bytes: {relative_path}"
        )

    try:
        content = raw_content.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError(
            f"Document must contain valid UTF-8 text: {relative_path}"
        ) from None

    return KnowledgeDocument(
        source_path=relative_path.as_posix(),
        extension=extension,
        content=content,
        line_count=len(content.splitlines()),
    )


def ingest_documents(
    root_directory: str | Path,
    file_paths: list[str | Path] | tuple[str | Path, ...],
) -> tuple[KnowledgeDocument, ...]:
    """
    Ingest explicitly selected text documents from a knowledge root.

    Files are read locally. Their contents are never executed, imported,
    indexed externally, or transmitted to an AI provider.
    """

    if not isinstance(root_directory, (str, Path)):
        raise ValueError("Knowledge root must be a string or Path.")

    if not isinstance(file_paths, (list, tuple)):
        raise ValueError("Document paths must be a list or tuple.")

    if not file_paths:
        raise ValueError("At least one document path is required.")

    if len(file_paths) > MAX_FILES_PER_INGESTION:
        raise ValueError(
            f"At most {MAX_FILES_PER_INGESTION} documents "
            "may be ingested at once."
        )

    raw_root = str(root_directory)

    if not raw_root.strip():
        raise ValueError("Knowledge root cannot be empty.")

    if "\x00" in raw_root:
        raise ValueError("Knowledge root contains an invalid character.")

    root = Path(root_directory).expanduser().resolve()

    if not root.exists() or not root.is_dir():
        raise ValueError("Knowledge root must be an existing directory.")

    documents = []
    seen_paths = set()
    total_size = 0

    for file_path in file_paths:
        relative_path = _validate_relative_path(file_path)
        normalized_key = relative_path.as_posix().casefold()

        if normalized_key in seen_paths:
            raise ValueError(
                f"Duplicate document path: {relative_path}"
            )

        seen_paths.add(normalized_key)

        document = _read_document(root, relative_path)
        total_size += len(document.content.encode("utf-8"))

        if total_size > MAX_TOTAL_INGESTION_BYTES:
            raise ValueError(
                "Total ingestion size exceeds the maximum of "
                f"{MAX_TOTAL_INGESTION_BYTES} bytes."
            )

        documents.append(document)

    return tuple(documents)
