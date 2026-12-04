"""Connection pool and transaction boundaries."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

import asyncpg
from asyncpg.pool import PoolConnectionProxy

# A connection of the pool, or one opened directly (tests): the same interface
type Connection = asyncpg.Connection[asyncpg.Record] | PoolConnectionProxy[asyncpg.Record]

POOL_MIN_SIZE = 2
POOL_MAX_SIZE = 10
# Mandatory. A query without a limit can hold a pooled connection forever; a few
# such queries exhaust the pool while the liveness check still answers «ok».
COMMAND_TIMEOUT_SECONDS = 5.0


async def create_pool(database_url: str) -> asyncpg.Pool:
    """Create the pool at start-up: a database that cannot be reached stops the
    deployment, instead of failing the first user's request."""
    return await asyncpg.create_pool(
        dsn=database_url,
        min_size=POOL_MIN_SIZE,
        max_size=POOL_MAX_SIZE,
        command_timeout=COMMAND_TIMEOUT_SECONDS,
    )


class UnitOfWork:
    """Owns the transaction. The scenario decides its boundaries, not the storage:
    a scenario that writes the offer and the booking needs both writes or none."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    @asynccontextmanager
    async def begin(self) -> AsyncIterator[Connection]:
        async with self._pool.acquire() as connection, connection.transaction():
            yield connection


def as_uuid(value: str | None) -> UUID | None:
    """Identifiers are strings in the domain and uuid in the database. A string that
    is not a uuid names no row: lookups answer «none», writes «unknown»."""
    if value is None:
        return None
    try:
        return UUID(value)
    except ValueError:
        return None
