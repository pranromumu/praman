
"""Authorization orchestration for PRAMAN controlled execution.

This module coordinates approval validation, repository verification,
execution policy enforcement, and atomic approval consumption.

It does not execute tests or provide process isolation.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from framework.approval.policies import ApprovalPolicy
from framework.audit.protocols import ExecutionAuthorizationJournalProtocol
from framework.execution.models import (
    ApprovalConsumption,
    ExecutionManifest,
)
from framework.execution.policies import ExecutionPolicy
from framework.execution.repository import (
    RepositorySnapshot,
    RepositoryVerifier,
)
from framework.execution.serialization import (
    fingerprint_execution_manifest,
)
from framework.execution.environment import ExecutionEnvironmentProfile


@dataclass(frozen=True)
class ExecutionAuthorization:
    """Validated result of one-time execution authorization.

    This is a data-transfer contract, not an unforgeable security token.
    The eventual runner must independently validate its trusted inputs.
    """

    manifest: ExecutionManifest
    repository_snapshot: RepositorySnapshot
    consumption: ApprovalConsumption


    def __post_init__(self) -> None:
        if type(self.manifest) is not ExecutionManifest:
            raise TypeError(
                "manifest must be an exact ExecutionManifest."
            )

        if type(self.repository_snapshot) is not RepositorySnapshot:
            raise TypeError(
                "repository_snapshot must be an exact RepositorySnapshot."
            )

        if type(self.consumption) is not ApprovalConsumption:
            raise TypeError(
                "consumption must be an exact ApprovalConsumption."
            )

        # Reconstruct every nested model to repeat its validation.
        # Frozen dataclasses can still be modified through object.__setattr__.
        manifest = ExecutionManifest(
            profile=self.manifest.profile,
            test_paths=self.manifest.test_paths,
            timeout_seconds=self.manifest.timeout_seconds,
            repository_fingerprint=self.manifest.repository_fingerprint,
            repository_revision=self.manifest.repository_revision,
            environment_fingerprint=self.manifest.environment_fingerprint,
            policy_version=self.manifest.policy_version,
        )

        repository_snapshot = RepositorySnapshot(
            repository_root=self.repository_snapshot.repository_root,
            git_common_directory=self.repository_snapshot.git_common_directory,
            revision=self.repository_snapshot.revision,
            tree=self.repository_snapshot.tree,
            fingerprint=self.repository_snapshot.fingerprint,
        )

        consumption = ApprovalConsumption(
            approval_record_id=self.consumption.approval_record_id,
            consumption_id=self.consumption.consumption_id,
            execution_id=self.consumption.execution_id,
            consumed_at=self.consumption.consumed_at,
            manifest_fingerprint=self.consumption.manifest_fingerprint,
            repository_fingerprint=self.consumption.repository_fingerprint,
            repository_revision=self.consumption.repository_revision,
            audit_event_id=self.consumption.audit_event_id,
        )

        expected_manifest_fingerprint = (
            fingerprint_execution_manifest(manifest)
        )

        if (
            consumption.manifest_fingerprint
            != expected_manifest_fingerprint
        ):
            raise ValueError(
                "Consumption does not match the authorized manifest."
            )

        if (
            consumption.repository_fingerprint
            != repository_snapshot.fingerprint
        ):
            raise ValueError(
                "Consumption does not match the verified repository."
            )

        if (
            consumption.repository_revision
            != repository_snapshot.revision
        ):
            raise ValueError(
                "Consumption does not match the verified revision."
            )

        if (
            manifest.repository_fingerprint
            != repository_snapshot.fingerprint
        ):
            raise ValueError(
                "Manifest does not match the verified repository."
            )

        if (
            manifest.repository_revision
            != repository_snapshot.revision
        ):
            raise ValueError(
                "Manifest does not match the verified revision."
            )
        # Retain independent, validated copies rather than caller-owned
        # nested objects. This prevents later mutation of the original
        # objects from silently changing this authorization result.
        object.__setattr__(self, "manifest", manifest)
        object.__setattr__(
            self,
            "repository_snapshot",
            repository_snapshot,
        )
        object.__setattr__(self, "consumption", consumption)

class ExecutionAuthorizationService:
    """Coordinate trusted checks before consuming an approval once."""

    def __init__(
        self,
        *,
        repository_verifier: RepositoryVerifier,
        execution_policy: ExecutionPolicy,
        approval_policy: ApprovalPolicy,
        audit_journal: ExecutionAuthorizationJournalProtocol,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if type(repository_verifier) is not RepositoryVerifier:
            raise TypeError(
                "repository_verifier must be an exact RepositoryVerifier."
            )

        if type(execution_policy) is not ExecutionPolicy:
            raise TypeError(
                "execution_policy must be an exact ExecutionPolicy."
            )

        if type(approval_policy) is not ApprovalPolicy:
            raise TypeError(
                "approval_policy must be an exact ApprovalPolicy."
            )

        if not isinstance(
            audit_journal,
            ExecutionAuthorizationJournalProtocol,
        ):
            raise TypeError(
                "audit_journal must implement "
                "ExecutionAuthorizationJournalProtocol."
            )

        if clock is not None and not callable(clock):
            raise TypeError("clock must be callable.")

        # Retain independently validated policy copies.
        # Frozen dataclasses can be modified through object.__setattr__,
        # so do not retain caller-owned policy instances.
        validated_environment = ExecutionEnvironmentProfile(
            profile_id=execution_policy.environment_profile.profile_id,
            worker_image_digest=(
                execution_policy.environment_profile.worker_image_digest
            ),
            python_version=(
                execution_policy.environment_profile.python_version
            ),
            dependency_fingerprint=(
                execution_policy.environment_profile.dependency_fingerprint
            ),
            isolation_backend=(
                execution_policy.environment_profile.isolation_backend
            ),
            isolation_backend_version=(
                execution_policy.environment_profile.isolation_backend_version
            ),
            network_policy=(
                execution_policy.environment_profile.network_policy
            ),
            cpu_limit_millis=(
                execution_policy.environment_profile.cpu_limit_millis
            ),
            memory_limit_bytes=(
                execution_policy.environment_profile.memory_limit_bytes
            ),
            process_limit=(
                execution_policy.environment_profile.process_limit
            ),
            scratch_limit_bytes=(
                execution_policy.environment_profile.scratch_limit_bytes
            ),
            output_limit_bytes=(
                execution_policy.environment_profile.output_limit_bytes
            ),
            read_only_root=(
                execution_policy.environment_profile.read_only_root
            ),
        )

        validated_execution_policy = ExecutionPolicy(
            environment_profile=validated_environment,
            version=execution_policy.version,
            max_test_paths=execution_policy.max_test_paths,
            max_timeout_seconds=execution_policy.max_timeout_seconds,
        )

        validated_approval_policy = ApprovalPolicy(
            version=approval_policy.version,
            max_request_lifetime_seconds=(
                approval_policy.max_request_lifetime_seconds
            ),
            allowed_identity_providers=(
                approval_policy.allowed_identity_providers
            ),
            require_rejection_reason=(
                approval_policy.require_rejection_reason
            ),
        )

        self._repository_verifier = RepositoryVerifier(
            timeout_seconds=repository_verifier._timeout_seconds,
            max_test_paths=repository_verifier._max_test_paths,
        )
        self._execution_policy = validated_execution_policy
        self._approval_policy = validated_approval_policy
        self._audit_journal = audit_journal
        self._clock = (
            clock
            if clock is not None
            else lambda: datetime.now(timezone.utc)
        )

    def authorize(
        self,
        *,
        approval_record_id: str,
        manifest: ExecutionManifest,
        repository_directory: str | Path,
    ) -> ExecutionAuthorization:
        """Validate and consume an approval for one exact execution."""

        if type(approval_record_id) is not str or not approval_record_id:
            raise ValueError("approval_record_id must be a non-empty string.")

        if type(manifest) is not ExecutionManifest:
            raise TypeError(
                "manifest must be an exact ExecutionManifest."
            )

        # Retain an independent, validated copy of the caller's manifest.
        # Frozen dataclass protections can be bypassed with object.__setattr__.
        validated_manifest = ExecutionManifest(
            profile=manifest.profile,
            test_paths=manifest.test_paths,
            timeout_seconds=manifest.timeout_seconds,
            repository_fingerprint=manifest.repository_fingerprint,
            repository_revision=manifest.repository_revision,
            environment_fingerprint=manifest.environment_fingerprint,
            policy_version=manifest.policy_version,
        )

        manifest_fingerprint = fingerprint_execution_manifest(
            validated_manifest
        )

        # Retrieve the persisted record. The journal verifies its
        # stored fingerprint and relationship to the approval audit event.
        approval_record = self._audit_journal.get_approval_record(
            approval_record_id
        )

        if approval_record is None:
            raise PermissionError(
                "Approval record does not exist."
            )

        # Validate approval decision, identity-provider policy,
        # request lifetime, decision time, and current expiry.
        now = self._clock()

        if (
            type(now) is not datetime
            or now.tzinfo is None
            or now.utcoffset() is None
            or now.utcoffset().total_seconds() != 0
        ):
            raise ValueError(
                "clock must return a timezone-aware UTC datetime."
            )

        self._approval_policy.validate_execution_approval(
            approval_record,
            now,
        )

        approval_request = approval_record.approval_request

        if (
            approval_request.execution_manifest_fingerprint
            != manifest_fingerprint
        ):
            raise PermissionError(
                "Execution manifest does not match the approved manifest."
            )

        # Independently establish repository identity and test-file
        # membership. Never accept repository fingerprints from the caller.
        snapshot = self._repository_verifier.verify(
            repository_directory,
            test_paths=validated_manifest.test_paths,
        )

        # Enforce the trusted execution policy against the independently
        # verified repository identity.
        self._execution_policy.validate_manifest(
            validated_manifest,
            repository_fingerprint=snapshot.fingerprint,
            repository_revision=snapshot.revision,
        )

        if (
            approval_request.repository_fingerprint
            != snapshot.fingerprint
        ):
            raise PermissionError(
                "Verified repository does not match the approved repository."
            )

        if (
            approval_request.repository_revision
            != snapshot.revision
        ):
            raise PermissionError(
                "Verified revision does not match the approved revision."
            )

        # Repeat repository verification immediately before consumption.
        # This reduces, but does not eliminate, the process-launch TOCTOU risk.
        current_snapshot = self._repository_verifier.reverify(
            snapshot,
            test_paths=validated_manifest.test_paths,
        )

        # Final authorization and one-time consumption occur atomically
        # inside the journal. Its own clock and checks remain authoritative.
        consumption = self._audit_journal.consume_approval(
            approval_record_id=approval_record_id,
            manifest_fingerprint=manifest_fingerprint,
            repository_fingerprint=current_snapshot.fingerprint,
            repository_revision=current_snapshot.revision,
            policy=self._approval_policy,
        )

        return ExecutionAuthorization(
            manifest=validated_manifest,
            repository_snapshot=current_snapshot,
            consumption=consumption,
        )