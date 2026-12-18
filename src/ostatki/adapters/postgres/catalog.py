"""PostgreSQL implementation of the read side: lists of the API. SQL by hand.

The distance is the haversine formula of domain/booking/geo.py, written in SQL: the
pickup point does not move (C-11), so the offer reads its coordinates by key instead
of keeping a second copy (docs/architecture/data-notes.md).
"""

from datetime import date, datetime

import asyncpg

from ostatki.adapters.postgres.booking_repository import BY_ID, SELECT_BOOKING, to_booking
from ostatki.adapters.postgres.db import Connection, as_uuid
from ostatki.adapters.postgres.offer_repository import to_offer
from ostatki.domain.booking.ids import BakeryId, BookingId, BuyerId, OfferId
from ostatki.domain.booking.model import Booking
from ostatki.ports.catalog import BakeryCard, OfferListing, Position

_LISTING = """
    SELECT o.id, o.bakery_id, o.title, o.contents,
           o.regular_price_kopecks, o.reduced_price_kopecks,
           o.bundle_count, o.remaining, o.window_starts_at, o.window_ends_at,
           o.status, p.time_zone, p.address, k.name AS bakery_name,
           2 * 6371000 * asin(sqrt(
               power(sin(radians(p.latitude::float8 - $1) / 2), 2)
               + cos(radians($1)) * cos(radians(p.latitude::float8))
                 * power(sin(radians(p.longitude::float8 - $2) / 2), 2)
           )) AS distance_m
      FROM offers o
      JOIN pickup_points p ON p.id = o.pickup_point_id
      JOIN bakeries k ON k.id = o.bakery_id
"""

# AC-02.1, AC-02.2: can be booked now — remaining above zero, the window not over;
# the radius includes its border; nearest first, ties by id for a stable order
_NEARBY = (
    "SELECT * FROM ("
    + _LISTING
    + """
     WHERE o.status = 'active' AND o.remaining > 0 AND o.window_ends_at > $3
    ) AS listing
     WHERE $4::integer IS NULL OR distance_m <= $4
     ORDER BY distance_m, id
     LIMIT $5
"""
)

_CARD = _LISTING + " WHERE o.id = $3"

# «A day» is the local day of the pickup point (AC-04.3)
_OF_BAKERY_ON = (
    _LISTING
    + """
     WHERE o.bakery_id = $3 AND (o.window_starts_at AT TIME ZONE p.time_zone)::date = $4
     ORDER BY o.window_starts_at, o.id
"""
)

_BAKERY = """
    SELECT k.id, k.name, p.address, p.time_zone
      FROM bakeries k JOIN pickup_points p ON p.bakery_id = k.id
     WHERE k.id = $1
"""

# A page of «my bookings»: newest first, strictly after the last one of the previous page
_OF_BUYER = (
    SELECT_BOOKING
    + """
     WHERE b.buyer_id = $1
       AND ($2::timestamptz IS NULL OR (b.created_at, b.id) < ($2, $3::uuid))
     ORDER BY b.created_at DESC, b.id DESC
     LIMIT $4
"""
)

_BOOKINGS_OF_BAKERY_ON = (
    SELECT_BOOKING
    + """
     WHERE b.bakery_id = $1 AND (o.window_starts_at AT TIME ZONE p.time_zone)::date = $2
     ORDER BY b.created_at, b.id
"""
)


class PostgresOfferCatalog:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    async def nearby(
        self, latitude: float, longitude: float, radius_m: int | None, now: datetime, limit: int
    ) -> list[OfferListing]:
        rows = await self._connection.fetch(_NEARBY, latitude, longitude, now, radius_m, limit)
        return [_listing(row, with_distance=True) for row in rows]

    async def cards(self, ids: set[OfferId]) -> dict[OfferId, OfferListing]:
        if not ids:
            return {}
        rows = await self._connection.fetch(
            _LISTING + " WHERE o.id = ANY($3::uuid[])", 0.0, 0.0, [as_uuid(key) for key in ids]
        )
        return {OfferId(str(row["id"])): _listing(row) for row in rows}

    async def card(self, offer_id: OfferId) -> OfferListing | None:
        key = as_uuid(offer_id)
        row = await self._connection.fetchrow(_CARD, 0.0, 0.0, key) if key else None
        return _listing(row) if row else None

    async def of_bakery_on(self, bakery_id: BakeryId, day: date) -> list[OfferListing]:
        key = as_uuid(bakery_id)
        rows = await self._connection.fetch(_OF_BAKERY_ON, 0.0, 0.0, key, day) if key else []
        return [_listing(row) for row in rows]

    async def bakery(self, bakery_id: BakeryId) -> BakeryCard | None:
        key = as_uuid(bakery_id)
        row = await self._connection.fetchrow(_BAKERY, key) if key else None
        if row is None:
            return None
        return BakeryCard(BakeryId(str(row["id"])), row["name"], row["address"], row["time_zone"])


class PostgresBookingLedger:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    async def find(self, booking_id: BookingId) -> Booking | None:
        key = as_uuid(booking_id)
        row = await self._connection.fetchrow(BY_ID, key) if key else None
        return to_booking(row) if row else None

    async def of_buyer(
        self, buyer_id: BuyerId, limit: int, after: Position | None
    ) -> list[Booking]:
        key = as_uuid(buyer_id)
        last_id = as_uuid(after.booking_id) if after else None
        if key is None or (after is not None and last_id is None):
            return []
        rows = await self._connection.fetch(
            _OF_BUYER, key, after.created_at if after else None, last_id, limit
        )
        return [to_booking(row) for row in rows]

    async def of_bakery_on(self, bakery_id: BakeryId, day: date) -> list[Booking]:
        key = as_uuid(bakery_id)
        rows = await self._connection.fetch(_BOOKINGS_OF_BAKERY_ON, key, day) if key else []
        return [to_booking(row) for row in rows]


def _listing(row: asyncpg.Record, *, with_distance: bool = False) -> OfferListing:
    bakery = BakeryCard(
        BakeryId(str(row["bakery_id"])), row["bakery_name"], row["address"], row["time_zone"]
    )
    distance = round(row["distance_m"]) if with_distance else None
    return OfferListing(offer=to_offer(row), bakery=bakery, distance_m=distance)
