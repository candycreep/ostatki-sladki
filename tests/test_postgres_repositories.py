"""Repositories against a real PostgreSQL. SQL cannot be checked on a stub.

Every test runs in a transaction rolled back afterwards (fixture `connection`).
The rows the tests rely on — bakeries, pickup points, accounts — are the seeds.
"""

import uuid
from datetime import datetime, timedelta

import asyncpg
import pytest

from ostatki.adapters.postgres.booking_repository import PostgresBookingRepository
from ostatki.adapters.postgres.db import Connection
from ostatki.adapters.postgres.offer_repository import (
    PostgresOfferRepository,
    PostgresPickupPoints,
)
from ostatki.domain.booking import errors
from ostatki.domain.booking.ids import BakeryId, BookingId, BuyerId, OfferId, StaffId
from ostatki.domain.booking.model import (
    Booking,
    BundleDescription,
    Offer,
    PickupCode,
    PickupWindow,
    Price,
)
from tests.doubles import OMSK_ZONE

pytestmark = pytest.mark.asyncio(loop_scope="session")

KOLOSOK = BakeryId("b0000000-0000-4000-8000-000000000001")
KHLEBNITSA = BakeryId("b0000000-0000-4000-8000-000000000002")
BUYER = BuyerId("a0000000-0000-4000-8000-000000000001")
OTHER_BUYER = BuyerId("a0000000-0000-4000-8000-000000000002")
SELLER = StaffId("a0000000-0000-4000-8000-000000000012")
START = datetime(2030, 10, 14, 19, 0, tzinfo=OMSK_ZONE)  # window 19:00-20:30 in Omsk


def _id() -> str:
    return str(uuid.uuid4())


def _offer(bakery: BakeryId = KOLOSOK, bundle_count: int = 4) -> Offer:
    return Offer.publish(
        id=OfferId(_id()),
        bakery_id=bakery,
        description=BundleDescription("Набор выпечки", "2 булочки, круассан, хлеб"),
        price=Price(36000, 15000),
        window=PickupWindow(START, START + timedelta(minutes=90)),
        bundle_count=bundle_count,
    )


def _booking(offer: Offer, buyer: BuyerId = BUYER, code: str = "A7K3PQ", count: int = 1) -> Booking:
    return Booking(
        id=BookingId(_id()),
        offer_id=offer.id,
        bakery_id=offer.bakery_id,
        buyer_id=buyer,
        bundle_count=count,
        pickup_code=PickupCode(code),
        window=offer.window,
        created_at=START.replace(hour=17),
    )


async def _stored_offer(connection: Connection, bundle_count: int = 4) -> Offer:
    offer = _offer(bundle_count=bundle_count)
    await PostgresOfferRepository(connection).save(offer)
    return offer


# --- the aggregate comes back whole ----------------------------------------------------


async def test_offer_is_stored_and_read_back_in_the_time_zone_of_the_point(
    connection: Connection,
) -> None:
    offer = await _stored_offer(connection)

    found = await PostgresOfferRepository(connection).get(offer.id)

    assert found == offer
    assert found is not None and found.window.starts_at.tzinfo == OMSK_ZONE


async def test_booking_is_stored_and_read_back_with_the_window_of_its_offer(
    connection: Connection,
) -> None:
    offer = await _stored_offer(connection)
    booking = _booking(offer)
    repository = PostgresBookingRepository(connection)

    await repository.add(booking)

    assert await repository.get(booking.id) == booking
    assert await repository.find_active(BUYER, offer.id) == booking
    assert await repository.code_in_use(KOLOSOK, booking.pickup_code)


async def test_issued_booking_is_read_back_with_its_issue(connection: Connection) -> None:
    offer = await _stored_offer(connection)
    repository = PostgresBookingRepository(connection)
    booking = _booking(offer)
    await repository.add(booking)
    issued = booking.issue(by=SELLER, at=START.replace(minute=12))

    await repository.save(issued)

    assert await repository.get(booking.id) == issued
    assert not await repository.code_in_use(KOLOSOK, booking.pickup_code)


async def test_cancelled_booking_is_read_back_with_its_cancellation(connection: Connection) -> None:
    offer = await _stored_offer(connection)
    repository = PostgresBookingRepository(connection)
    booking = _booking(offer)
    await repository.add(booking)
    cancelled = booking.cancel(at=START.replace(hour=18))

    await repository.save(cancelled)

    assert await repository.get(booking.id) == cancelled
    assert await repository.find_active(BUYER, offer.id) is None


async def test_time_zone_comes_from_the_pickup_point(connection: Connection) -> None:
    points = PostgresPickupPoints(connection)

    assert await points.time_zone_of(KOLOSOK) == OMSK_ZONE
    assert await points.time_zone_of(BakeryId(_id())) is None
    assert await points.time_zone_of(BakeryId("kolosok")) is None  # not a uuid: no row


# --- lookups by code ------------------------------------------------------------------


async def test_created_booking_is_preferred_to_an_issued_one_with_the_same_code(
    connection: Connection,
) -> None:
    """After an issue the code is free; a new booking may draw it. The seller looks
    for the created one first (FR-05)."""
    repository = PostgresBookingRepository(connection)
    old = _booking(await _stored_offer(connection))
    await repository.add(old)
    await repository.save(old.issue(by=SELLER, at=START.replace(minute=5)))
    new = _booking(await _stored_offer(connection), buyer=OTHER_BUYER)

    await repository.add(new)

    assert await repository.find_by_code(KOLOSOK, PickupCode("A7K3PQ")) == new
    assert await repository.find_by_code(KHLEBNITSA, PickupCode("A7K3PQ")) is None


async def test_issued_booking_is_found_by_its_code_to_say_when(connection: Connection) -> None:
    """AC-05.2: «Уже выдана в 19:12»."""
    repository = PostgresBookingRepository(connection)
    booking = _booking(await _stored_offer(connection))
    await repository.add(booking)
    issued = booking.issue(by=SELLER, at=START.replace(minute=12))
    await repository.save(issued)

    assert await repository.find_by_code(KOLOSOK, PickupCode("A7K3PQ")) == issued


# --- database errors become domain errors ----------------------------------------------


async def test_offer_of_a_bakery_without_a_pickup_point_is_not_stored(
    connection: Connection,
) -> None:
    """И-13: the insert takes the point of the bakery; no point — no offer."""
    offer = _offer(bakery=BakeryId(_id()))

    with pytest.raises(errors.UnknownBakery):
        await PostgresOfferRepository(connection).save(offer)


async def test_booking_of_a_buyer_without_an_account_is_rejected(connection: Connection) -> None:
    booking = _booking(await _stored_offer(connection), buyer=BuyerId(_id()))

    with pytest.raises(errors.UnknownBuyer):
        await PostgresBookingRepository(connection).add(booking)


async def test_second_created_booking_of_a_buyer_is_refused_by_the_database(
    connection: Connection,
) -> None:
    """AC-03.6 when the in-code check was passed by a concurrent request: the partial
    unique index refuses, and the answer points at the booking already held."""
    offer = await _stored_offer(connection)
    repository = PostgresBookingRepository(connection)
    first = _booking(offer, code="A7K3PQ")
    await repository.add(first)

    with pytest.raises(errors.ActiveBookingExists) as raised:
        await repository.add(_booking(offer, code="B8M4RS"))

    assert raised.value.booking_id == first.id


async def test_taken_code_is_refused_by_the_database(connection: Connection) -> None:
    """NFR-03 when two requests drew one code at once."""
    repository = PostgresBookingRepository(connection)
    await repository.add(_booking(await _stored_offer(connection), code="A7K3PQ"))

    with pytest.raises(errors.PickupCodesExhausted):
        await repository.add(
            _booking(await _stored_offer(connection), buyer=OTHER_BUYER, code="A7K3PQ")
        )


async def test_remaining_below_zero_is_refused_and_names_what_is_left(
    connection: Connection,
) -> None:
    """NFR-04: the database refuses; the buyer hears how many bundles are left."""
    offer = await _stored_offer(connection, bundle_count=2)
    stale = PostgresOfferRepository(connection)
    loaded = await stale.get(offer.id)
    assert loaded is not None
    await connection.execute("UPDATE offers SET remaining = 1 WHERE id = $1", uuid.UUID(offer.id))

    with pytest.raises(errors.NotEnoughBundles) as raised:
        await stale.save(loaded.reserve(2))  # it still believes 2 remain

    assert raised.value.available == 1


async def test_error_of_the_database_does_not_leak(connection: Connection) -> None:
    """asyncpg exceptions do not cross the boundary of the repository."""
    offer = await _stored_offer(connection)
    repository = PostgresBookingRepository(connection)
    await repository.add(_booking(offer))

    with pytest.raises(errors.DomainError) as raised:
        await repository.add(_booking(offer, code="B8M4RS"))

    assert "asyncpg" not in type(raised.value).__module__
    assert not isinstance(raised.value, asyncpg.PostgresError)


async def test_change_of_a_final_state_is_refused(connection: Connection) -> None:
    """И-7: every change starts from «created»; the update repeats the condition."""
    repository = PostgresBookingRepository(connection)
    booking = _booking(await _stored_offer(connection))
    await repository.add(booking)
    await repository.save(booking.issue(by=SELLER, at=START.replace(minute=5)))

    with pytest.raises(errors.BookingClosed):
        await repository.save(booking.cancel(at=START.replace(hour=18)))


async def test_identifier_that_is_not_a_uuid_names_no_row(connection: Connection) -> None:
    assert await PostgresOfferRepository(connection).get(OfferId("no-such-offer")) is None
    assert await PostgresBookingRepository(connection).get(BookingId("nope")) is None


# --- constraints at their boundaries: the table is the point of this test -----------------


@pytest.mark.parametrize(
    ("column", "value", "accepted"),
    [
        ("window", timedelta(minutes=14, seconds=59), False),
        ("window", timedelta(minutes=15), True),
        ("window", timedelta(hours=4), True),
        ("window", timedelta(hours=4, seconds=1), False),
        ("remaining", -1, False),
        ("remaining", 0, True),
        ("remaining", 4, True),
        ("remaining", 5, False),
    ],
    ids=[
        "window-14m59s",
        "window-15m",
        "window-4h",
        "window-4h1s",
        "remaining-minus-1",
        "remaining-0",
        "remaining-equal-to-count",
        "remaining-above-count",
    ],
)
async def test_offer_constraints_hold_at_their_boundaries(
    connection: Connection, column: str, value: object, accepted: bool
) -> None:
    """И-1 and the length part of И-3, written past the domain: the database alone
    stands. A refused row leaves the transaction usable thanks to the savepoint."""
    starts = START
    ends = starts + (value if column == "window" else timedelta(minutes=90))  # type: ignore[operator]
    remaining = value if column == "remaining" else 4
    insert = """
        INSERT INTO offers (id, bakery_id, pickup_point_id, title, contents,
                            regular_price_kopecks, reduced_price_kopecks, bundle_count,
                            remaining, window_starts_at, window_ends_at)
        SELECT $1, bakery_id, id, 'Набор', 'хлеб', 36000, 15000, 4, $2, $3, $4
          FROM pickup_points WHERE bakery_id = $5
    """
    try:
        async with connection.transaction():
            await connection.execute(
                insert, uuid.uuid4(), remaining, starts, ends, uuid.UUID(KOLOSOK)
            )
        outcome = True
    except asyncpg.exceptions.CheckViolationError:
        outcome = False

    assert outcome is accepted


@pytest.mark.parametrize(
    ("code", "accepted"),
    [("A7K3PQ", True), ("A7K3P0", False), ("A7K3PI", False), ("a7k3pq", False), ("A7K3P", False)],
    ids=["valid", "zero", "letter-I", "lower-case", "five-characters"],
)
async def test_pickup_code_shape_is_checked_by_the_database(
    connection: Connection, code: str, accepted: bool
) -> None:
    """NFR-03: whatever path writes a booking, its code has the agreed shape."""
    offer = await _stored_offer(connection)
    insert = """
        INSERT INTO bookings (id, offer_id, bakery_id, buyer_id, bundle_count,
                              pickup_code, created_at)
        VALUES ($1, $2, $3, $4, 1, $5, now())
    """
    try:
        async with connection.transaction():
            await connection.execute(
                insert,
                uuid.uuid4(),
                uuid.UUID(offer.id),
                uuid.UUID(KOLOSOK),
                uuid.UUID(BUYER),
                code,
            )
        outcome = True
    except asyncpg.exceptions.CheckViolationError:
        outcome = False

    assert outcome is accepted


# --- expand-then-contract, release 0.8.0: a change goes to both places ---------------------


async def test_change_of_state_is_written_to_the_booking_and_to_the_changes(
    connection: Connection,
) -> None:
    repository = PostgresBookingRepository(connection)
    booking = _booking(await _stored_offer(connection))
    await repository.add(booking)

    await repository.save(booking.issue(by=SELLER, at=START.replace(minute=12)))

    old = await connection.fetchrow(
        "SELECT status, issued_by, issued_at FROM bookings WHERE id = $1", uuid.UUID(booking.id)
    )
    new = await connection.fetchrow(
        "SELECT from_status, to_status, changed_by, changed_at FROM booking_status_changes"
        " WHERE booking_id = $1",
        uuid.UUID(booking.id),
    )
    assert old is not None and new is not None
    assert (old["status"], str(old["issued_by"])) == ("issued", SELLER)
    assert (new["from_status"], new["to_status"], str(new["changed_by"])) == (
        "created",
        "issued",
        SELLER,
    )
    assert new["changed_at"] == old["issued_at"]


async def test_issue_and_cancellation_are_read_from_the_changes(connection: Connection) -> None:
    """Release 0.8.1: the old columns no longer matter for reading — 0005 may drop them."""
    repository = PostgresBookingRepository(connection)
    issued = _booking(await _stored_offer(connection))
    await repository.add(issued)
    await repository.save(issued.issue(by=SELLER, at=START.replace(minute=12)))
    cancelled = _booking(await _stored_offer(connection), buyer=OTHER_BUYER, code="B8M4RS")
    await repository.add(cancelled)
    await repository.save(cancelled.cancel(at=START.replace(hour=18)))
    await connection.execute("UPDATE bookings SET issued_by = NULL, cancelled_by = NULL")

    read_issued = await repository.get(issued.id)
    read_cancelled = await repository.get(cancelled.id)

    assert read_issued is not None and read_issued.issued is not None
    assert read_issued.issued.by == SELLER
    assert read_cancelled is not None and read_cancelled.cancellation is not None
    assert read_cancelled.cancellation.by == OTHER_BUYER
