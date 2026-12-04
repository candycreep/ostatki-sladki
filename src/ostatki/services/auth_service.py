"""Registration, sign-in, refresh, sign-out (NFR-02, ADR-0004)."""

import hashlib
import secrets
from dataclasses import dataclass
from datetime import timedelta

from ostatki.domain.access.errors import InvalidCredentials, InvalidEmail, TokenInvalid
from ostatki.domain.access.model import (
    Account,
    AccountId,
    AccountKind,
    Email,
    Requester,
    Role,
    require_acceptable_password,
)
from ostatki.ports.access import AccessTokens, Accounts, PasswordHasher, RefreshTokens
from ostatki.ports.clock import Clock, IdGenerator


@dataclass(frozen=True, slots=True)
class TokenPair:
    access_token: str
    refresh_token: str
    expires_in: int  # seconds of the access token


def _digest(refresh_token: str) -> str:
    """The refresh token is 256 random bits, not a password: a fast hash is enough to
    keep it out of the database; nobody can guess the input."""
    return hashlib.sha256(refresh_token.encode()).hexdigest()


class AuthService:
    def __init__(
        self,
        accounts: Accounts,
        refresh_tokens: RefreshTokens,
        passwords: PasswordHasher,
        access_tokens: AccessTokens,
        clock: Clock,
        ids: IdGenerator,
        access_ttl: timedelta,
        refresh_ttl: timedelta,
    ) -> None:
        self._accounts = accounts
        self._refresh = refresh_tokens
        self._passwords = passwords
        self._access = access_tokens
        self._clock = clock
        self._ids = ids
        self._access_ttl = access_ttl
        self._refresh_ttl = refresh_ttl

    async def register_buyer(self, email: str, password: str) -> Account:
        """Only buyers register themselves; staff accounts come from the operator."""
        require_acceptable_password(password)
        account = Account(
            id=AccountId(self._ids.next_id()),
            email=Email(email),
            kind=AccountKind.BUYER,
            password_hash=self._passwords.hash(password),
        )
        await self._accounts.add(account)
        return account

    async def sign_in(self, email: str, password: str) -> TokenPair:
        """One error and one cost for «no such account» and «wrong password»."""
        try:
            account = await self._accounts.find_by_email(Email(email))
        except InvalidEmail:  # not an address — the same answer, the same cost
            account = None
        stored_hash = account.password_hash if account else None
        if not self._passwords.verify(stored_hash, password) or account is None:
            raise InvalidCredentials("invalid e-mail or password")
        if account.disabled:
            raise InvalidCredentials("invalid e-mail or password")
        return await self._issue(account)

    async def refresh(self, refresh_token: str) -> TokenPair:
        """One-time exchange. A disabled account cannot refresh: its staff member loses
        access when the current access token expires, at most 15 minutes (NFR-02)."""
        stored = await self._refresh.take(_digest(refresh_token), self._clock.now())
        if stored is None:
            raise TokenInvalid("refresh token is unknown, used, revoked or expired")
        account = await self._accounts.get(stored.account_id)
        if account is None or account.disabled:
            raise TokenInvalid("the account is disabled")
        return await self._issue(account)

    async def sign_out(self, requester: Requester) -> None:
        await self._refresh.revoke(requester.session_id, self._clock.now())

    async def _issue(self, account: Account) -> TokenPair:
        role, bakery_id = Role.BUYER, None
        if account.kind is AccountKind.STAFF:
            membership = await self._accounts.membership(account.id)
            if membership is None:  # staff without a bakery has nothing to open
                raise InvalidCredentials("invalid e-mail or password")
            role, bakery_id = membership.role, membership.bakery_id
        now = self._clock.now()
        refresh_token = secrets.token_urlsafe(32)
        session_id = self._ids.next_id()
        await self._refresh.add(
            session_id, account.id, _digest(refresh_token), now, now + self._refresh_ttl
        )
        requester = Requester(account.id, role, bakery_id, session_id)
        return TokenPair(
            access_token=self._access.issue(requester, now),
            refresh_token=refresh_token,
            expires_in=int(self._access_ttl.total_seconds()),
        )
