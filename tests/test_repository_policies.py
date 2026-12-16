
import pytest

from framework.repository.policies import (
    EXCLUDED_FILE_SUFFIXES,
    MAX_DIRECTORY_DEPTH,
    MAX_DISCOVERED_FILES,
    MAX_FILE_SIZE_BYTES,
    MAX_TOTAL_DISCOVERED_BYTES,
    PROTECTED_DIRECTORIES,
    PROTECTED_FILENAMES,
    PROTECTED_SUFFIXES,
    SUPPORTED_EXTENSIONS,
    SUPPORTED_FILENAMES,
    is_protected_directory,
    is_protected_file,
    is_supported_file,
)


def test_resource_limits_are_positive():
    assert MAX_DISCOVERED_FILES > 0
    assert MAX_FILE_SIZE_BYTES > 0
    assert MAX_TOTAL_DISCOVERED_BYTES > 0
    assert MAX_DIRECTORY_DEPTH > 0


@pytest.mark.parametrize(
    "directory",
    sorted(PROTECTED_DIRECTORIES),
)
def test_protected_directories_are_excluded(directory):
    assert is_protected_directory(directory)


@pytest.mark.parametrize(
    "directory",
    [
        ".GIT",
        ".VENV",
        "NODE_MODULES",
        "__PYCACHE__",
        ".AWS",
    ],
)
def test_protected_directory_matching_is_case_insensitive(directory):
    assert is_protected_directory(directory)


@pytest.mark.parametrize(
    "directory",
    [
        "framework",
        "tests",
        "docs",
        "examples",
    ],
)
def test_normal_directories_are_not_protected(directory):
    assert not is_protected_directory(directory)


@pytest.mark.parametrize(
    "filename",
    sorted(PROTECTED_FILENAMES),
)
def test_protected_filenames_are_excluded(filename):
    assert is_protected_file(filename)


@pytest.mark.parametrize(
    "filename",
    [
        ".env.development",
        ".env.production",
        ".env.test",
        ".ENV.LOCAL",
    ],
)
def test_environment_files_are_excluded(filename):
    assert is_protected_file(filename)


@pytest.mark.parametrize(
    "filename",
    [
        "private.pem",
        "server.key",
        "certificate.p12",
        "certificate.pfx",
        "application.keystore",
    ],
)
def test_sensitive_file_extensions_are_excluded(filename):
    assert is_protected_file(filename)


@pytest.mark.parametrize(
    "filename",
    [
        "module.py.bak",
        "README.md.backup",
        "config.yaml.orig",
        "patch.rej",
        "notes.swp",
        "notes.swo",
        "temporary.tmp",
        "module.pyc",
    ],
)
def test_generated_and_backup_files_are_excluded(filename):
    assert is_protected_file(filename)


def test_excluded_suffix_policy_is_defined():
    assert ".bak" in EXCLUDED_FILE_SUFFIXES
    assert ".backup" in EXCLUDED_FILE_SUFFIXES
    assert ".pyc" in EXCLUDED_FILE_SUFFIXES


def test_protected_suffix_policy_is_defined():
    assert ".pem" in PROTECTED_SUFFIXES
    assert ".key" in PROTECTED_SUFFIXES
    assert ".p12" in PROTECTED_SUFFIXES
    assert ".pfx" in PROTECTED_SUFFIXES


@pytest.mark.parametrize(
    "filename",
    [
        "module.py",
        "module.pyi",
        "README.md",
        "guide.rst",
        "notes.txt",
        "config.yaml",
        "config.yml",
        "data.json",
        "pyproject.toml",
        "settings.ini",
        "settings.cfg",
        "settings.conf",
        "document.xml",
        "page.html",
        "styles.css",
        "application.js",
        "component.jsx",
        "application.ts",
        "component.tsx",
        "script.sh",
        "setup.ps1",
        "database.sql",
        "infrastructure.tf",
        "infrastructure.hcl",
    ],
)
def test_supported_extensions_are_recognized(filename):
    assert is_supported_file(filename)


@pytest.mark.parametrize(
    "filename",
    [
        "Dockerfile",
        "Makefile",
        "GNUmakefile",
        "Procfile",
        "LICENSE",
        "NOTICE",
        ".gitignore",
        ".dockerignore",
    ],
)
def test_supported_extensionless_filenames_are_recognized(filename):
    assert is_supported_file(filename)


@pytest.mark.parametrize(
    "filename",
    [
        "image.png",
        "photo.jpg",
        "archive.zip",
        "package.whl",
        "program.exe",
        "unknown.bin",
        "document.pdf",
        "database.db",
    ],
)
def test_unsupported_file_types_are_rejected(filename):
    assert not is_supported_file(filename)


def test_supported_extensions_are_lowercase():
    assert all(
        extension == extension.casefold()
        for extension in SUPPORTED_EXTENSIONS
    )


def test_supported_filename_matching_is_case_insensitive():
    assert is_supported_file("DOCKERFILE")
    assert is_supported_file("README.MD")
    assert is_supported_file("CONFIG.YAML")


def test_protected_file_matching_is_case_insensitive():
    assert is_protected_file("CREDENTIALS.JSON")
    assert is_protected_file("PRIVATE.PEM")
    assert is_protected_file("MODULE.PY.BAK")


@pytest.mark.parametrize(
    "value",
    [
        "",
        None,
        123,
        True,
    ],
)
def test_invalid_directory_names_are_protected(value):
    assert is_protected_directory(value)


@pytest.mark.parametrize(
    "value",
    [
        "",
        None,
        123,
        True,
    ],
)
def test_invalid_filenames_are_protected(value):
    assert is_protected_file(value)


@pytest.mark.parametrize(
    "value",
    [
        "",
        None,
        123,
        True,
    ],
)
def test_invalid_supported_file_names_are_rejected(value):
    assert not is_supported_file(value)
