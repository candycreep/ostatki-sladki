"""Read scenarios: offers nearby, the card, «my bookings», the bakery's day (FR-02…FR-04).

They read and decide who may see what; they change nothing.
"""

import base64
import binascii
from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from ostatki.domain.access.model import Requester
from ostatki.domain.booking.errors import (
    BakeryNotFound,
    BookingNotFound,
    InvalidCursor,
    OfferNotFound,
    PlaceNotFound,
)
from ostatki.domain.booking.ids import BakeryId, BookingId, OfferId
from ostatki.domain.booking.model import Booking, BookingStatus
from ostatki.ports.catalog import BakeryCard, BookingLedger, OfferCatalog, OfferListing, Position
from ostatki.ports.clock import Clock
from ostatki.ports.places import Place, Places
from ostatki.services.access import require_buyer, require_staff_of


class OfferBrowsing:
    def __init__(self, catalog: OfferCatalog, clock: Clock) -> None:
        self._catalog = catalog
        self._clock = clock

    async def nearby(
        self, latitude: float, longitude: float, radius_m: int | None, limit: int
    ) -> list[OfferListing]:
        """AC-02.1…AC-02.3: bookable offers, nearest first; no radius — all of them."""
        return await self._catalog.nearby(latitude, longitude, radius_m, self._clock.now(), limit)

    async def card(self, offer_id: OfferId) -> OfferListing:
        """AC-02.5, AC-02.6: shown with remaining 0 too."""
        listing = await self._catalog.card(offer_id)
        if listing is None:
            raise OfferNotFound(offer_id)
        return listing

    async def of_bakery(
        self, requester: Requester, bakery_id: BakeryId, day: date | None
    ) -> tuple[date, list[OfferListing]]:
        require_staff_of(requester, bakery_id)
        bakery = await _bakery(self._catalog, bakery_id)
        day = day or _today(bakery, self._clock.now())
        return day, await self._catalog.of_bakery_on(bakery_id, day)


@dataclass(frozen=True, slots=True)
class BakeryDay:
    day: date
    offers: list[OfferListing]
    bookings: list[Booking]
    to_collect: int  # bundles of the bookings still «created» (AC-04.1)
    now: datetime


class BookingViews:
    def __init__(self, catalog: OfferCatalog, ledger: BookingLedger, clock: Clock) -> None:
        self._catalog = catalog
        self._ledger = ledger
        self._clock = clock

    async def offers_for(self, bookings: list[Booking]) -> dict[OfferId, OfferListing]:
        return await self._catalog.cards({booking.offer_id for booking in bookings})

    async def mine(
        self, requester: Requester, limit: int, cursor: str | None
    ) -> tuple[list[Booking], str | None]:
        """Newest first. One booking more than asked tells whether a next page exists."""
        buyer = require_buyer(requester)
        after = _decode(cursor) if cursor else None
        found = await self._ledger.of_buyer(buyer, limit + 1, after)
        page = found[:limit]
        has_more = len(found) > limit
        return page, _encode(page[-1]) if has_more and page else None

    async def one(self, requester: Requester, booking_id: BookingId) -> Booking:
        """Someone else's booking is reported as absent: 403 would confirm it exists."""
        buyer = require_buyer(requester)
        booking = await self._ledger.find(booking_id)
        if booking is None or booking.buyer_id != buyer:
            raise BookingNotFound(f"booking {booking_id}")
        return booking

    async def bakery_day(
        self, requester: Requester, bakery_id: BakeryId, day: date | None
    ) -> BakeryDay:
        """FR-04. «Not collected» is read at this moment, not stored (AC-04.5, ADR-0005)."""
        require_staff_of(requester, bakery_id)
        bakery = await _bakery(self._catalog, bakery_id)
        now = self._clock.now()
        day = day or _today(bakery, now)
        offers = await self._catalog.of_bakery_on(bakery_id, day)
        bookings = await self._ledger.of_bakery_on(bakery_id, day)
        to_collect = sum(
            b.bundle_count for b in bookings if b.status_at(now) is BookingStatus.CREATED
        )
        return BakeryDay(day, offers, bookings, to_collect, now)


class PlaceSearch:
    def __init__(self, places: Places) -> None:
        self._places = places

    async def find(self, query: str) -> Place:
        place = await self._places.find(query.strip())
        if place is None:
            raise PlaceNotFound(query)
        return place


async def _bakery(catalog: OfferCatalog, bakery_id: BakeryId) -> BakeryCard:
    bakery = await catalog.bakery(bakery_id)
    if bakery is None:
        raise BakeryNotFound(f"bakery {bakery_id}")
    return bakery


def _today(bakery: BakeryCard, now: datetime) -> date:
    """«Today» is the local day of the pickup point (AC-04.3)."""
    return now.astimezone(ZoneInfo(bakery.time_zone)).date()


def _encode(last: Booking) -> str:
    raw = f"{last.created_at.isoformat()}|{last.id}".encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _decode(cursor: str) -> Position:
    """The cursor is opaque to the client; a damaged one is an error, not a first page."""
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
        moment, booking_id = raw.split("|", 1)
        created_at = datetime.fromisoformat(moment)
    except (binascii.Error, UnicodeDecodeError, ValueError) as error:
        raise InvalidCursor("damaged cursor") from error
    if created_at.tzinfo is None or not booking_id:
        raise InvalidCursor("damaged cursor")
    return Position(created_at, BookingId(booking_id))
