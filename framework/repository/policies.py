
"""Security policies and resource limits for PRAMAN Repo Guardian."""

from pathlib import PurePath


# Resource limits
MAX_DISCOVERED_FILES = 500
MAX_DISCOVERED_DIRECTORIES = 10_000
MAX_FILE_SIZE_BYTES = 1_048_576
MAX_TOTAL_DISCOVERED_BYTES = 20_971_520
MAX_DIRECTORY_DEPTH = 20


# Text-based file types eligible for repository inspection.
SUPPORTED_EXTENSIONS = frozenset(
    {
        ".py",
        ".pyi",
        ".md",
        ".rst",
        ".txt",
        ".yaml",
        ".yml",
        ".json",
        ".toml",
        ".ini",
        ".cfg",
        ".conf",
        ".xml",
        ".html",
        ".css",
        ".js",
        ".jsx",
        ".ts",
        ".tsx",
        ".sh",
        ".ps1",
        ".bat",
        ".sql",
        ".tf",
        ".hcl",
    }
)


# Extensionless text files explicitly eligible for inspection.
SUPPORTED_FILENAMES = frozenset(
    {
        "dockerfile",
        "makefile",
        "gnumakefile",
        "procfile",
        "license",
        "notice",
        ".gitignore",
        ".dockerignore",
    }
)


# Directories that must never be traversed.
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
        ".ssh",
        ".aws",
        ".docker",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".tox",
        ".nox",
        ".terraform",
        ".next",
        ".cache",
        "site-packages",
        "artifacts",
        "build",
        "dist",
        "dist-phase2",
        "dist-review",
        "fresh-review",
        "wheel-review",
        "sdist-review",
        "coverage",
        "htmlcov",
        "praman.egg-info",
    }
)


# Files that must never be inspected.
PROTECTED_FILENAMES = frozenset(
    {
        ".env",
        "qa-engine.local-test.yaml",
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
        "id_rsa",
        "id_dsa",
        "id_ed25519",
        "id_ecdsa",
        ".netrc",
        ".npmrc",
        ".pypirc",
        ".git-credentials",
    }
)


# Sensitive file extensions.
PROTECTED_SUFFIXES = (
    ".pem",
    ".key",
    ".p12",
    ".pfx",
    ".keystore",
)


# Generated, temporary and backup files.
EXCLUDED_FILE_SUFFIXES = (
    ".bak",
    ".backup",
    ".orig",
    ".rej",
    ".swp",
    ".swo",
    ".tmp",
    ".pyc",
)


def is_protected_directory(name: str) -> bool:
    """Return whether a directory name is excluded from traversal."""

    if not isinstance(name, str) or not name:
        return True

    return name.casefold() in PROTECTED_DIRECTORIES


def is_protected_file(name: str) -> bool:
    """Return whether a filename is sensitive or generated."""

    if not isinstance(name, str) or not name:
        return True

    normalized_name = name.casefold()

    if normalized_name in PROTECTED_FILENAMES:
        return True

    if normalized_name.startswith(".env."):
        return True

    if normalized_name.endswith(PROTECTED_SUFFIXES):
        return True

    if normalized_name.endswith(EXCLUDED_FILE_SUFFIXES):
        return True

    return False


def is_supported_file(name: str) -> bool:
    """Return whether a filename has an explicitly supported text type."""

    if not isinstance(name, str) or not name:
        return False

    normalized_name = name.casefold()

    if normalized_name in SUPPORTED_FILENAMES:
        return True

    return PurePath(normalized_name).suffix in SUPPORTED_EXTENSIONS