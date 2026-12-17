"""Where the repositories of one scenario come from: memory or PostgreSQL.

A storage opens a session per scenario. For PostgreSQL a session is one
transaction (UnitOfWork): every repository of the scenario works on the same
connection, so the offer and the booking are written together or not at all.
"""

from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from typing import Protocol

import asyncpg

from ostatki.adapters.in_memory import (
    InMemoryAccounts,
    InMemoryBookingRepository,
    InMemoryIdempotencyKeys,
    InMemoryOfferRepository,
    InMemoryPickupPoints,
    InMemoryRefreshTokens,
)
from ostatki.adapters.postgres.access_repository import (
    PostgresAccounts,
    PostgresIdempotencyKeys,
    PostgresRefreshTokens,
)
from ostatki.adapters.postgres.booking_repository import PostgresBookingRepository
from ostatki.adapters.postgres.catalog import PostgresBookingLedger, PostgresOfferCatalog
from ostatki.adapters.postgres.db import UnitOfWork
from ostatki.adapters.postgres.offer_repository import (
    PostgresOfferRepository,
    PostgresPickupPoints,
)
from ostatki.ports.access import Accounts, RefreshTokens
from ostatki.ports.catalog import BookingLedger, OfferCatalog
from ostatki.ports.idempotency import IdempotencyKeys
from ostatki.ports.pickup_points import PickupPoints
from ostatki.ports.repositories import BookingRepository, OfferRepository
from ostatki.services.after_commit import AfterCommit


@dataclass(frozen=True, slots=True)
class Repositories:
    offers: OfferRepository
    bookings: BookingRepository
    points: PickupPoints
    accounts: Accounts
    refresh_tokens: RefreshTokens
    keys: IdempotencyKeys
    # Lists of the API are read from PostgreSQL only: the memory storage serves the
    # tests of the scenarios and of the service skeleton, which do not read lists
    events: AfterCommit = field(default_factory=AfterCommit)
    catalog: OfferCatalog | None = None
    ledger: BookingLedger | None = None


class Storage(Protocol):
    def session(self) -> AbstractAsyncContextManager[Repositories]: ...


@dataclass(frozen=True, slots=True)
class MemoryStorage:
    """Storage of one application in memory: tests and nothing else."""

    offers: InMemoryOfferRepository = field(default_factory=InMemoryOfferRepository)
    bookings: InMemoryBookingRepository = field(default_factory=InMemoryBookingRepository)
    points: InMemoryPickupPoints = field(default_factory=InMemoryPickupPoints)
    accounts: InMemoryAccounts = field(default_factory=InMemoryAccounts)
    refresh_tokens: InMemoryRefreshTokens = field(default_factory=InMemoryRefreshTokens)
    keys: InMemoryIdempotencyKeys = field(default_factory=InMemoryIdempotencyKeys)

    @asynccontextmanager
    async def session(self) -> AsyncIterator[Repositories]:
        yield Repositories(
            offers=self.offers,
            bookings=self.bookings,
            points=self.points,
            accounts=self.accounts,
            refresh_tokens=self.refresh_tokens,
            keys=self.keys,
        )


class PostgresStorage:
    def __init__(self, pool: asyncpg.Pool) -> None:
        self._unit_of_work = UnitOfWork(pool)

    @asynccontextmanager
    async def session(self) -> AsyncIterator[Repositories]:
        async with self._unit_of_work.begin() as connection:
            yield Repositories(
                offers=PostgresOfferRepository(connection),
                bookings=PostgresBookingRepository(connection),
                points=PostgresPickupPoints(connection),
                accounts=PostgresAccounts(connection),
                refresh_tokens=PostgresRefreshTokens(connection),
                keys=PostgresIdempotencyKeys(connection),
                catalog=PostgresOfferCatalog(connection),
                ledger=PostgresBookingLedger(connection),
            )
