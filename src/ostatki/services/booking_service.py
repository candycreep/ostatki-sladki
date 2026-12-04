"""The create-booking scenario (FR-03). Knows nothing about HTTP or SQL."""

from dataclasses import dataclass

from ostatki.domain.booking import rules
from ostatki.domain.booking.errors import ActiveBookingExists, OfferNotFound
from ostatki.domain.booking.ids import BakeryId, BookingId, BuyerId, OfferId
from ostatki.domain.booking.model import (
    Booking,
    BookingCreated,
    PickupCode,
    require_bundles_per_booking,
)
from ostatki.ports.clock import Clock, IdGenerator
from ostatki.ports.events import BookingEvents
from ostatki.ports.pickup_codes import PickupCodeGenerator
from ostatki.ports.repositories import BookingRepository, OfferRepository


@dataclass(frozen=True, slots=True)
class BookingRequest:
    offer_id: OfferId
    buyer_id: BuyerId
    bundle_count: int


class BookingService:
    def __init__(
        self,
        offers: OfferRepository,
        bookings: BookingRepository,
        clock: Clock,
        ids: IdGenerator,
        codes: PickupCodeGenerator,
        events: BookingEvents,
    ) -> None:
        self._offers = offers
        self._bookings = bookings
        self._clock = clock
        self._ids = ids
        self._codes = codes
        self._events = events

    def create(self, request: BookingRequest) -> Booking:
        require_bundles_per_booking(request.bundle_count)
        offer = self._offers.get(request.offer_id)
        if offer is None:
            raise OfferNotFound(request.offer_id)

        now = self._clock.now()  # one moment for every rule of this scenario
        existing = self._bookings.find_active(request.buyer_id, offer.id)
        if existing is not None:
            raise ActiveBookingExists(existing.id)
        rules.require_accepting_bookings(offer, now)

        reserved = offer.reserve(request.bundle_count)
        booking = Booking(
            id=BookingId(self._ids.next_id()),
            offer_id=offer.id,
            bakery_id=offer.bakery_id,
            buyer_id=request.buyer_id,
            bundle_count=request.bundle_count,
            pickup_code=self._free_code(offer.bakery_id),
            window=offer.window,
            created_at=now,
        )
        self._offers.save(reserved)
        self._bookings.add(booking)
        self._events.booking_created(BookingCreated.of(booking))
        return booking

    def _free_code(self, bakery_id: BakeryId) -> PickupCode:
        """A code not held by any active booking of the bakery (NFR-03)."""
        while True:
            code = self._codes.next_code()
            if not self._bookings.code_in_use(bakery_id, code):
                return code
