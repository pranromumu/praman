
"""Trusted identity contracts for PRAMAN human approvals.

This module defines the boundary between PRAMAN approval workflows
and an external authentication system.

It does not implement authentication. A concrete provider must verify
identity assertions using a trusted authentication mechanism.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Protocol, runtime_checkable
import re


MAX_SUBJECT_LENGTH = 256
MAX_PROVIDER_LENGTH = 128
MAX_ASSERTION_ID_LENGTH = 256

_IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:@/-]*$")


def _validate_identifier(value: object, name: str, maximum: int) -> None:
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a string.")

    if not value or len(value) > maximum:
        raise ValueError(
            f"{name} must contain between 1 and {maximum} characters."
        )

    if not _IDENTIFIER_PATTERN.fullmatch(value):
        raise ValueError(f"{name} contains unsupported characters.")


def _validate_utc_datetime(value: object, name: str) -> None:
    if not isinstance(value, datetime):
        raise TypeError(f"{name} must be a datetime.")

    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware.")

    if value.utcoffset() != timezone.utc.utcoffset(value):
        raise ValueError(f"{name} must use UTC.")


@dataclass(frozen=True)
class AuthenticatedPrincipal:
    """Identity established by a trusted identity provider.

    Instances must only be created by a trusted provider after validating
    the underlying authentication assertion.

    The dataclass itself is not a security boundary. Callers must obtain
    principals through the configured identity-provider integration.
    """

    subject: str
    provider: str
    assertion_id: str
    authenticated_at: datetime
    expires_at: datetime

    def __post_init__(self) -> None:
        _validate_identifier(
            self.subject,
            "subject",
            MAX_SUBJECT_LENGTH,
        )
        _validate_identifier(
            self.provider,
            "provider",
            MAX_PROVIDER_LENGTH,
        )
        _validate_identifier(
            self.assertion_id,
            "assertion_id",
            MAX_ASSERTION_ID_LENGTH,
        )

        _validate_utc_datetime(
            self.authenticated_at,
            "authenticated_at",
        )
        _validate_utc_datetime(
            self.expires_at,
            "expires_at",
        )

        if self.expires_at <= self.authenticated_at:
            raise ValueError(
                "expires_at must be later than authenticated_at."
            )

    def is_valid_at(self, moment: datetime) -> bool:
        """Return whether the identity assertion is valid at a UTC moment."""
        _validate_utc_datetime(moment, "moment")

        return self.authenticated_at <= moment < self.expires_at


@runtime_checkable
class IdentityProvider(Protocol):
    """Interface for trusted human identity integrations.

    Concrete providers must authenticate a human through their trusted
    authentication system and return a validated principal.

    Implementations must not treat a caller-supplied username or subject
    string as proof of identity.
    """

    @property
    def provider_name(self) -> str:
        """Return the configured identity-provider identifier."""
        ...

    def authenticate(self) -> AuthenticatedPrincipal:
        """Authenticate the current human and return a verified principal.

        Implementations must fail closed when authentication cannot be
        completed or the identity assertion cannot be verified.
        """
        ...
