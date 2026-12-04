"""Scenarios over PostgreSQL when two requests come at once.

The in-code checks cannot stop a race: both requests read the same state, both
pass, both write. These tests make the two requests really concurrent — two
transactions on two connections — and show that the database stops the second.

Rows are committed here (a rollback cannot isolate two connections), so every
test works on an offer of its own with fresh identifiers.
"""

import asyncio
import uuid
from datetime import datetime, timedelta

import asyncpg
import pytest

from ostatki.adapters.logging_events import LoggingBookingEvents
from ostatki.adapters.storage import PostgresStorage
from ostatki.adapters.system import SecretPickupCodes, UuidGenerator
from ostatki.domain.access.model import Requester
from ostatki.domain.booking import errors
from ostatki.domain.booking.ids import BakeryId, BookingId, BuyerId, OfferId
from ostatki.domain.booking.model import Booking, Offer
from ostatki.ports.repositories import OfferRepository
from ostatki.services.admission import default_booking_rules
from ostatki.services.booking_service import BookingRequest, BookingService
from ostatki.services.cancellation import BuyerCancellation
from ostatki.services.offer_service import OfferService, PublishOffer
from ostatki.services.pickup import IssueByCode
from tests.doubles import OMSK_ZONE, FixedClock, staff

pytestmark = pytest.mark.asyncio(loop_scope="session")

KOLOSOK = BakeryId("b0000000-0000-4000-8000-000000000001")
BUYERS = (
    BuyerId("a0000000-0000-4000-8000-000000000001"),
    BuyerId("a0000000-0000-4000-8000-000000000002"),
)
ADMIN = staff(KOLOSOK, "admin", account="a0000000-0000-4000-8000-000000000011")
SELLER = staff(KOLOSOK, "seller", account="a0000000-0000-4000-8000-000000000012")
START = datetime(2030, 10, 14, 19, 0, tzinfo=OMSK_ZONE)
BEFORE_WINDOW = FixedClock(START - timedelta(hours=1))


async def _publish(storage: PostgresStorage, bundle_count: int) -> Offer:
    async with storage.session() as repositories:
        return await OfferService(
            repositories.offers, repositories.points, BEFORE_WINDOW, UuidGenerator()
        ).publish(
            PublishOffer(
                bakery_id=KOLOSOK,
                title="Набор выпечки",
                contents="хлеб",
                regular_price_kopecks=36000,
                reduced_price_kopecks=15000,
                bundle_count=bundle_count,
                pickup_starts_at=START,
                pickup_ends_at=START + timedelta(minutes=90),
            ),
            ADMIN,
        )


async def _remaining(pool: asyncpg.Pool, offer_id: OfferId) -> int:
    value: int = await pool.fetchval(
        "SELECT remaining FROM offers WHERE id = $1", uuid.UUID(offer_id)
    )
    return value


class _BothReadBeforeEitherWrites:
    """Wraps the offer repository: save() waits until both requests have read and
    checked the offer. Without it one request could finish before the other starts,
    and there would be no race to show."""

    def __init__(self, inner: OfferRepository, barrier: asyncio.Barrier) -> None:
        self._inner, self._barrier = inner, barrier

    async def get(self, offer_id: OfferId) -> Offer | None:
        return await self._inner.get(offer_id)

    async def save(self, offer: Offer) -> None:
        await self._barrier.wait()
        await self._inner.save(offer)


async def _book(
    storage: PostgresStorage, offer: Offer, buyer: BuyerId, barrier: asyncio.Barrier
) -> Booking:
    async with storage.session() as repositories:
        return await BookingService(
            offers=_BothReadBeforeEitherWrites(repositories.offers, barrier),
            bookings=repositories.bookings,
            clock=BEFORE_WINDOW,
            ids=UuidGenerator(),
            codes=SecretPickupCodes(),
            events=LoggingBookingEvents(),
            rules=default_booking_rules(repositories.bookings),
        ).create(BookingRequest(offer_id=offer.id, buyer_id=buyer, bundle_count=1))


async def test_last_bundle_booked_twice_at_once_goes_to_one_buyer(pool: asyncpg.Pool) -> None:
    """NFR-04, AC-03.2: both requests saw one bundle left; the database gives it once.
    The second buyer hears «Наборы закончились», as if he had come a second later."""
    storage = PostgresStorage(pool)
    offer = await _publish(storage, bundle_count=1)
    barrier = asyncio.Barrier(2)

    results = await asyncio.gather(
        *(_book(storage, offer, buyer, barrier) for buyer in BUYERS), return_exceptions=True
    )

    booked = [r for r in results if isinstance(r, Booking)]
    refused = [r for r in results if isinstance(r, errors.NotEnoughBundles)]
    assert len(booked) == 1 and len(refused) == 1
    assert refused[0].available == 0
    assert await _remaining(pool, offer.id) == 0
    count = await pool.fetchval(
        "SELECT count(*) FROM bookings WHERE offer_id = $1", uuid.UUID(offer.id)
    )
    assert count == 1


async def test_two_bundles_booked_at_once_from_plenty_both_succeed(pool: asyncpg.Pool) -> None:
    """The protection costs no false refusals: the change is relative, 5 - 1 - 1 = 3."""
    storage = PostgresStorage(pool)
    offer = await _publish(storage, bundle_count=5)
    barrier = asyncio.Barrier(2)

    results = await asyncio.gather(*(_book(storage, offer, b, barrier) for b in BUYERS))

    assert all(isinstance(r, Booking) for r in results)
    assert await _remaining(pool, offer.id) == 3


async def _booked(storage: PostgresStorage, bundle_count: int = 2) -> Booking:
    offer = await _publish(storage, bundle_count=4)
    async with storage.session() as repositories:
        return await BookingService(
            offers=repositories.offers,
            bookings=repositories.bookings,
            clock=BEFORE_WINDOW,
            ids=UuidGenerator(),
            codes=SecretPickupCodes(),
            events=LoggingBookingEvents(),
            rules=default_booking_rules(repositories.bookings),
        ).create(BookingRequest(offer_id=offer.id, buyer_id=BUYERS[0], bundle_count=bundle_count))


async def _issue(storage: PostgresStorage, code: str, staff: Requester) -> Booking:
    async with storage.session() as repositories:
        return await IssueByCode(repositories.bookings, FixedClock(START.replace(minute=12))).issue(
            KOLOSOK, code, staff
        )


async def test_two_staff_members_issuing_one_code_at_once_issue_it_once(
    pool: asyncpg.Pool,
) -> None:
    """AC-05.5: the second one waits for the lock and hears «Уже выдана в 19:12»."""
    storage = PostgresStorage(pool)
    booking = await _booked(storage)

    results = await asyncio.gather(
        _issue(storage, str(booking.pickup_code), ADMIN),
        _issue(storage, str(booking.pickup_code), SELLER),
        return_exceptions=True,
    )

    issued = [r for r in results if isinstance(r, Booking)]
    already = [r for r in results if isinstance(r, errors.AlreadyIssued)]
    assert len(issued) == 1 and len(already) == 1
    assert already[0].issued_at == START.replace(minute=12)


async def _cancel(storage: PostgresStorage, booking_id: BookingId) -> bool:
    async with storage.session() as repositories:
        result = await BuyerCancellation(
            repositories.offers, repositories.bookings, FixedClock(START.replace(hour=18))
        ).cancel(booking_id, BUYERS[0])
        return result.repeated


async def test_cancellation_sent_twice_at_once_returns_the_bundles_once(
    pool: asyncpg.Pool,
) -> None:
    """AC-06.4: from the phone and from the computer — remaining +2, not +4."""
    storage = PostgresStorage(pool)
    booking = await _booked(storage, bundle_count=2)

    repeated = await asyncio.gather(_cancel(storage, booking.id), _cancel(storage, booking.id))

    assert sorted(repeated) == [False, True]
    assert await _remaining(pool, booking.offer_id) == 4


async def test_booking_survives_a_new_pool(pool: asyncpg.Pool, migrated_database_url: str) -> None:
    """NFR-06 at the level of storage: what was committed is there for the next process."""
    booking = await _booked(PostgresStorage(pool))

    other_pool = await asyncpg.create_pool(migrated_database_url, min_size=1, max_size=1)
    try:
        async with PostgresStorage(other_pool).session() as repositories:
            assert await repositories.bookings.get(booking.id) == booking
    finally:
        await other_pool.close()
