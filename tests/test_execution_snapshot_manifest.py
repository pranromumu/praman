
from dataclasses import FrozenInstanceError

import pytest

from framework.execution.snapshot_manifest import (
    MAX_SNAPSHOT_FILE_SIZE_BYTES,
    MAX_SNAPSHOT_FILES,
    MAX_SNAPSHOT_TOTAL_SIZE_BYTES,
    ExecutionSnapshotFile,
    ExecutionSnapshotManifest,
)


REPOSITORY_FINGERPRINT = "a" * 64
REVISION = "b" * 40
TREE = "c" * 40
GIT_OBJECT_ID = "d" * 40
CONTENT_SHA256 = "e" * 64


def make_file(
    relative_path="README.md",
    *,
    git_mode="100644",
    git_object_id=GIT_OBJECT_ID,
    size_bytes=10,
    content_sha256=CONTENT_SHA256,
):
    return ExecutionSnapshotFile(
        relative_path=relative_path,
        git_mode=git_mode,
        git_object_id=git_object_id,
        size_bytes=size_bytes,
        content_sha256=content_sha256,
    )


def make_manifest(files=None, *, total_size_bytes=None):
    if files is None:
        files = (make_file(),)

    if total_size_bytes is None:
        total_size_bytes = sum(item.size_bytes for item in files)

    return ExecutionSnapshotManifest(
        repository_fingerprint=REPOSITORY_FINGERPRINT,
        revision=REVISION,
        tree=TREE,
        files=files,
        total_size_bytes=total_size_bytes,
    )


def test_file_record_accepts_valid_metadata():
    item = make_file(
        relative_path="tests/test_example.py",
        git_mode="100755",
    )

    assert item.relative_path == "tests/test_example.py"
    assert item.git_mode == "100755"
    assert item.git_object_id == GIT_OBJECT_ID
    assert item.size_bytes == 10
    assert item.content_sha256 == CONTENT_SHA256


def test_manifest_accepts_valid_metadata():
    files = (
        make_file("README.md", size_bytes=10),
        make_file("tests/test_example.py", size_bytes=20),
    )

    manifest = make_manifest(files)

    assert manifest.files == files
    assert manifest.total_size_bytes == 30
    assert len(manifest.fingerprint) == 64


@pytest.mark.parametrize(
    "relative_path",
    [
        "",
        "/absolute/path.py",
        "../outside.py",
        "folder/../outside.py",
        "./file.py",
        "folder//file.py",
        "folder\\file.py",
        "folder/file:name.py",
        "folder/file?.py",
        "folder/file*.py",
        "folder/file|name.py",
        "folder/file<name.py",
        "folder/file>name.py",
        "folder/CON",
        "folder/NUL.txt",
        "folder/COM1.log",
        "folder/LPT9",
        "folder/trailing.",
        "folder/trailing ",
        ".git/config",
        "folder/.GIT/config",
        "folder/" + "a" * 510,
        "folder/" + "\x01" + "file.py",
    ],
)
def test_file_record_rejects_unsafe_paths(relative_path):
    with pytest.raises(ValueError):
        make_file(relative_path)


def test_file_record_rejects_non_nfc_unicode_path():
    decomposed_path = "cafe\u0301.py"

    with pytest.raises(ValueError, match="NFC"):
        make_file(decomposed_path)


def test_file_record_rejects_invalid_git_mode():
    with pytest.raises(ValueError, match="git_mode"):
        make_file(git_mode="100664")


@pytest.mark.parametrize(
    "object_id",
    [
        "",
        "A" * 40,
        "g" * 40,
        "a" * 39,
        "a" * 41,
    ],
)
def test_file_record_rejects_invalid_git_object_id(object_id):
    with pytest.raises(ValueError, match="git_object_id"):
        make_file(git_object_id=object_id)


@pytest.mark.parametrize(
    "size_bytes",
    [
        -1,
        True,
        1.5,
        "10",
        MAX_SNAPSHOT_FILE_SIZE_BYTES + 1,
    ],
)
def test_file_record_rejects_invalid_size(size_bytes):
    with pytest.raises(ValueError, match="size_bytes"):
        make_file(size_bytes=size_bytes)


@pytest.mark.parametrize(
    "content_sha256",
    [
        "",
        "A" * 64,
        "g" * 64,
        "a" * 63,
        "a" * 65,
    ],
)
def test_file_record_rejects_invalid_content_hash(content_sha256):
    with pytest.raises(ValueError, match="content_sha256"):
        make_file(content_sha256=content_sha256)


def test_file_record_is_immutable():
    item = make_file()

    with pytest.raises(FrozenInstanceError):
        item.size_bytes = 100


@pytest.mark.parametrize(
    "field,value",
    [
        ("repository_fingerprint", "x" * 64),
        ("revision", "x" * 40),
        ("tree", "x" * 40),
    ],
)
def test_manifest_rejects_invalid_identity_digest(field, value):
    arguments = {
        "repository_fingerprint": REPOSITORY_FINGERPRINT,
        "revision": REVISION,
        "tree": TREE,
        "files": (make_file(),),
        "total_size_bytes": 10,
    }
    arguments[field] = value

    with pytest.raises(ValueError):
        ExecutionSnapshotManifest(**arguments)


def test_manifest_rejects_revision_and_tree_with_different_object_formats():
    with pytest.raises(ValueError, match="same Git object format"):
        ExecutionSnapshotManifest(
            repository_fingerprint=REPOSITORY_FINGERPRINT,
            revision="b" * 40,
            tree="c" * 64,
            files=(make_file(),),
            total_size_bytes=10,
        )


def test_manifest_accepts_sha256_git_object_format():
    manifest = ExecutionSnapshotManifest(
        repository_fingerprint=REPOSITORY_FINGERPRINT,
        revision="b" * 64,
        tree="c" * 64,
        files=(
            make_file(git_object_id="d" * 64),
        ),
        total_size_bytes=10,
    )

    assert len(manifest.fingerprint) == 64

def test_manifest_rejects_file_object_id_with_wrong_repository_format():
    with pytest.raises(ValueError, match="repository object format"):
        make_manifest(
            (
                make_file(git_object_id="d" * 64),
            )
        )


def test_manifest_rejects_sha256_repository_with_sha1_file_object_id():
    with pytest.raises(ValueError, match="repository object format"):
        ExecutionSnapshotManifest(
            repository_fingerprint=REPOSITORY_FINGERPRINT,
            revision="b" * 64,
            tree="c" * 64,
            files=(make_file(git_object_id="d" * 40),),
            total_size_bytes=10,
        )


def test_manifest_rejects_mutable_file_collection():
    with pytest.raises(ValueError, match="immutable tuple"):
        make_manifest([make_file()])

def test_canonical_serialization_rejects_mutated_file_collection():
    manifest = make_manifest()

    object.__setattr__(manifest, "files", [make_file()])

    with pytest.raises(ValueError, match="immutable tuple"):
        manifest.to_canonical_bytes()

def test_manifest_fingerprint_rejects_mutated_file_record():
    item = make_file()
    manifest = make_manifest((item,))

    object.__setattr__(item, "size_bytes", -1)

    with pytest.raises(ValueError, match="size_bytes"):
        _ = manifest.fingerprint


def test_manifest_rejects_empty_file_collection():
    with pytest.raises(ValueError, match="between 1"):
        make_manifest(())


def test_manifest_rejects_too_many_files():
    files = tuple(
        make_file(f"file_{index:04d}.txt")
        for index in range(MAX_SNAPSHOT_FILES + 1)
    )

    with pytest.raises(ValueError, match="between 1"):
        make_manifest(files)


def test_manifest_rejects_wrong_file_record_type():
    with pytest.raises(ValueError, match="ExecutionSnapshotFile"):
        ExecutionSnapshotManifest(
            repository_fingerprint=REPOSITORY_FINGERPRINT,
            revision=REVISION,
            tree=TREE,
            files=(object(),),
            total_size_bytes=0,
        )


def test_manifest_rejects_unsorted_file_paths():
    files = (
        make_file("z_file.py"),
        make_file("a_file.py"),
    )

    with pytest.raises(ValueError, match="ordered"):
        make_manifest(files)


def test_manifest_rejects_duplicate_paths():
    files = (
        make_file("same.py"),
        make_file("same.py"),
    )

    with pytest.raises(ValueError, match="duplicate"):
        make_manifest(files)


def test_manifest_rejects_case_insensitive_path_collisions():
    files = (
        make_file("Tests/test_example.py"),
        make_file("tests/test_example.py"),
    )

    with pytest.raises(ValueError, match="case-insensitive"):
        make_manifest(files)

def test_manifest_rejects_case_insensitive_directory_collisions():
    files = (
        make_file("ProjectA/file1.py"),
        make_file("projecta/file2.py"),
    )

    with pytest.raises(ValueError, match="case-insensitive"):
        make_manifest(files)


def test_manifest_rejects_case_insensitive_file_directory_conflicts():
    files = (
        make_file("Package"),
        make_file("package/module.py"),
    )

    with pytest.raises(ValueError, match="case-insensitive"):
        make_manifest(files)


def test_manifest_rejects_file_directory_conflict():
    files = (
        make_file("package"),
        make_file("package/module.py"),
    )

    with pytest.raises(ValueError, match="parent directory"):
        make_manifest(files)


@pytest.mark.parametrize(
    "total_size_bytes",
    [
        -1,
        True,
        10.0,
        "10",
        11,
    ],
)
def test_manifest_rejects_invalid_or_inconsistent_total_size(
    total_size_bytes,
):
    with pytest.raises(ValueError, match="total_size_bytes"):
        make_manifest(total_size_bytes=total_size_bytes)


def test_manifest_rejects_total_size_above_limit():
    files = tuple(
        make_file(
            f"file_{index:02d}.bin",
            size_bytes=MAX_SNAPSHOT_FILE_SIZE_BYTES,
        )
        for index in range(
            MAX_SNAPSHOT_TOTAL_SIZE_BYTES
            // MAX_SNAPSHOT_FILE_SIZE_BYTES
            + 1
        )
    )

    with pytest.raises(ValueError, match="maximum total source size"):
        make_manifest(files)


def test_manifest_is_immutable():
    manifest = make_manifest()

    with pytest.raises(FrozenInstanceError):
        manifest.total_size_bytes = 100


def test_manifest_fingerprint_is_deterministic():
    first = make_manifest(
        (
            make_file("a.py", size_bytes=10),
            make_file("b.py", size_bytes=20),
        )
    )

    second = make_manifest(
        (
            make_file("a.py", size_bytes=10),
            make_file("b.py", size_bytes=20),
        )
    )

    assert first.to_canonical_bytes() == second.to_canonical_bytes()
    assert first.fingerprint == second.fingerprint


@pytest.mark.parametrize(
    "changed_file",
    [
        make_file("a.py", git_mode="100755"),
        make_file("a.py", git_object_id="f" * 40),
        make_file("a.py", size_bytes=11),
        make_file("a.py", content_sha256="f" * 64),
    ],
)
def test_manifest_fingerprint_changes_when_file_metadata_changes(
    changed_file,
):
    original = make_manifest((make_file("a.py"),))
    changed = make_manifest((changed_file,))

    assert original.fingerprint != changed.fingerprint


def test_manifest_fingerprint_changes_when_file_path_changes():
    original = make_manifest((make_file("a.py"),))
    changed = make_manifest((make_file("b.py"),))

    assert original.fingerprint != changed.fingerprint


def test_manifest_fingerprint_changes_when_repository_identity_changes():
    original = make_manifest()

    changed = ExecutionSnapshotManifest(
        repository_fingerprint="f" * 64,
        revision=REVISION,
        tree=TREE,
        files=(make_file(),),
        total_size_bytes=10,
    )

    assert original.fingerprint != changed.fingerprint
