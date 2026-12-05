"""Passwords, access tokens and the sign-in scenario, without a server and a database."""

from datetime import UTC, datetime, timedelta
from typing import Literal

import jwt
import pytest
from argon2 import PasswordHasher

from ostatki.adapters.in_memory import InMemoryAccounts, InMemoryRefreshTokens
from ostatki.adapters.security.passwords import Argon2Passwords
from ostatki.adapters.security.tokens import JwtAccessTokens
from ostatki.domain.access import errors
from ostatki.domain.access.model import AccountId, AccountKind, Email, Membership, Requester, Role
from ostatki.services.auth_service import AuthService
from tests.doubles import FixedClock, SequentialIds

SECRET = "test-secret-for-signing-tokens-0123456789"
NOW = datetime(2030, 10, 14, 12, 0, tzinfo=UTC)
TOKENS = JwtAccessTokens(SECRET, timedelta(minutes=15))
FAST = Argon2Passwords(PasswordHasher(time_cost=1, memory_cost=8, parallelism=1))


def test_password_is_stored_as_argon2id_hash() -> None:
    stored = FAST.hash("correct horse battery staple")

    assert stored.startswith("$argon2id$")
    assert "correct horse" not in stored
    assert FAST.verify(stored, "correct horse battery staple")
    assert not FAST.verify(stored, "wrong password")


class _SpyHasher(PasswordHasher):
    """Records which hash was verified; delegates to the real Argon2id hasher."""

    def __init__(self) -> None:
        super().__init__(time_cost=1, memory_cost=8, parallelism=1)
        self.verified: list[str] = []

    def verify(self, hash: str | bytes, password: str | bytes) -> Literal[True]:
        self.verified.append(str(hash))
        return super().verify(hash, password)


def test_missing_account_is_checked_against_a_dummy_hash() -> None:
    """No stored hash: Argon2id still runs, so both branches cost the same."""
    spy = _SpyHasher()
    passwords = Argon2Passwords(spy)

    assert passwords.verify(None, "any password") is False
    assert len(spy.verified) == 1 and spy.verified[0].startswith("$argon2id$")


def _requester(role: Role = Role.BUYER) -> Requester:
    return Requester(AccountId("a-1"), role, None if role is Role.BUYER else "b-1", "s-1")


def test_access_token_carries_no_personal_data_and_expires_in_15_minutes() -> None:
    token = TOKENS.issue(_requester(), NOW)
    claims = jwt.decode(token, options={"verify_signature": False})

    assert set(claims) == {"sub", "role", "sid", "typ", "iat", "exp", "jti"}
    assert claims["exp"] - claims["iat"] == 15 * 60
    assert TOKENS.read(token, NOW + timedelta(minutes=14, seconds=59)) == _requester()
    with pytest.raises(errors.TokenExpired):
        TOKENS.read(token, NOW + timedelta(minutes=15))


def test_token_of_another_kind_is_rejected() -> None:
    """Fails as soon as the typ check is removed."""
    claims = {"sub": "a-1", "role": "buyer", "sid": "s", "typ": "refresh", "iat": 0, "exp": 2**40}
    token = jwt.encode(claims, SECRET, algorithm="HS256")

    with pytest.raises(errors.TokenInvalid):
        TOKENS.read(token, NOW)


@pytest.mark.parametrize(
    "token",
    [
        jwt.encode(
            {"sub": "a-1", "role": "admin", "sid": "s", "typ": "access", "iat": 0, "exp": 2**40},
            None,
            algorithm="none",
        ),
        jwt.encode(
            {"sub": "a-1", "role": "admin", "typ": "access", "iat": 0, "exp": 2**40},
            SECRET,
            algorithm="HS256",
        ),
        "not.a.token",
    ],
    ids=["alg-none", "claim-missing", "garbage"],
)
def test_untrustworthy_token_is_rejected(token: str) -> None:
    with pytest.raises(errors.TokenInvalid):
        TOKENS.read(token, NOW)


def _service(accounts: InMemoryAccounts, refresh: InMemoryRefreshTokens) -> AuthService:
    return AuthService(
        accounts,
        refresh,
        FAST,
        TOKENS,
        FixedClock(NOW),
        SequentialIds(),
        timedelta(minutes=15),
        timedelta(days=30),
    )


async def test_registered_buyer_signs_in_and_staff_gets_role_and_bakery() -> None:
    accounts, refresh = InMemoryAccounts(), InMemoryRefreshTokens()
    service = _service(accounts, refresh)
    account = await service.register_buyer("Buyer@Example.com", "a-long-password")

    pair = await service.sign_in("buyer@example.com", "a-long-password")

    assert str(account.email) == "buyer@example.com"
    assert TOKENS.read(pair.access_token, NOW).role is Role.BUYER
    assert pair.expires_in == 900


async def test_staff_without_a_bakery_cannot_sign_in_and_staff_with_one_can() -> None:
    accounts, refresh = InMemoryAccounts(), InMemoryRefreshTokens()
    service = _service(accounts, refresh)
    account = await service.register_buyer("seller@example.com", "a-long-password")
    from dataclasses import replace

    from ostatki.domain.access.model import AccountKind

    accounts._accounts[account.id] = replace(account, kind=AccountKind.STAFF)
    with pytest.raises(errors.InvalidCredentials):
        await service.sign_in("seller@example.com", "a-long-password")

    accounts.add_membership(account.id, Membership("b-1", Role.SELLER))
    requester = TOKENS.read(
        (await service.sign_in("seller@example.com", "a-long-password")).access_token, NOW
    )

    assert (requester.role, requester.bakery_id) == (Role.SELLER, "b-1")


async def test_disabled_account_cannot_refresh() -> None:
    accounts, refresh = InMemoryAccounts(), InMemoryRefreshTokens()
    service = _service(accounts, refresh)
    account = await service.register_buyer("buyer@example.com", "a-long-password")
    pair = await service.sign_in("buyer@example.com", "a-long-password")
    accounts.disable(account.id)

    with pytest.raises(errors.TokenInvalid):
        await service.refresh(pair.refresh_token)


@pytest.mark.parametrize(
    ("length", "accepted"),
    [(7, False), (8, True), (9, True), (255, True), (256, True), (257, False)],
    ids=["7-chars", "8-chars", "9-chars", "255-chars", "256-chars", "257-chars"],
)
async def test_password_length_is_bounded(length: int, accepted: bool) -> None:
    """From 8 to 256 characters, three values at each boundary.

    Until lab 5 the case named «7-chars» held «short» — 5 characters: the boundary
    itself was never tried, and the mutant 8 → 9 lived (docs/testing/metrics.md)."""
    service = _service(InMemoryAccounts(), InMemoryRefreshTokens())
    if accepted:
        account = await service.register_buyer("buyer@example.com", "x" * length)
        assert account.kind is AccountKind.BUYER
    else:
        with pytest.raises(errors.WeakPassword):
            await service.register_buyer("buyer@example.com", "x" * length)


@pytest.mark.parametrize(
    ("email", "accepted"),
    [
        ("a@" + "b" * 248 + ".ru", True),
        ("a@" + "b" * 249 + ".ru", True),
        ("a@" + "b" * 250 + ".ru", False),
        ("  Buyer@Example.COM ", True),
        ("buyer.example.com", False),
        ("buyer@", False),
        ("bu yer@example.com", False),
    ],
    ids=["253-chars", "254-chars", "255-chars", "case-and-spaces", "no-at", "no-domain", "space"],
)
def test_email_shape_and_length(email: str, accepted: bool) -> None:
    """At most 254 characters (RFC 5321), one @ with something on each side; stored
    in lower case without spaces — two spellings are one account."""
    if accepted:
        assert str(Email(email)) == email.strip().lower()
    else:
        with pytest.raises(errors.InvalidEmail):
            Email(email)


@pytest.mark.parametrize(
    ("role", "staff"),
    [(Role.BUYER, False), (Role.ADMIN, True), (Role.SELLER, True)],
)
def test_staff_are_the_admin_and_the_seller(role: Role, staff: bool) -> None:
    assert Requester(AccountId("a-1"), role, None, "s").is_staff is staff
