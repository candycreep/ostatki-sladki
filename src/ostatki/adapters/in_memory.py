"""Storage in memory. Used until PostgreSQL arrives in lab 4A; then it stays as a fake for tests."""

from ostatki.domain.booking.ids import BakeryId, BookingId, BuyerId, OfferId
from ostatki.domain.booking.model import Booking, Offer, PickupCode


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
