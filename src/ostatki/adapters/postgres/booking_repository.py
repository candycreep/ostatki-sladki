"""PostgreSQL implementation of BookingRepository. SQL by hand.

The aggregate is read whole: the row of the booking, its issue and its
cancellation, and the pickup window of its offer — the domain keeps a copy of
the window in the booking, the database keeps it once, in the offer.
"""

from datetime import datetime
from uuid import UUID
from zoneinfo import ZoneInfo

import asyncpg

from ostatki.adapters.postgres.db import Connection, as_uuid
from ostatki.domain.booking.errors import (
    ActiveBookingExists,
    BookingClosed,
    OfferNotFound,
    PickupCodesExhausted,
    UnknownBuyer,
)
from ostatki.domain.booking.ids import BakeryId, BookingId, BuyerId, OfferId, StaffId
from ostatki.domain.booking.model import (
    Booking,
    BookingStatus,
    Cancellation,
    Issue,
    PickupCode,
    PickupWindow,
)

_SELECT_BOOKING = """
    SELECT b.id, b.offer_id, b.bakery_id, b.buyer_id, b.bundle_count, b.pickup_code,
           b.status, b.created_at, b.issued_at, b.issued_by,
           b.cancelled_at, b.cancelled_by, b.cancel_reason,
           o.window_starts_at, o.window_ends_at, p.time_zone
      FROM bookings b
      JOIN offers o ON o.id = b.offer_id
      JOIN pickup_points p ON p.id = o.pickup_point_id
"""

# Read to be changed: the row stays locked until the transaction ends, so two
# changes of one booking (AC-05.5, AC-06.4) go one after another
_GET_FOR_CHANGE = (
    _SELECT_BOOKING
    + """
     WHERE b.id = $1
       FOR UPDATE OF b
"""
)

_FIND_ACTIVE = (
    _SELECT_BOOKING
    + """
     WHERE b.buyer_id = $1 AND b.offer_id = $2 AND b.status = 'created'
"""
)

# The created booking first; failing that, the latest issued one (AC-05.2)
_FIND_BY_CODE = (
    _SELECT_BOOKING
    + """
     WHERE b.bakery_id = $1 AND b.pickup_code = $2 AND b.status IN ('created', 'issued')
     ORDER BY b.status = 'created' DESC, b.created_at DESC
     LIMIT 1
       FOR UPDATE OF b
"""
)

_CODE_IN_USE = """
    SELECT EXISTS (
        SELECT 1 FROM bookings
         WHERE bakery_id = $1 AND pickup_code = $2 AND status = 'created'
    )
"""

_INSERT_BOOKING = """
    INSERT INTO bookings (id, offer_id, bakery_id, buyer_id, bundle_count,
                          pickup_code, status, created_at)
    VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
"""

# Every change of state starts from «created» (И-7): the condition repeats it,
# so a change that slipped past the lock does not overwrite a final state
_CHANGE_STATE = """
    UPDATE bookings
       SET status = $2, issued_at = $3, issued_by = $4,
           cancelled_at = $5, cancelled_by = $6, cancel_reason = $7
     WHERE id = $1 AND status = 'created'
"""

# Expand-then-contract, release 0.8.0: every change is also written to the table
# of changes (migration 0004); reads still go to the columns of the booking
_RECORD_CHANGE = """
    INSERT INTO booking_status_changes
           (id, booking_id, from_status, to_status, changed_by, reason, changed_at)
    VALUES (gen_random_uuid(), $1, 'created', $2, $3, $4, $5)
"""

_STATUS = """
    SELECT status FROM bookings WHERE id = $1
"""


class PostgresBookingRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    async def add(self, booking: Booking) -> None:
        buyer = as_uuid(booking.buyer_id)
        if buyer is None:
            raise UnknownBuyer(f"buyer {booking.buyer_id} has no account")
        try:
            # A savepoint: after a refused insert we still read who holds the place
            async with self._connection.transaction():
                await self._connection.execute(
                    _INSERT_BOOKING,
                    as_uuid(booking.id),
                    as_uuid(booking.offer_id),
                    as_uuid(booking.bakery_id),
                    buyer,
                    booking.bundle_count,
                    str(booking.pickup_code),
                    booking.status.value,
                    booking.created_at,
                )
        except asyncpg.exceptions.UniqueViolationError as error:
            # The in-code checks passed, then a concurrent request got there first
            if error.constraint_name == "bookings_one_active_per_buyer":
                existing = await self.find_active(booking.buyer_id, booking.offer_id)
                raise ActiveBookingExists(existing.id if existing else booking.id) from error
            if error.constraint_name == "bookings_pickup_code_unique":
                raise PickupCodesExhausted("the drawn code was taken concurrently") from error
            raise
        except asyncpg.exceptions.ForeignKeyViolationError as error:
            if error.constraint_name == "bookings_buyer_fk":
                raise UnknownBuyer(f"buyer {booking.buyer_id} has no account") from error
            if error.constraint_name == "bookings_offer_fk":
                raise OfferNotFound(booking.offer_id) from error
            raise

    async def find_active(self, buyer_id: BuyerId, offer_id: OfferId) -> Booking | None:
        buyer, offer = as_uuid(buyer_id), as_uuid(offer_id)
        if buyer is None or offer is None:
            return None
        row = await self._connection.fetchrow(_FIND_ACTIVE, buyer, offer)
        return _to_booking(row) if row else None

    async def code_in_use(self, bakery_id: BakeryId, code: PickupCode) -> bool:
        bakery = as_uuid(bakery_id)
        if bakery is None:
            return False
        return bool(await self._connection.fetchval(_CODE_IN_USE, bakery, str(code)))

    async def get(self, booking_id: BookingId) -> Booking | None:
        key = as_uuid(booking_id)
        if key is None:
            return None
        row = await self._connection.fetchrow(_GET_FOR_CHANGE, key)
        return _to_booking(row) if row else None

    async def find_by_code(self, bakery_id: BakeryId, code: PickupCode) -> Booking | None:
        bakery = as_uuid(bakery_id)
        if bakery is None:
            return None
        row = await self._connection.fetchrow(_FIND_BY_CODE, bakery, str(code))
        return _to_booking(row) if row else None

    async def save(self, booking: Booking) -> None:
        issued, cancellation = booking.issued, booking.cancellation
        status = await self._connection.execute(
            _CHANGE_STATE,
            as_uuid(booking.id),
            booking.status.value,
            issued.at if issued else None,
            as_uuid(issued.by) if issued else None,
            cancellation.at if cancellation else None,
            as_uuid(cancellation.by) if cancellation else None,
            cancellation.reason if cancellation else None,
        )
        if status == "UPDATE 0":
            current = await self._connection.fetchval(_STATUS, as_uuid(booking.id))
            raise BookingClosed(current or "missing")
        author = issued.by if issued else cancellation.by if cancellation else None
        moment = issued.at if issued else cancellation.at if cancellation else None
        await self._connection.execute(
            _RECORD_CHANGE,
            as_uuid(booking.id),
            booking.status.value,
            as_uuid(author),
            cancellation.reason if cancellation else None,
            moment,
        )


def _to_booking(row: asyncpg.Record) -> Booking:
    """Rows into the aggregate: a booking with its issue or cancellation, and the
    window of its offer in the time zone of the pickup point."""
    zone = ZoneInfo(row["time_zone"])
    return Booking(
        id=BookingId(str(row["id"])),
        offer_id=OfferId(str(row["offer_id"])),
        bakery_id=BakeryId(str(row["bakery_id"])),
        buyer_id=BuyerId(str(row["buyer_id"])),
        bundle_count=row["bundle_count"],
        pickup_code=PickupCode(row["pickup_code"]),
        window=PickupWindow(
            row["window_starts_at"].astimezone(zone), row["window_ends_at"].astimezone(zone)
        ),
        created_at=row["created_at"].astimezone(zone),
        status=BookingStatus(row["status"]),
        issued=_issue(row["issued_at"], row["issued_by"], zone),
        cancellation=_cancellation(row, zone),
    )


def _issue(at: datetime | None, by: UUID | None, zone: ZoneInfo) -> Issue | None:
    if at is None:
        return None
    # The staff account may be gone (ON DELETE SET NULL): the fact stays, the author not
    return Issue(at=at.astimezone(zone), by=StaffId(str(by)) if by else None)


def _cancellation(row: asyncpg.Record, zone: ZoneInfo) -> Cancellation | None:
    if row["cancelled_at"] is None:
        return None
    by: BuyerId | StaffId | None = None
    if row["cancelled_by"] is not None:
        account = str(row["cancelled_by"])
        by = StaffId(account) if row["status"] == "cancelled_by_bakery" else BuyerId(account)
    return Cancellation(at=row["cancelled_at"].astimezone(zone), by=by, reason=row["cancel_reason"])
