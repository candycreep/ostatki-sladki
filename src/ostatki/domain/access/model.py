"""Accounts and the one who asks (ADR-0004).

The booking context does not import this one: scenarios receive a Requester
and compare identifiers, they do not read accounts.
"""

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import NewType

from ostatki.domain.access.errors import InvalidEmail, WeakPassword

AccountId = NewType("AccountId", str)

MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 256
_EMAIL_SHAPE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class AccountKind(StrEnum):
    BUYER = "buyer"
    STAFF = "staff"  # created by the operator (FR-31), never by registration


class Role(StrEnum):
    """Role in a session: a staff account is admin or seller in its bakery."""

    BUYER = "buyer"
    ADMIN = "admin"
    SELLER = "seller"


@dataclass(frozen=True, slots=True)
class Email:
    """The natural key of an account, stored in lower case: two spellings, one account."""

    value: str

    def __post_init__(self) -> None:
        normalised = self.value.strip().lower()
        if len(normalised) > 254 or not _EMAIL_SHAPE.match(normalised):
            raise InvalidEmail("not an e-mail address")
        object.__setattr__(self, "value", normalised)

    def __str__(self) -> str:
        return self.value


def require_acceptable_password(password: str) -> None:
    """Length only: composition rules make passwords worse, not stronger."""
    if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        raise WeakPassword(f"from {MIN_PASSWORD_LENGTH} to {MAX_PASSWORD_LENGTH} characters")


@dataclass(frozen=True, slots=True)
class Account:
    id: AccountId
    email: Email
    kind: AccountKind
    password_hash: str | None  # Argon2id only; None — the account cannot sign in
    disabled: bool = False


@dataclass(frozen=True, slots=True)
class Membership:
    """A staff account's role in its bakery (Bakery aggregate, STAFF_MEMBERS)."""

    bakery_id: str
    role: Role


@dataclass(frozen=True, slots=True)
class Requester:
    """Who is asking, as the access token says: no database is read to know it.

    session_id names the refresh token issued with the access token: signing out
    revokes exactly that one.
    """

    account_id: AccountId
    role: Role
    bakery_id: str | None
    session_id: str

    @property
    def is_staff(self) -> bool:
        return self.role in (Role.ADMIN, Role.SELLER)
