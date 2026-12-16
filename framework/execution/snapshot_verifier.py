
"""Independent verification of materialized execution source snapshots.

This module checks that a snapshot directory still matches its immutable
manifest. It does not provide filesystem isolation or eliminate
time-of-check/time-of-use races.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path
import stat
from typing import Final

from framework.execution.snapshot import ExecutionSourceSnapshot
from framework.execution.snapshot_manifest import (
    ExecutionSnapshotManifest,
    MAX_SNAPSHOT_FILE_SIZE_BYTES,
    MAX_SNAPSHOT_TOTAL_SIZE_BYTES,
    validate_snapshot_relative_path,
)


_READ_CHUNK_SIZE: Final[int] = 64 * 1024


class SnapshotVerificationError(RuntimeError):
    """Raised when a materialized snapshot fails integrity verification."""


@dataclass(frozen=True, slots=True)
class SnapshotVerificationResult:
    """Immutable evidence that a snapshot matched its manifest."""

    snapshot_fingerprint: str
    verified_file_count: int
    total_size_bytes: int


class SnapshotDirectoryVerifier:
    """Verify a materialized snapshot without modifying its contents."""

    @staticmethod
    def _is_reparse_point(metadata: os.stat_result) -> bool:
        attributes = getattr(metadata, "st_file_attributes", 0)
        reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
        return bool(attributes & reparse_flag)

    @classmethod
    def _require_real_directory(cls, directory: Path) -> None:
        """Require every component of the absolute path to be a real directory."""

        try:
            absolute_directory = directory.absolute()
            components = (absolute_directory, *absolute_directory.parents)

            for component in reversed(components):
                metadata = component.lstat()

                if (
                    stat.S_ISLNK(metadata.st_mode)
                    or cls._is_reparse_point(metadata)
                    or not stat.S_ISDIR(metadata.st_mode)
                ):
                    raise SnapshotVerificationError(
                        "Snapshot root and its ancestors must be real directories."
                    )

        except OSError as exc:
            raise SnapshotVerificationError(
                "Snapshot directory or an ancestor is unavailable."
            ) from exc

    @classmethod
    def _read_verified_file(
        cls,
        path: Path,
        expected_size: int,
        expected_digest: str,
        expected_git_mode: str,
    ) -> int:
        """Read one regular file and verify its size and SHA-256 digest."""

        try:
            before = path.lstat()
        except OSError as exc:
            raise SnapshotVerificationError(
                "A snapshot file is unavailable."
            ) from exc

        if (
            stat.S_ISLNK(before.st_mode)
            or cls._is_reparse_point(before)
            or not stat.S_ISREG(before.st_mode)
        ):
            raise SnapshotVerificationError(
                "Snapshot entries must be regular files, not links or special files."
            )

        if before.st_size != expected_size:
            raise SnapshotVerificationError(
                "A snapshot file has an unexpected size."
            )

        if expected_size > MAX_SNAPSHOT_FILE_SIZE_BYTES:
            raise SnapshotVerificationError(
                "A snapshot file exceeds the permitted size."
            )

        if os.name == "posix":
            expected_mode = (
                0o755 if expected_git_mode == "100755" else 0o644
            )
            actual_mode = stat.S_IMODE(before.st_mode)

            if actual_mode != expected_mode:
                raise SnapshotVerificationError(
                    "A snapshot file has unexpected permissions."
                )

        flags = os.O_RDONLY
        flags |= getattr(os, "O_BINARY", 0)
        flags |= getattr(os, "O_NOFOLLOW", 0)
        flags |= getattr(os, "O_NONBLOCK", 0)

        try:
            descriptor = os.open(path, flags)
        except OSError as exc:
            raise SnapshotVerificationError(
                "A snapshot file could not be opened safely."
            ) from exc

        digest = hashlib.sha256()
        bytes_read = 0

        try:
            opened = os.fstat(descriptor)

            if (
                not stat.S_ISREG(opened.st_mode)
                or opened.st_size != expected_size
                or opened.st_dev != before.st_dev
                or opened.st_ino != before.st_ino
                or (
                    os.name == "posix"
                    and stat.S_IMODE(opened.st_mode) != expected_mode
                )
            ):
                raise SnapshotVerificationError(
                    "A snapshot file changed while being opened."
                )

            while True:
                try:
                    chunk = os.read(descriptor, _READ_CHUNK_SIZE)
                except OSError as exc:
                    raise SnapshotVerificationError(
                        "A snapshot file could not be read safely."
                    ) from exc

                if not chunk:
                    break

                bytes_read += len(chunk)

                if bytes_read > expected_size:
                    raise SnapshotVerificationError(
                        "A snapshot file grew during verification."
                    )

                digest.update(chunk)

            after = os.fstat(descriptor)

            if (
                bytes_read != expected_size
                or after.st_size != expected_size
                or after.st_dev != opened.st_dev
                or after.st_ino != opened.st_ino
                or after.st_mtime_ns != opened.st_mtime_ns
                or after.st_ctime_ns != opened.st_ctime_ns
                or (
                    os.name == "posix"
                    and stat.S_IMODE(after.st_mode) != expected_mode
                )
            ):
                raise SnapshotVerificationError(
                    "A snapshot file changed during verification."
                )


        finally:
            os.close(descriptor)

        if digest.hexdigest() != expected_digest:
            raise SnapshotVerificationError(
                "A snapshot file's content digest does not match its manifest."
            )

        return bytes_read

    def verify(
        self,
        snapshot: ExecutionSourceSnapshot,
    ) -> SnapshotVerificationResult:
        """Verify the complete directory against the supplied manifest."""

        if type(snapshot) is not ExecutionSourceSnapshot:
            raise TypeError(
                "snapshot must be an exact ExecutionSourceSnapshot."
            )

        try:
            if type(snapshot.manifest) is not ExecutionSnapshotManifest:
                raise TypeError(
                    "manifest must be an exact ExecutionSnapshotManifest."
                )

            validated_manifest = snapshot.manifest.validated_copy()

            snapshot = ExecutionSourceSnapshot(
                snapshot_directory=snapshot.snapshot_directory,
                repository_fingerprint=snapshot.repository_fingerprint,
                revision=snapshot.revision,
                tree=snapshot.tree,
                fingerprint=snapshot.fingerprint,
                file_count=snapshot.file_count,
                total_size_bytes=snapshot.total_size_bytes,
                manifest=validated_manifest,
            )

        except (TypeError, ValueError, AttributeError) as exc:
            raise SnapshotVerificationError(
                "Snapshot metadata or manifest is invalid."
            ) from exc

        manifest = snapshot.manifest

        if not 1 <= len(manifest.files) <= 500:
            raise SnapshotVerificationError(
                "Snapshot manifest has an invalid file count."
            )

        if manifest.total_size_bytes > MAX_SNAPSHOT_TOTAL_SIZE_BYTES:
            raise SnapshotVerificationError(
                "Snapshot manifest exceeds the permitted total size."
            )

        expected_files = {}
        expected_directories = set()

        for item in manifest.files:
            try:
                validate_snapshot_relative_path(item.relative_path)
            except (TypeError, ValueError) as exc:
                raise SnapshotVerificationError(
                    "Snapshot manifest contains an unsafe file path."
                ) from exc

            if item.size_bytes > MAX_SNAPSHOT_FILE_SIZE_BYTES:
                raise SnapshotVerificationError(
                    "Snapshot manifest contains an oversized file."
                )

            expected_files[item.relative_path] = item

            parts = item.relative_path.split("/")

            for index in range(1, len(parts)):
                expected_directories.add("/".join(parts[:index]))

        root = Path(snapshot.snapshot_directory)
        self._require_real_directory(root)

        discovered_files = set()
        discovered_directories = set()

        def inspect_directory(
            directory: Path,
            relative_parent: str,
        ) -> None:
            try:
                with os.scandir(directory) as entries:
                    for entry in entries:
                        relative_path = (
                            f"{relative_parent}/{entry.name}"
                            if relative_parent
                            else entry.name
                        )

                        try:
                            metadata = entry.stat(follow_symlinks=False)
                        except OSError as exc:
                            raise SnapshotVerificationError(
                                "A snapshot entry could not be inspected."
                            ) from exc

                        if (
                            stat.S_ISLNK(metadata.st_mode)
                            or self._is_reparse_point(metadata)
                        ):
                            raise SnapshotVerificationError(
                                "Snapshot directories cannot contain symbolic links or reparse points."
                            )

                        if stat.S_ISDIR(metadata.st_mode):
                            if relative_path not in expected_directories:
                                raise SnapshotVerificationError(
                                    "Snapshot contains an unexpected directory."
                                )

                            discovered_directories.add(relative_path)
                            inspect_directory(
                                Path(entry.path),
                                relative_path,
                            )

                        elif stat.S_ISREG(metadata.st_mode):
                            if relative_path not in expected_files:
                                raise SnapshotVerificationError(
                                    "Snapshot contains an unexpected file."
                                )

                            discovered_files.add(relative_path)

                        else:
                            raise SnapshotVerificationError(
                                "Snapshot contains a non-regular filesystem entry."
                            )

            except OSError as exc:
                raise SnapshotVerificationError(
                    "A snapshot directory could not be inspected."
                ) from exc

        inspect_directory(root, "")

        if discovered_files != set(expected_files):
            raise SnapshotVerificationError(
                "Snapshot files do not match the manifest."
            )

        if discovered_directories != expected_directories:
            raise SnapshotVerificationError(
                "Snapshot directory structure does not match the manifest."
            )

        verified_total = 0

        for relative_path, item in expected_files.items():
            path = root.joinpath(*relative_path.split("/"))

            verified_total += self._read_verified_file(
                path,
                item.size_bytes,
                item.content_sha256,
                item.git_mode,
            )

        if verified_total != manifest.total_size_bytes:
            raise SnapshotVerificationError(
                "Verified snapshot size does not match the manifest."
            )

        return SnapshotVerificationResult(
            snapshot_fingerprint=manifest.fingerprint,
            verified_file_count=len(expected_files),
            total_size_bytes=verified_total,
        )
