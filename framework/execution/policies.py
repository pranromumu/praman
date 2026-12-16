
"""Independent security policies for PRAMAN controlled execution.

Execution policy validates an approved execution manifest against trusted
policy configuration, an immutable environment profile, and independently
verified repository identity.

It does not execute commands or establish process isolation.
"""

from dataclasses import dataclass
import re

from framework.execution.environment import (
    ExecutionEnvironmentProfile,
    fingerprint_execution_environment,
)
from framework.execution.models import ExecutionManifest


MAX_POLICY_VERSION_LENGTH = 64
MAX_EXECUTION_TEST_PATHS = 100
MAX_EXECUTION_TIMEOUT_SECONDS = 3600
DEFAULT_MAX_EXECUTION_TIMEOUT_SECONDS = 600

_POLICY_VERSION_PATTERN = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$"
)
_FINGERPRINT_PATTERN = re.compile(r"^[0-9a-f]{64}$")
_GIT_REVISION_PATTERN = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")


@dataclass(frozen=True)
class ExecutionPolicy:
    """Immutable policy for validating controlled execution manifests."""

    environment_profile: ExecutionEnvironmentProfile
    version: str = "1.0"
    max_test_paths: int = MAX_EXECUTION_TEST_PATHS
    max_timeout_seconds: int = DEFAULT_MAX_EXECUTION_TIMEOUT_SECONDS

    def __post_init__(self) -> None:
        if type(self.environment_profile) is not ExecutionEnvironmentProfile:
            raise TypeError(
                "environment_profile must be an exact "
                "ExecutionEnvironmentProfile."
            )

        if type(self.version) is not str:
            raise TypeError("version must be a string.")

        if (
            not self.version
            or len(self.version) > MAX_POLICY_VERSION_LENGTH
            or not _POLICY_VERSION_PATTERN.fullmatch(self.version)
        ):
            raise ValueError("version is invalid.")

        if (
            type(self.max_test_paths) is not int
            or not 1 <= self.max_test_paths <= MAX_EXECUTION_TEST_PATHS
        ):
            raise ValueError(
                "max_test_paths must be an integer between "
                f"1 and {MAX_EXECUTION_TEST_PATHS}."
            )

        if (
            type(self.max_timeout_seconds) is not int
            or not 1 <= self.max_timeout_seconds
            <= MAX_EXECUTION_TIMEOUT_SECONDS
        ):
            raise ValueError(
                "max_timeout_seconds must be an integer between "
                f"1 and {MAX_EXECUTION_TIMEOUT_SECONDS}."
            )

    def validate_manifest(
        self,
        manifest: ExecutionManifest,
        *,
        repository_fingerprint: str,
        repository_revision: str,
    ) -> None:
        """Validate a manifest against trusted environment and repository data."""

        # Reconstruct the policy at the trust boundary. Frozen dataclass
        # protections can be bypassed with object.__setattr__.
        #
        # This also ensures subsequent scalar policy checks use validated
        # values independent of later changes to this policy instance.
        validated_policy = ExecutionPolicy(
            environment_profile=self.environment_profile,
            version=self.version,
            max_test_paths=self.max_test_paths,
            max_timeout_seconds=self.max_timeout_seconds,
        )

        if type(manifest) is not ExecutionManifest:
            raise TypeError(
                "manifest must be an exact ExecutionManifest."
            )

        if type(repository_fingerprint) is not str:
            raise TypeError("repository_fingerprint must be a string.")

        if not _FINGERPRINT_PATTERN.fullmatch(repository_fingerprint):
            raise ValueError("repository_fingerprint is invalid.")

        if type(repository_revision) is not str:
            raise TypeError("repository_revision must be a string.")

        if not _GIT_REVISION_PATTERN.fullmatch(repository_revision):
            raise ValueError("repository_revision is invalid.")

        # Reconstruct to revalidate fields even if frozen dataclass
        # protections have been bypassed.
        validated_manifest = ExecutionManifest(
            profile=manifest.profile,
            test_paths=manifest.test_paths,
            timeout_seconds=manifest.timeout_seconds,
            repository_fingerprint=manifest.repository_fingerprint,
            repository_revision=manifest.repository_revision,
            environment_fingerprint=manifest.environment_fingerprint,
            policy_version=manifest.policy_version,
        )

        if validated_manifest.policy_version != validated_policy.version:
            raise PermissionError(
                "Execution manifest policy version does not match."
            )

        if validated_manifest.profile != "pytest":
            raise PermissionError(
                "Execution profile is not permitted."
            )

        if (
            len(validated_manifest.test_paths)
            > validated_policy.max_test_paths
        ):
            raise PermissionError(
                "Execution manifest exceeds the maximum permitted "
                "number of test paths."
            )

        if (
            validated_manifest.timeout_seconds
            > validated_policy.max_timeout_seconds
        ):
            raise PermissionError(
                "Execution manifest exceeds the maximum permitted timeout."
            )

        trusted_environment_fingerprint = (
            fingerprint_execution_environment(
                validated_policy.environment_profile
            )
        )

        if (
            validated_manifest.environment_fingerprint
            != trusted_environment_fingerprint
        ):
            raise PermissionError(
                "Execution manifest environment fingerprint does not "
                "match the trusted environment profile."
            )

        if (
            validated_manifest.repository_fingerprint
            != repository_fingerprint
        ):
            raise PermissionError(
                "Execution manifest repository fingerprint does not match "
                "the verified repository."
            )

        if (
            validated_manifest.repository_revision
            != repository_revision
        ):
            raise PermissionError(
                "Execution manifest revision does not match "
                "the verified repository."
            )
