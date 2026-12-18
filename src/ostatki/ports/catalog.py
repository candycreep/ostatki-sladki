"""Read side: lists for the API. They return domain objects with what the screens add."""

from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol

from ostatki.domain.booking.ids import BakeryId, BookingId, BuyerId, OfferId
from ostatki.domain.booking.model import Booking, Offer


@dataclass(frozen=True, slots=True)
class BakeryCard:
    id: BakeryId
    name: str
    address: str
    time_zone: str


@dataclass(frozen=True, slots=True)
class OfferListing:
    offer: Offer
    bakery: BakeryCard
    distance_m: int | None = None


@dataclass(frozen=True, slots=True)
class Position:
    """Where a page of «my bookings» ended: the next page starts after it."""

    created_at: datetime
    booking_id: BookingId


class OfferCatalog(Protocol):
    async def cards(self, ids: set[OfferId]) -> dict[OfferId, OfferListing]:
        """Fetch all display details for one page in a single trip."""
        ...

    async def nearby(
        self, latitude: float, longitude: float, radius_m: int | None, now: datetime, limit: int
    ) -> list[OfferListing]:
        """Offers that can be booked now (remaining > 0, window not over), nearest first."""
        ...

    async def card(self, offer_id: OfferId) -> OfferListing | None: ...

    async def of_bakery_on(self, bakery_id: BakeryId, day: date) -> list[OfferListing]:
        """Offers whose window starts on this local day of the bakery."""
        ...

    async def bakery(self, bakery_id: BakeryId) -> BakeryCard | None: ...


class BookingLedger(Protocol):
    async def find(self, booking_id: BookingId) -> Booking | None:
        """A booking to show — read without the lock of BookingRepository.get."""
        ...

    async def of_buyer(
        self, buyer_id: BuyerId, limit: int, after: Position | None
    ) -> list[Booking]:
        """The buyer's bookings, newest first, starting after the position."""
        ...

    async def of_bakery_on(self, bakery_id: BakeryId, day: date) -> list[Booking]:
        """Bookings of the offers whose window starts on this local day."""
        ...
