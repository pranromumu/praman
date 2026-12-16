
"""Trusted execution environment profile contracts for PRAMAN.

An environment profile describes the immutable runtime and security
configuration approved for controlled test execution.

The fingerprint provides deterministic identity. It does not prove that
the image, runtime, or isolation controls are genuine or uncompromised.
A trusted backend must verify those properties before execution.
"""

from dataclasses import dataclass
from enum import Enum
import hashlib
import json
import re


_ENVIRONMENT_SCHEMA_VERSION = "2.0"

_PROFILE_ID_PATTERN = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$"
)
_IMAGE_DIGEST_PATTERN = re.compile(
    r"^sha256:[0-9a-f]{64}$"
)
_VERSION_PATTERN = re.compile(
    r"^[0-9]+\.[0-9]+\.[0-9]+$"
)
_FINGERPRINT_PATTERN = re.compile(r"^[0-9a-f]{64}$")
_BACKEND_VERSION_PATTERN = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$"
)

_MIN_MEMORY_BYTES = 128 * 1024 * 1024
_MAX_MEMORY_BYTES = 64 * 1024 * 1024 * 1024

_MIN_SCRATCH_BYTES = 16 * 1024 * 1024
_MAX_SCRATCH_BYTES = 16 * 1024 * 1024 * 1024

_MIN_OUTPUT_BYTES = 1024
_MAX_OUTPUT_BYTES = 64 * 1024 * 1024

_MAX_CPU_MILLIS = 64_000
_MAX_PROCESS_COUNT = 256

class NetworkPolicy(str, Enum):
    """Network capabilities permitted inside an isolated worker."""

    DENY_ALL = "deny_all"
    LOOPBACK_ONLY = "loopback_only"


@dataclass(frozen=True)
class ExecutionEnvironmentProfile:
    """Immutable description of a trusted execution environment.

    Network access is restricted by the declared network policy.
    Writable root filesystems are prohibited.

    Creating a valid profile does not establish that its runtime or
    isolation backend is installed, available, or secure.
    """

    profile_id: str
    worker_image_digest: str
    python_version: str
    dependency_fingerprint: str
    isolation_backend: str
    isolation_backend_version: str
    network_policy: NetworkPolicy
    cpu_limit_millis: int
    memory_limit_bytes: int
    process_limit: int
    scratch_limit_bytes: int
    output_limit_bytes: int
    read_only_root: bool

    def __post_init__(self) -> None:
        if type(self.profile_id) is not str:
            raise TypeError("profile_id must be a string.")

        if not _PROFILE_ID_PATTERN.fullmatch(self.profile_id):
            raise ValueError("profile_id is invalid.")

        if type(self.worker_image_digest) is not str:
            raise TypeError("worker_image_digest must be a string.")

        if not _IMAGE_DIGEST_PATTERN.fullmatch(
            self.worker_image_digest
        ):
            raise ValueError(
                "worker_image_digest must be a SHA-256 OCI image digest."
            )

        if type(self.python_version) is not str:
            raise TypeError("python_version must be a string.")

        if not _VERSION_PATTERN.fullmatch(self.python_version):
            raise ValueError(
                "python_version must use exact major.minor.patch format."
            )

        if type(self.dependency_fingerprint) is not str:
            raise TypeError("dependency_fingerprint must be a string.")

        if not _FINGERPRINT_PATTERN.fullmatch(
            self.dependency_fingerprint
        ):
            raise ValueError(
                "dependency_fingerprint must be a lowercase "
                "SHA-256 fingerprint."
            )

        if type(self.isolation_backend) is not str:
            raise TypeError("isolation_backend must be a string.")

        if self.isolation_backend not in {"gvisor", "firecracker"}:
            raise ValueError(
                "isolation_backend must be 'gvisor' or 'firecracker'."
            )

        if type(self.isolation_backend_version) is not str:
            raise TypeError(
                "isolation_backend_version must be a string."
            )

        if not _BACKEND_VERSION_PATTERN.fullmatch(
            self.isolation_backend_version
        ):
            raise ValueError("isolation_backend_version is invalid.")

        if type(self.network_policy) is not NetworkPolicy:
            raise TypeError(
                "network_policy must be an exact NetworkPolicy."
            )

        if type(self.cpu_limit_millis) is not int:
            raise TypeError("cpu_limit_millis must be an integer.")

        if not 1 <= self.cpu_limit_millis <= _MAX_CPU_MILLIS:
            raise ValueError(
                f"cpu_limit_millis must be between 1 and "
                f"{_MAX_CPU_MILLIS}."
            )

        if type(self.memory_limit_bytes) is not int:
            raise TypeError("memory_limit_bytes must be an integer.")

        if not (
            _MIN_MEMORY_BYTES
            <= self.memory_limit_bytes
            <= _MAX_MEMORY_BYTES
        ):
            raise ValueError(
                "memory_limit_bytes is outside the permitted range."
            )

        if type(self.process_limit) is not int:
            raise TypeError("process_limit must be an integer.")

        if not 1 <= self.process_limit <= _MAX_PROCESS_COUNT:
            raise ValueError(
                f"process_limit must be between 1 and "
                f"{_MAX_PROCESS_COUNT}."
            )

        if type(self.scratch_limit_bytes) is not int:
            raise TypeError("scratch_limit_bytes must be an integer.")

        if not (
            _MIN_SCRATCH_BYTES
            <= self.scratch_limit_bytes
            <= _MAX_SCRATCH_BYTES
        ):
            raise ValueError(
                "scratch_limit_bytes is outside the permitted range."
            )

        if type(self.output_limit_bytes) is not int:
            raise TypeError("output_limit_bytes must be an integer.")

        if not (
            _MIN_OUTPUT_BYTES
            <= self.output_limit_bytes
            <= _MAX_OUTPUT_BYTES
        ):
            raise ValueError(
                "output_limit_bytes is outside the permitted range."
            )

        if type(self.read_only_root) is not bool:
            raise TypeError("read_only_root must be a boolean.")

        if not self.read_only_root:
            raise ValueError(
                "The worker root filesystem must be read-only."
            )

def _canonical_environment_payload(
    profile: ExecutionEnvironmentProfile,
) -> dict:
    if type(profile) is not ExecutionEnvironmentProfile:
        raise TypeError(
            "profile must be an exact ExecutionEnvironmentProfile."
        )

    # Reconstruct the profile to re-run all validation rules.
    # This protects fingerprinting if frozen dataclass protections
    # have been bypassed with object.__setattr__.
    validated_profile = ExecutionEnvironmentProfile(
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

    return {
        "schema_version": _ENVIRONMENT_SCHEMA_VERSION,
        "profile_id": validated_profile.profile_id,
        "worker_image_digest": validated_profile.worker_image_digest,
        "python_version": validated_profile.python_version,
        "dependency_fingerprint": validated_profile.dependency_fingerprint,
        "isolation_backend": validated_profile.isolation_backend,
        "isolation_backend_version": (
            validated_profile.isolation_backend_version
        ),
        "network_policy": validated_profile.network_policy.value,
        "cpu_limit_millis": validated_profile.cpu_limit_millis,
        "memory_limit_bytes": validated_profile.memory_limit_bytes,
        "process_limit": validated_profile.process_limit,
        "scratch_limit_bytes": validated_profile.scratch_limit_bytes,
        "output_limit_bytes": validated_profile.output_limit_bytes,
        "read_only_root": validated_profile.read_only_root,
    }


def fingerprint_execution_environment(
    profile: ExecutionEnvironmentProfile,
) -> str:
    """Return the SHA-256 fingerprint of the canonical profile."""
    payload = _canonical_environment_payload(profile)

    canonical_bytes = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")

    return hashlib.sha256(canonical_bytes).hexdigest()
