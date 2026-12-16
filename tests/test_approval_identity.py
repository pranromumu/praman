
"""Tests for PRAMAN trusted identity contracts."""

from dataclasses import FrozenInstanceError
from datetime import datetime, timedelta, timezone

import pytest

from framework.approval.identity import (
    AuthenticatedPrincipal,
    IdentityProvider,
)


NOW = datetime(2026, 12, 5, 7, 0, tzinfo=timezone.utc)


def make_principal():
    return AuthenticatedPrincipal(
        subject="user-123",
        provider="test-provider",
        assertion_id="assertion-001",
        authenticated_at=NOW,
        expires_at=NOW + timedelta(minutes=15),
    )


class FakeIdentityProvider:
    """Test double for checking the provider interface contract only."""

    @property
    def provider_name(self):
        return "test-provider"

    def authenticate(self):
        return make_principal()


def test_principal_accepts_valid_identity():
    principal = make_principal()

    assert principal.subject == "user-123"
    assert principal.provider == "test-provider"


def test_principal_is_immutable():
    principal = make_principal()

    with pytest.raises(FrozenInstanceError):
        principal.subject = "different-user"


@pytest.mark.parametrize(
    "field,value",
    [
        ("subject", ""),
        ("subject", "invalid subject"),
        ("provider", ""),
        ("provider", "invalid provider"),
        ("assertion_id", ""),
        ("assertion_id", "invalid assertion"),
    ],
)
def test_principal_rejects_invalid_identifiers(field, value):
    values = {
        "subject": "user-123",
        "provider": "test-provider",
        "assertion_id": "assertion-001",
        "authenticated_at": NOW,
        "expires_at": NOW + timedelta(minutes=15),
    }
    values[field] = value

    with pytest.raises(ValueError):
        AuthenticatedPrincipal(**values)


@pytest.mark.parametrize(
    "field,value",
    [
        ("subject", 123),
        ("provider", None),
        ("assertion_id", 123),
    ],
)
def test_principal_rejects_wrong_identifier_types(field, value):
    values = {
        "subject": "user-123",
        "provider": "test-provider",
        "assertion_id": "assertion-001",
        "authenticated_at": NOW,
        "expires_at": NOW + timedelta(minutes=15),
    }
    values[field] = value

    with pytest.raises(TypeError):
        AuthenticatedPrincipal(**values)


def test_principal_rejects_naive_authentication_time():
    with pytest.raises(ValueError, match="timezone-aware"):
        AuthenticatedPrincipal(
            subject="user-123",
            provider="test-provider",
            assertion_id="assertion-001",
            authenticated_at=datetime(2026, 12, 5, 7, 0),
            expires_at=NOW + timedelta(minutes=15),
        )


def test_principal_rejects_non_utc_authentication_time():
    other_timezone = timezone(timedelta(hours=8))

    with pytest.raises(ValueError, match="UTC"):
        AuthenticatedPrincipal(
            subject="user-123",
            provider="test-provider",
            assertion_id="assertion-001",
            authenticated_at=NOW.astimezone(other_timezone),
            expires_at=NOW + timedelta(minutes=15),
        )


def test_principal_rejects_expiration_before_authentication():
    with pytest.raises(ValueError, match="later"):
        AuthenticatedPrincipal(
            subject="user-123",
            provider="test-provider",
            assertion_id="assertion-001",
            authenticated_at=NOW,
            expires_at=NOW,
        )


def test_principal_is_valid_at_authentication_time():
    assert make_principal().is_valid_at(NOW) is True


def test_principal_is_valid_before_expiration():
    moment = NOW + timedelta(minutes=14)

    assert make_principal().is_valid_at(moment) is True


def test_principal_is_invalid_at_expiration_time():
    moment = NOW + timedelta(minutes=15)

    assert make_principal().is_valid_at(moment) is False


def test_principal_is_invalid_before_authentication():
    moment = NOW - timedelta(seconds=1)

    assert make_principal().is_valid_at(moment) is False


def test_principal_rejects_naive_validation_time():
    with pytest.raises(ValueError, match="timezone-aware"):
        make_principal().is_valid_at(datetime(2026, 12, 5, 7, 0))


def test_fake_provider_matches_interface_contract():
    provider = FakeIdentityProvider()

    assert isinstance(provider, IdentityProvider)
    assert provider.provider_name == "test-provider"


def test_provider_returns_principal():
    provider = FakeIdentityProvider()

    principal = provider.authenticate()

    assert type(principal) is AuthenticatedPrincipal
    assert principal.subject == "user-123"


def test_provider_interface_does_not_accept_arbitrary_username():
    provider = FakeIdentityProvider()

    with pytest.raises(TypeError):
        provider.authenticate("admin")
