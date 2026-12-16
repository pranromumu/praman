
"""Independent security policies for PRAMAN human approvals.

Approval policy determines whether an approval request and human identity
are acceptable. It does not grant execution permission.

Execution authorization is enforced separately by execution policies.
"""

from dataclasses import dataclass
from datetime import datetime, timezone

from framework.approval.identity import (
    AuthenticatedPrincipal,
    IdentityProvider,
)
from framework.approval.models import (
    ApprovalDecision,
    ApprovalRecord,
    ApprovalRequest,
    validated_approval_decision,
    validated_approval_record,
    validated_approval_request,
)


MAX_POLICY_VERSION_LENGTH = 64
MAX_APPROVAL_LIFETIME_SECONDS = 86400


def _validate_utc_datetime(value: object, name: str) -> None:
    if not isinstance(value, datetime):
        raise TypeError(f"{name} must be a datetime.")

    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware.")

    if value.utcoffset() != timezone.utc.utcoffset(value):
        raise ValueError(f"{name} must use UTC.")


@dataclass(frozen=True)
class ApprovalPolicy:
    """Immutable approval validation policy.

    An empty identity-provider allowlist intentionally prevents approval.
    """

    version: str = "1.0"
    max_request_lifetime_seconds: int = 900
    allowed_identity_providers: tuple[str, ...] = ()
    require_rejection_reason: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.version, str):
            raise TypeError("version must be a string.")

        if not self.version or not self.version.strip():
            raise ValueError("version must not be empty.")

        if len(self.version) > MAX_POLICY_VERSION_LENGTH:
            raise ValueError("version exceeds the maximum length.")

        if (
            type(self.max_request_lifetime_seconds) is not int
            or not 1 <= self.max_request_lifetime_seconds
            <= MAX_APPROVAL_LIFETIME_SECONDS
        ):
            raise ValueError(
                "max_request_lifetime_seconds must be an integer "
                f"between 1 and {MAX_APPROVAL_LIFETIME_SECONDS}."
            )

        if type(self.allowed_identity_providers) is not tuple:
            raise TypeError("allowed_identity_providers must be a tuple.")

        if not all(
            isinstance(provider, str)
            and provider
            and provider.strip()
            and len(provider) <= 128
            for provider in self.allowed_identity_providers
        ):
            raise ValueError(
                "Identity provider names must be non-empty strings "
                "of at most 128 characters."
            )

        if len(set(self.allowed_identity_providers)) != len(
            self.allowed_identity_providers
        ):
            raise ValueError("Identity provider names must be unique.")

        if type(self.require_rejection_reason) is not bool:
            raise TypeError("require_rejection_reason must be a boolean.")

    def validate_request(
        self,
        request: ApprovalRequest,
        now: datetime,
    ) -> None:
        """Validate policy version, request age, and expiration."""
        if type(request) is not ApprovalRequest:
            raise TypeError("request must be an exact ApprovalRequest.")

        request = validated_approval_request(request)

        _validate_utc_datetime(now, "now")

        if request.policy_version != self.version:
            raise PermissionError("Approval policy version does not match.")

        if request.created_at > now:
            raise PermissionError(
                "Approval request creation time is in the future."
            )

        if request.expires_at <= now:
            raise PermissionError("Approval request has expired.")

        lifetime = (
            request.expires_at - request.created_at
        ).total_seconds()

        if lifetime > self.max_request_lifetime_seconds:
            raise PermissionError(
                "Approval request exceeds the maximum permitted lifetime."
            )

    def validate_principal(
        self,
        principal: AuthenticatedPrincipal,
        provider: IdentityProvider,
        now: datetime,
    ) -> None:
        """Validate a principal against the configured trusted provider."""
        if type(principal) is not AuthenticatedPrincipal:
            raise TypeError(
                "principal must be an exact AuthenticatedPrincipal."
            )

        if not isinstance(provider, IdentityProvider):
            raise TypeError("provider must implement IdentityProvider.")

        _validate_utc_datetime(now, "now")

        if not self.allowed_identity_providers:
            raise PermissionError(
                "No trusted identity providers are configured."
            )

        provider_name = provider.provider_name

        if (
            not isinstance(provider_name, str)
            or not provider_name
            or provider_name != principal.provider
        ):
            raise PermissionError(
                "Authenticated principal does not match the identity provider."
            )

        if provider_name not in self.allowed_identity_providers:
            raise PermissionError(
                "Identity provider is not allowlisted by approval policy."
            )

        if not principal.is_valid_at(now):
            raise PermissionError(
                "Authenticated principal is expired or not yet valid."
            )

    def validate_decision(
        self,
        request: ApprovalRequest,
        decision: ApprovalDecision,
        now: datetime,
    ) -> None:
        """Validate that a decision was made within the request lifetime."""
        if type(request) is not ApprovalRequest:
            raise TypeError("request must be an exact ApprovalRequest.")

        if type(decision) is not ApprovalDecision:
            raise TypeError("decision must be an exact ApprovalDecision.")

        request = validated_approval_request(request)
        decision = validated_approval_decision(decision)

        _validate_utc_datetime(now, "now")

        if decision.decided_at > now:
            raise PermissionError("Decision timestamp is in the future.")

        if decision.decided_at < request.created_at:
            raise PermissionError(
                "Decision occurred before the approval request was created."
            )

        if decision.decided_at >= request.expires_at:
            raise PermissionError(
                "Decision occurred after the approval request expired."
            )

        if (
            decision.decision == "rejected"
            and self.require_rejection_reason
            and not decision.reason.strip()
        ):
            raise PermissionError(
                "A rejection reason is required by approval policy."
            )

    def validate_record(
        self,
        record: ApprovalRecord,
        now: datetime,
    ) -> None:
        """Validate a historical approval record.

        The original request must have been valid when created, and its
        decision must have occurred within the original request lifetime.

        This does not independently authenticate the identity strings
        stored in the record. The approval engine must validate the
        principal through the trusted identity provider.
        """
        if type(record) is not ApprovalRecord:
            raise TypeError("record must be an exact ApprovalRecord.")

        record = validated_approval_record(record)
        request = record.approval_request

        # Validate the original request against its creation time.
        self.validate_request(request, request.created_at)

        # Validate that the decision occurred within the original
        # approval window and is not future-dated.
        self.validate_decision(
            request,
            record.decision,
            now,
        )

    def validate_execution_approval(
        self,
        record: ApprovalRecord,
        now: datetime,
    ) -> None:
        """Validate that a persisted approval is eligible for execution.

        Unlike historical record validation, execution authorization
        requires the original approval request to remain unexpired.
        """
        if type(record) is not ApprovalRecord:
            raise TypeError("record must be an exact ApprovalRecord.")

        record = validated_approval_record(record)
        self.validate_record(record, now)

        if record.decision.decision != "approved":
            raise PermissionError(
                "Rejected approval records cannot authorize execution."
            )

        if record.approval_request.expires_at <= now:
            raise PermissionError(
                "Approval request has expired and cannot authorize execution."
            )
