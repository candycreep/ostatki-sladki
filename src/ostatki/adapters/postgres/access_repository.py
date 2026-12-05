"""PostgreSQL implementations of the access ports and of the repeat keys. SQL by hand."""

from datetime import datetime, timedelta

import asyncpg

from ostatki.adapters.postgres.db import Connection, as_uuid
from ostatki.domain.access.errors import EmailTaken
from ostatki.domain.access.model import Account, AccountId, AccountKind, Email, Membership, Role
from ostatki.ports.access import StoredRefreshToken
from ostatki.ports.idempotency import EarlierAttempt

KEY_LIFETIME = timedelta(hours=24)

_INSERT_ACCOUNT = """
    INSERT INTO accounts (id, email, kind, password_hash) VALUES ($1, $2, $3, $4)
"""
_SELECT_ACCOUNT = """
    SELECT id, email, kind, password_hash, disabled_at FROM accounts
"""
_BY_EMAIL = _SELECT_ACCOUNT + " WHERE email = $1"
_BY_ID = _SELECT_ACCOUNT + " WHERE id = $1"
_MEMBERSHIP = """
    SELECT bakery_id, role FROM staff_members WHERE account_id = $1
     ORDER BY created_at LIMIT 1
"""

_INSERT_REFRESH = """
    INSERT INTO refresh_tokens (id, account_id, token_hash, expires_at, created_at)
    VALUES ($1, $2, $3, $4, $5)
"""
# One step: two exchanges of one token — the row is updated once, the second gets nothing
_TAKE_REFRESH = """
    UPDATE refresh_tokens SET revoked_at = $2
     WHERE token_hash = $1 AND revoked_at IS NULL AND expires_at > $2
    RETURNING id, account_id
"""
_REVOKE_REFRESH = """
    UPDATE refresh_tokens SET revoked_at = $2 WHERE id = $1 AND revoked_at IS NULL
"""

# The insert waits for a concurrent first attempt with the same key to finish:
# then it conflicts and the first result is read, or it inserts if the first failed
_CLAIM_KEY = """
    INSERT INTO idempotency_keys (account_id, operation, key, fingerprint, created_at)
    VALUES ($1, $2, $3, $4, $5)
    ON CONFLICT DO NOTHING
"""
_EARLIER_KEY = """
    SELECT fingerprint, resource_id, created_at FROM idempotency_keys
     WHERE account_id = $1 AND operation = $2 AND key = $3
"""
# A key older than a day behaves as new: the row is taken over
_RECLAIM_KEY = """
    UPDATE idempotency_keys SET fingerprint = $4, resource_id = NULL, created_at = $5
     WHERE account_id = $1 AND operation = $2 AND key = $3
"""
_COMPLETE_KEY = """
    UPDATE idempotency_keys SET resource_id = $4
     WHERE account_id = $1 AND operation = $2 AND key = $3
"""


class PostgresAccounts:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    async def add(self, account: Account) -> None:
        try:
            async with self._connection.transaction():
                await self._connection.execute(
                    _INSERT_ACCOUNT,
                    as_uuid(account.id),
                    str(account.email),
                    account.kind.value,
                    account.password_hash,
                )
        except asyncpg.exceptions.UniqueViolationError as error:
            raise EmailTaken(f"{account.email} is registered") from error

    async def find_by_email(self, email: Email) -> Account | None:
        row = await self._connection.fetchrow(_BY_EMAIL, str(email))
        return _to_account(row) if row else None

    async def get(self, account_id: AccountId) -> Account | None:
        key = as_uuid(account_id)
        row = await self._connection.fetchrow(_BY_ID, key) if key else None
        return _to_account(row) if row else None

    async def membership(self, account_id: AccountId) -> Membership | None:
        row = await self._connection.fetchrow(_MEMBERSHIP, as_uuid(account_id))
        return Membership(str(row["bakery_id"]), Role(row["role"])) if row else None


class PostgresRefreshTokens:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    async def add(
        self,
        token_id: str,
        account_id: AccountId,
        token_hash: str,
        issued_at: datetime,
        expires_at: datetime,
    ) -> None:
        await self._connection.execute(
            _INSERT_REFRESH,
            as_uuid(token_id),
            as_uuid(account_id),
            token_hash,
            expires_at,
            issued_at,
        )

    async def take(self, token_hash: str, now: datetime) -> StoredRefreshToken | None:
        row = await self._connection.fetchrow(_TAKE_REFRESH, token_hash, now)
        return (
            StoredRefreshToken(str(row["id"]), AccountId(str(row["account_id"]))) if row else None
        )

    async def revoke(self, token_id: str, now: datetime) -> None:
        key = as_uuid(token_id)
        if key is not None:
            await self._connection.execute(_REVOKE_REFRESH, key, now)


class PostgresIdempotencyKeys:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    async def claim(
        self, owner: str, operation: str, key: str, fingerprint: str, now: datetime
    ) -> EarlierAttempt | None:
        args = (as_uuid(owner), operation, as_uuid(key))
        status = await self._connection.execute(_CLAIM_KEY, *args, fingerprint, now)
        if status == "INSERT 0 1":
            return None
        row = await self._connection.fetchrow(_EARLIER_KEY, *args)
        if row is None or row["created_at"] <= now - KEY_LIFETIME:
            await self._connection.execute(_RECLAIM_KEY, *args, fingerprint, now)
            return None
        resource = row["resource_id"]
        return EarlierAttempt(row["fingerprint"], str(resource) if resource else None)

    async def complete(self, owner: str, operation: str, key: str, resource_id: str) -> None:
        await self._connection.execute(
            _COMPLETE_KEY, as_uuid(owner), operation, as_uuid(key), as_uuid(resource_id)
        )


def _to_account(row: asyncpg.Record) -> Account:
    return Account(
        id=AccountId(str(row["id"])),
        email=Email(row["email"]),
        kind=AccountKind(row["kind"]),
        password_hash=row["password_hash"],
        disabled=row["disabled_at"] is not None,
    )
