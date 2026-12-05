"""PostgreSQL implementation of OfferRepository and PickupPoints. SQL by hand.

Three duties and no more: run the query, translate rows into domain objects,
translate database errors into domain errors. No business rules.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

import asyncpg

from ostatki.adapters.postgres.db import Connection, as_uuid
from ostatki.domain.booking.errors import NotEnoughBundles, UnknownBakery
from ostatki.domain.booking.ids import BakeryId, OfferId
from ostatki.domain.booking.model import (
    BundleDescription,
    Offer,
    OfferStatus,
    PickupWindow,
    Price,
)

_SELECT_OFFER = """
    SELECT o.id, o.bakery_id, o.title, o.contents,
           o.regular_price_kopecks, o.reduced_price_kopecks,
           o.bundle_count, o.remaining, o.window_starts_at, o.window_ends_at,
           o.status, p.time_zone
      FROM offers o
      JOIN pickup_points p ON p.id = o.pickup_point_id
     WHERE o.id = $1
"""

# The pickup point is the bakery's only one (И-12). No point — no row inserted:
# the bakery is unknown or cannot publish (И-13).
_INSERT_OFFER = """
    INSERT INTO offers (id, bakery_id, pickup_point_id, title, contents,
                        regular_price_kopecks, reduced_price_kopecks,
                        bundle_count, remaining, window_starts_at, window_ends_at, status)
    SELECT $1, p.bakery_id, p.id, $3, $4, $5, $6, $7, $8, $9, $10, $11
      FROM pickup_points p
     WHERE p.bakery_id = $2
"""

# NFR-04. The change is relative to the row as it is now, not «set remaining to
# the value this request computed»: two bookings of one bundle each, made at once
# from remaining 5, give 3, not 4. When the last bundle goes twice, the second
# update breaks offers_remaining_within_count and the database refuses it.
_CHANGE_REMAINING = """
    UPDATE offers SET remaining = remaining + $2 WHERE id = $1
"""

_REMAINING = """
    SELECT remaining FROM offers WHERE id = $1
"""

_TIME_ZONE = """
    SELECT time_zone FROM pickup_points WHERE bakery_id = $1
"""


class PostgresOfferRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection
        # What this transaction read: save() writes the difference, not the value
        self._loaded: dict[OfferId, Offer] = {}

    async def get(self, offer_id: OfferId) -> Offer | None:
        key = as_uuid(offer_id)
        if key is None:
            return None
        row = await self._connection.fetchrow(_SELECT_OFFER, key)
        if row is None:
            return None
        offer = _to_offer(row)
        self._loaded[offer.id] = offer
        return offer

    async def save(self, offer: Offer) -> None:
        before = self._loaded.get(offer.id)
        if before is None:
            await self._insert(offer)
        elif offer.remaining != before.remaining:
            await self._change_remaining(offer, offer.remaining - before.remaining)
        self._loaded[offer.id] = offer

    async def _insert(self, offer: Offer) -> None:
        bakery = as_uuid(offer.bakery_id)
        if bakery is None:
            raise UnknownBakery(offer.bakery_id)
        status = await self._connection.execute(
            _INSERT_OFFER,
            as_uuid(offer.id),
            bakery,
            offer.description.title,
            offer.description.contents,
            offer.price.regular_kopecks,
            offer.price.reduced_kopecks,
            offer.bundle_count,
            offer.remaining,
            offer.window.starts_at,
            offer.window.ends_at,
            offer.status.value,
        )
        if status == "INSERT 0 0":
            raise UnknownBakery(offer.bakery_id)

    async def _change_remaining(self, offer: Offer, delta: int) -> None:
        try:
            # A savepoint: after a refused statement the transaction can still ask
            # how many bundles are left, to name the number to the buyer (AC-03.3)
            async with self._connection.transaction():
                await self._connection.execute(_CHANGE_REMAINING, as_uuid(offer.id), delta)
        except asyncpg.exceptions.CheckViolationError as error:
            if error.constraint_name != "offers_remaining_within_count" or delta > 0:
                raise
            available = await self._connection.fetchval(_REMAINING, as_uuid(offer.id))
            raise NotEnoughBundles(available=available) from error


class PostgresPickupPoints:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    async def time_zone_of(self, bakery_id: BakeryId) -> ZoneInfo | None:
        key = as_uuid(bakery_id)
        if key is None:
            return None
        name = await self._connection.fetchval(_TIME_ZONE, key)
        return ZoneInfo(name) if name is not None else None


def _to_offer(row: asyncpg.Record) -> Offer:
    """Rows into the aggregate. The window comes back in the point's time zone:
    the database keeps moments, the zone lives in pickup_points."""
    zone = ZoneInfo(row["time_zone"])
    return Offer(
        id=OfferId(str(row["id"])),
        bakery_id=BakeryId(str(row["bakery_id"])),
        description=BundleDescription(row["title"], row["contents"]),
        price=Price(row["regular_price_kopecks"], row["reduced_price_kopecks"]),
        window=_window(row["window_starts_at"], row["window_ends_at"], zone),
        bundle_count=row["bundle_count"],
        remaining=row["remaining"],
        status=OfferStatus(row["status"]),
    )


def _window(starts_at: datetime, ends_at: datetime, zone: ZoneInfo) -> PickupWindow:
    return PickupWindow(starts_at.astimezone(zone), ends_at.astimezone(zone))
