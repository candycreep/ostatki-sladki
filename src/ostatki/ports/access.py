"""What the access scenarios need: accounts, refresh tokens, passwords, access tokens."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from ostatki.domain.access.model import Account, AccountId, Email, Membership, Requester


class Accounts(Protocol):
    async def add(self, account: Account) -> None:
        """Store a new account; EmailTaken if the e-mail is registered already."""
        ...

    async def find_by_email(self, email: Email) -> Account | None: ...

    async def get(self, account_id: AccountId) -> Account | None: ...

    async def membership(self, account_id: AccountId) -> Membership | None:
        """The bakery and role of a staff account; None for a buyer."""
        ...


@dataclass(frozen=True, slots=True)
class StoredRefreshToken:
    id: str
    account_id: AccountId


class RefreshTokens(Protocol):
    async def add(
        self,
        token_id: str,
        account_id: AccountId,
        token_hash: str,
        issued_at: datetime,
        expires_at: datetime,
    ) -> None: ...

    async def take(self, token_hash: str, now: datetime) -> StoredRefreshToken | None:
        """Use a refresh token once: return it and revoke it in one step. None if it is
        unknown, revoked or expired. Two requests with one token — one gets it."""
        ...

    async def revoke(self, token_id: str, now: datetime) -> None: ...


class PasswordHasher(Protocol):
    def hash(self, password: str) -> str: ...

    def verify(self, stored_hash: str | None, password: str) -> bool:
        """The same cost whether or not there is a stored hash: no timing oracle."""
        ...


class AccessTokens(Protocol):
    def issue(self, requester: Requester, now: datetime) -> str: ...

    def read(self, token: str, now: datetime) -> Requester:
        """TokenExpired or TokenInvalid if the token cannot be trusted."""
        ...
