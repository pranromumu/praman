
"""Immutable data contracts for PRAMAN's controlled execution worker.

These contracts describe approved worker inputs and bounded execution
results. They do not authenticate authorization, execute code, or
provide process isolation.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
import re
from uuid import UUID

from framework.execution.authorization import ExecutionAuthorization
from framework.execution.environment import (
    ExecutionEnvironmentProfile,
    fingerprint_execution_environment,
)
from framework.execution.snapshot import ExecutionSourceSnapshot
from framework.execution.snapshot_manifest import (
    ExecutionSnapshotFile,
    ExecutionSnapshotManifest,
)


_IDENTIFIER_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,63}$")

MAX_DURATION_MS = 86_400_000
MAX_TEST_COUNT = 1_000_000


class WorkerExecutionStatus(str, Enum):
    """Possible outcomes of a controlled worker execution."""

    PASSED = "passed"
    FAILED = "failed"
    TIMED_OUT = "timed_out"
    INFRASTRUCTURE_FAILED = "infrastructure_failed"
    SECURITY_FAILED = "security_failed"
    CANCELLED = "cancelled"


def _validate_utc_datetime(value: object, field_name: str) -> None:
    if type(value) is not datetime:
        raise TypeError(f"{field_name} must be a datetime.")

    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware.")

    if value.utcoffset() != timezone.utc.utcoffset(value):
        raise ValueError(f"{field_name} must use UTC.")


def _validate_execution_id(value: object) -> None:
    if type(value) is not str:
        raise TypeError("execution_id must be a UUID string.")

    try:
        parsed = UUID(value)
    except ValueError as exc:
        raise ValueError("execution_id must be a valid UUID.") from exc

    if str(parsed) != value:
        raise ValueError(
            "execution_id must use canonical lowercase UUID format."
        )


def _copy_environment_profile(
    profile: ExecutionEnvironmentProfile,
) -> ExecutionEnvironmentProfile:
    """Reconstruct and revalidate every environment setting."""

    if type(profile) is not ExecutionEnvironmentProfile:
        raise TypeError(
            "environment_profile must be an exact "
            "ExecutionEnvironmentProfile."
        )

    return ExecutionEnvironmentProfile(
        profile_id=profile.profile_id,
        worker_image_digest=profile.worker_image_digest,
        python_version=profile.python_version,
        dependency_fingerprint=profile.dependency_fingerprint,
        isolation_backend=profile.isolation_backend,
        isolation_backend_version=profile.isolation_backend_version,
        network_policy=profile.network_policy,
        cpu_limit_millis=profile.cpu_limit_millis,
        memory_limit_bytes=profile.memory_limit_bytes,
        process_limit=profile.process_limit,
        scratch_limit_bytes=profile.scratch_limit_bytes,
        output_limit_bytes=profile.output_limit_bytes,
        read_only_root=profile.read_only_root,
    )


def _copy_source_snapshot(
    snapshot: ExecutionSourceSnapshot,
) -> ExecutionSourceSnapshot:
    """Reconstruct the snapshot and its complete nested manifest."""

    if type(snapshot) is not ExecutionSourceSnapshot:
        raise TypeError(
            "source_snapshot must be an exact ExecutionSourceSnapshot."
        )

    if type(snapshot.manifest) is not ExecutionSnapshotManifest:
        raise TypeError(
            "source snapshot manifest must be an exact "
            "ExecutionSnapshotManifest."
        )

    files = tuple(
        ExecutionSnapshotFile(
            relative_path=item.relative_path,
            git_mode=item.git_mode,
            git_object_id=item.git_object_id,
            size_bytes=item.size_bytes,
            content_sha256=item.content_sha256,
        )
        for item in snapshot.manifest.files
        if type(item) is ExecutionSnapshotFile
    )

    if len(files) != len(snapshot.manifest.files):
        raise TypeError(
            "Snapshot manifest contains an invalid file entry."
        )

    manifest = ExecutionSnapshotManifest(
        repository_fingerprint=snapshot.manifest.repository_fingerprint,
        revision=snapshot.manifest.revision,
        tree=snapshot.manifest.tree,
        files=files,
        total_size_bytes=snapshot.manifest.total_size_bytes,
    )

    return ExecutionSourceSnapshot(
        snapshot_directory=snapshot.snapshot_directory,
        repository_fingerprint=snapshot.repository_fingerprint,
        revision=snapshot.revision,
        tree=snapshot.tree,
        fingerprint=snapshot.fingerprint,
        file_count=snapshot.file_count,
        total_size_bytes=snapshot.total_size_bytes,
        manifest=manifest,
    )


@dataclass(frozen=True)
class WorkerExecutionRequest:
    """Inputs for one approved worker execution.

    The authorization object is a data-transfer contract, not proof of
    trusted journal verification. A trusted host must establish
    authorization before constructing or dispatching this request.

    The backend must independently verify the materialized snapshot
    immediately before use and enforce the environment profile and
    isolation requirements.
    """

    authorization: ExecutionAuthorization
    source_snapshot: ExecutionSourceSnapshot
    environment_profile: ExecutionEnvironmentProfile

    def __post_init__(self) -> None:
        if type(self.authorization) is not ExecutionAuthorization:
            raise TypeError(
                "authorization must be an exact ExecutionAuthorization."
            )

        # ExecutionAuthorization reconstructs and validates its nested
        # manifest, repository snapshot, and approval consumption.
        authorization = ExecutionAuthorization(
            manifest=self.authorization.manifest,
            repository_snapshot=self.authorization.repository_snapshot,
            consumption=self.authorization.consumption,
        )

        snapshot = _copy_source_snapshot(self.source_snapshot)
        environment = _copy_environment_profile(
            self.environment_profile
        )

        expected_environment_fingerprint = (
            fingerprint_execution_environment(environment)
        )

        manifest = authorization.manifest
        repository = authorization.repository_snapshot

        if (
            manifest.environment_fingerprint
            != expected_environment_fingerprint
        ):
            raise ValueError(
                "Environment profile does not match the approved manifest."
            )

        if snapshot.repository_fingerprint != repository.fingerprint:
            raise ValueError(
                "Source snapshot does not match the authorized repository."
            )

        if snapshot.revision != repository.revision:
            raise ValueError(
                "Source snapshot does not match the authorized revision."
            )

        if snapshot.tree != repository.tree:
            raise ValueError(
                "Source snapshot does not match the authorized Git tree."
            )

        snapshot_paths = {
            item.relative_path for item in snapshot.manifest.files
        }

        missing_paths = (
            set(manifest.test_paths) - snapshot_paths
        )

        if missing_paths:
            raise ValueError(
                "Approved test paths are missing from the source snapshot."
            )

        object.__setattr__(self, "authorization", authorization)
        object.__setattr__(self, "source_snapshot", snapshot)
        object.__setattr__(self, "environment_profile", environment)


@dataclass(frozen=True)
class WorkerExecutionResult:
    """Bounded metadata describing one worker execution.

    Raw test output, source code, credentials, and arbitrary error messages
    are deliberately excluded. Detailed evidence belongs in a separately
    controlled evidence-storage component.
    """

    execution_id: str
    status: WorkerExecutionStatus
    started_at: datetime
    finished_at: datetime
    duration_ms: int

    exit_code: int | None = None
    passed_count: int = 0
    failed_count: int = 0
    skipped_count: int = 0
    error_code: str | None = None

    def __post_init__(self) -> None:
        _validate_execution_id(self.execution_id)

        if type(self.status) is not WorkerExecutionStatus:
            raise TypeError(
                "status must be a WorkerExecutionStatus."
            )

        _validate_utc_datetime(self.started_at, "started_at")
        _validate_utc_datetime(self.finished_at, "finished_at")

        if self.finished_at < self.started_at:
            raise ValueError(
                "finished_at must not be earlier than started_at."
            )

        if type(self.duration_ms) is not int:
            raise TypeError("duration_ms must be an integer.")

        if not 0 <= self.duration_ms <= MAX_DURATION_MS:
            raise ValueError(
                "duration_ms must be between 0 and 86400000."
            )

        if self.exit_code is not None:
            if type(self.exit_code) is not int:
                raise TypeError("exit_code must be an integer or None.")

            if not 0 <= self.exit_code <= 255:
                raise ValueError(
                    "exit_code must be between 0 and 255."
                )

        for field_name in (
            "passed_count",
            "failed_count",
            "skipped_count",
        ):
            value = getattr(self, field_name)

            if type(value) is not int:
                raise TypeError(f"{field_name} must be an integer.")

            if not 0 <= value <= MAX_TEST_COUNT:
                raise ValueError(
                    f"{field_name} must be between 0 and {MAX_TEST_COUNT}."
                )

        total_count = (
            self.passed_count
            + self.failed_count
            + self.skipped_count
        )

        if total_count > MAX_TEST_COUNT:
            raise ValueError(
                "Combined test counts exceed the permitted maximum."
            )

        if self.status is WorkerExecutionStatus.PASSED:
            if self.exit_code != 0:
                raise ValueError(
                    "A passed execution must have exit_code 0."
                )

            if self.failed_count != 0:
                raise ValueError(
                    "A passed execution cannot report failed tests."
                )

            if self.error_code is not None:
                raise ValueError(
                    "A passed execution cannot have an error_code."
                )

        elif self.exit_code == 0:
            raise ValueError(
                "A non-passed execution cannot have exit_code 0."
            )

        if self.error_code is not None:
            if type(self.error_code) is not str:
                raise TypeError("error_code must be a string or None.")

            if not _IDENTIFIER_PATTERN.fullmatch(self.error_code):
                raise ValueError(
                    "error_code must be a lowercase identifier "
                    "of at most 64 characters."
                )