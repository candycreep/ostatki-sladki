"""Storage in memory: the fake for scenario tests and for HTTP tests without a database.

It keeps the rules of the ports, not those of the database: there is no
foreign key here, so a booking for a buyer without an account is accepted.
Such rules are checked by the integration tests against PostgreSQL.
"""

from zoneinfo import ZoneInfo

from ostatki.domain.booking.ids import BakeryId, BookingId, BuyerId, OfferId
from ostatki.domain.booking.model import Booking, BookingStatus, Offer, PickupCode


class InMemoryOfferRepository:
    def __init__(self) -> None:
        self._offers: dict[OfferId, Offer] = {}

    async def get(self, offer_id: OfferId) -> Offer | None:
        return self._offers.get(offer_id)

    async def save(self, offer: Offer) -> None:
        self._offers[offer.id] = offer


class InMemoryBookingRepository:
    def __init__(self) -> None:
        self._bookings: dict[BookingId, Booking] = {}

    async def add(self, booking: Booking) -> None:
        self._bookings[booking.id] = booking

    async def find_active(self, buyer_id: BuyerId, offer_id: OfferId) -> Booking | None:
        return next(
            (
                booking
                for booking in self._bookings.values()
                if booking.buyer_id == buyer_id
                and booking.offer_id == offer_id
                and booking.is_active
            ),
            None,
        )

    async def code_in_use(self, bakery_id: BakeryId, code: PickupCode) -> bool:
        return any(
            booking.bakery_id == bakery_id and booking.is_active and booking.pickup_code == code
            for booking in self._bookings.values()
        )

    async def get(self, booking_id: BookingId) -> Booking | None:
        return self._bookings.get(booking_id)

    async def find_by_code(self, bakery_id: BakeryId, code: PickupCode) -> Booking | None:
        held = [
            booking
            for booking in self._bookings.values()
            if booking.bakery_id == bakery_id
            and booking.pickup_code == code
            and booking.status in (BookingStatus.CREATED, BookingStatus.ISSUED)
        ]
        # The created one first, then the most recent issued one
        held.sort(key=lambda b: (b.status is BookingStatus.CREATED, b.created_at), reverse=True)
        return held[0] if held else None

    async def save(self, booking: Booking) -> None:
        self._bookings[booking.id] = booking


class InMemoryPickupPoints:
    """Pickup points known to the test: bakery → time zone of its point."""

    def __init__(self, zones: dict[BakeryId, ZoneInfo] | None = None) -> None:
        self._zones = dict(zones or {})

    def add(self, bakery_id: BakeryId, zone: ZoneInfo) -> None:
        self._zones[bakery_id] = zone

    async def time_zone_of(self, bakery_id: BakeryId) -> ZoneInfo | None:
        return self._zones.get(bakery_id)
