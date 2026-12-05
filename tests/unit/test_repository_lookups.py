"""Adapter semantics for malformed identifiers and missing records, with no SQL server."""

from unittest.mock import AsyncMock
from uuid import uuid4

import asyncpg
import pytest

from ostatki.adapters.postgres.booking_repository import PostgresBookingRepository
from ostatki.adapters.postgres.catalog import PostgresBookingLedger
from ostatki.adapters.postgres.offer_repository import PostgresOfferRepository, PostgresPickupPoints
from ostatki.domain.booking.ids import BakeryId, BookingId, BuyerId, OfferId
from ostatki.domain.booking.model import PickupCode


@pytest.mark.parametrize("valid", [False, True], ids=["malformed-id", "missing-row"])
async def test_absent_entities_have_no_offer_booking_or_pickup_point(valid: bool) -> None:
    key = str(uuid4()) if valid else "not-a-uuid"
    conn = AsyncMock(spec=asyncpg.Connection)
    conn.fetchrow.return_value = None
    conn.fetchval.return_value = None
    conn.fetch.return_value = []
    bookings = PostgresBookingRepository(conn)
    bakery = BakeryId(key)
    code = PickupCode("AAAAAA")
    assert await bookings.find_active(BuyerId(key), OfferId(key)) is None
    assert await bookings.get(BookingId(key)) is None
    assert await bookings.find_by_code(bakery, code) is None
    assert not await bookings.code_in_use(bakery, code)
    assert await PostgresOfferRepository(conn).get(OfferId(key)) is None
    assert await PostgresPickupPoints(conn).time_zone_of(bakery) is None
    assert await PostgresBookingLedger(conn).of_buyer(BuyerId(key), 5, None) == []
    if not valid:
        assert not conn.mock_calls
