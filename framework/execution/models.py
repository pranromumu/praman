
"""Immutable execution authorization contracts for PRAMAN.

Approval consumption records the one-time use of a persisted approval.
Execution manifests describe the exact, policy-bounded scope approved
for a controlled execution.

These models validate structure and identifiers. They do not authenticate
an approver, authorize execution, or execute repository code.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID
import re


_FINGERPRINT_PATTERN = re.compile(r"^[0-9a-f]{64}$")
_GIT_REVISION_PATTERN = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
_POLICY_VERSION_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_TEST_PATH_PATTERN = re.compile(
    r"^tests/(?:[A-Za-z0-9_.-]+/)*[A-Za-z0-9_.-]+\.py$"
)


def _validate_uuid(value: object, name: str) -> None:
    if type(value) is not str:
        raise TypeError(f"{name} must be a UUID string.")

    try:
        parsed = UUID(value)
    except ValueError as exc:
        raise ValueError(f"{name} must be a valid UUID.") from exc

    if str(parsed) != value:
        raise ValueError(
            f"{name} must use canonical lowercase UUID format."
        )


def _validate_fingerprint(value: object, name: str) -> None:
    if type(value) is not str:
        raise TypeError(f"{name} must be a string.")

    if not _FINGERPRINT_PATTERN.fullmatch(value):
        raise ValueError(
            f"{name} must be a lowercase SHA-256 fingerprint."
        )


def _validate_revision(value: object, name: str) -> None:
    if type(value) is not str:
        raise TypeError(f"{name} must be a string.")

    if not _GIT_REVISION_PATTERN.fullmatch(value):
        raise ValueError(
            f"{name} must be a full lowercase Git commit hash."
        )


def _validate_utc_datetime(value: object, name: str) -> None:
    if type(value) is not datetime:
        raise TypeError(f"{name} must be a datetime.")

    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware.")

    if value.utcoffset() != timezone.utc.utcoffset(value):
        raise ValueError(f"{name} must use UTC.")


@dataclass(frozen=True)
class ApprovalConsumption:
    """Immutable record of one-time approval consumption.

    The record binds an approval to one execution identifier, the exact
    approved manifest, repository fingerprint, Git revision, and the
    corresponding authorization audit event.

    This object is a data contract, not proof that consumption succeeded.
    Trusted journal storage must enforce uniqueness and atomic persistence.
    """

    approval_record_id: str
    consumption_id: str
    execution_id: str
    consumed_at: datetime
    manifest_fingerprint: str
    repository_fingerprint: str
    repository_revision: str
    audit_event_id: str

    def __post_init__(self) -> None:
        _validate_uuid(self.approval_record_id, "approval_record_id")
        _validate_uuid(self.consumption_id, "consumption_id")
        _validate_uuid(self.execution_id, "execution_id")
        _validate_uuid(self.audit_event_id, "audit_event_id")

        _validate_utc_datetime(self.consumed_at, "consumed_at")

        _validate_fingerprint(
            self.manifest_fingerprint,
            "manifest_fingerprint",
        )
        _validate_fingerprint(
            self.repository_fingerprint,
            "repository_fingerprint",
        )
        _validate_revision(
            self.repository_revision,
            "repository_revision",
        )


@dataclass(frozen=True)
class ExecutionManifest:
    """Immutable description of an explicitly approved test execution.

    The manifest contains no shell command, arbitrary pytest arguments,
    environment overrides, or executable code. A trusted executor must
    independently enforce the selected profile and policy.

    A valid manifest is not proof that execution is safe or authorized.
    """

    profile: str
    test_paths: tuple[str, ...]
    timeout_seconds: int
    repository_fingerprint: str
    repository_revision: str
    environment_fingerprint: str
    policy_version: str

    def __post_init__(self) -> None:
        if type(self.profile) is not str:
            raise TypeError("profile must be a string.")

        if self.profile != "pytest":
            raise ValueError("profile must be 'pytest'.")

        if type(self.test_paths) is not tuple:
            raise TypeError("test_paths must be a tuple.")

        if not self.test_paths:
            raise ValueError("test_paths must not be empty.")

        if len(self.test_paths) > 100:
            raise ValueError("test_paths must contain at most 100 paths.")

        for path in self.test_paths:
            if type(path) is not str:
                raise TypeError("Each test path must be a string.")

            if not _TEST_PATH_PATTERN.fullmatch(path):
                raise ValueError(
                    "Test paths must be repository-relative Python "
                    "files under tests/."
                )

            if any(part in {".", ".."} for part in path.split("/")):
                raise ValueError("Test paths must not contain traversal.")

        if len(set(self.test_paths)) != len(self.test_paths):
            raise ValueError("test_paths must not contain duplicates.")

        if tuple(sorted(self.test_paths)) != self.test_paths:
            raise ValueError("test_paths must be sorted.")

        if type(self.timeout_seconds) is not int:
            raise TypeError("timeout_seconds must be an integer.")

        if not 1 <= self.timeout_seconds <= 3600:
            raise ValueError(
                "timeout_seconds must be between 1 and 3600."
            )

        _validate_fingerprint(
            self.repository_fingerprint,
            "repository_fingerprint",
        )
        _validate_revision(
            self.repository_revision,
            "repository_revision",
        )
        _validate_fingerprint(
            self.environment_fingerprint,
            "environment_fingerprint",
        )

        if type(self.policy_version) is not str:
            raise TypeError("policy_version must be a string.")

        if not _POLICY_VERSION_PATTERN.fullmatch(self.policy_version):
            raise ValueError(
                "policy_version must be a non-empty identifier "
                "of at most 64 characters."
            )
