"""The create-booking scenario (FR-03). Knows nothing about HTTP or SQL."""

from collections.abc import Sequence
from dataclasses import dataclass

from ostatki.domain.booking.errors import OfferNotFound, PickupCodesExhausted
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
from ostatki.services.admission import BookingAttempt, BookingRule

# 31^6 codes against at most 50 active bookings of a bakery: a second draw is already
# rare, ten taken codes in a row mean the generator is broken, not unlucky.
MAX_CODE_DRAWS = 10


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
        rules: Sequence[BookingRule],
    ) -> None:
        self._offers = offers
        self._bookings = bookings
        self._clock = clock
        self._ids = ids
        self._codes = codes
        self._events = events
        self._rules = tuple(rules)

    async def create(self, request: BookingRequest) -> Booking:
        require_bundles_per_booking(request.bundle_count)
        offer = await self._offers.get(request.offer_id)
        if offer is None:
            raise OfferNotFound(request.offer_id)

        now = self._clock.now()  # one moment for every rule of this scenario
        attempt = BookingAttempt(request.buyer_id, offer, request.bundle_count, now)
        for rule in self._rules:
            await rule.check(attempt)

        reserved = offer.reserve(request.bundle_count)
        booking = Booking(
            id=BookingId(self._ids.next_id()),
            offer_id=offer.id,
            bakery_id=offer.bakery_id,
            buyer_id=request.buyer_id,
            bundle_count=request.bundle_count,
            pickup_code=await self._free_code(offer.bakery_id),
            window=offer.window,
            created_at=now,
        )
        await self._offers.save(reserved)
        await self._bookings.add(booking)
        await self._events.booking_created(BookingCreated.of(booking))
        return booking

    async def _free_code(self, bakery_id: BakeryId) -> PickupCode:
        """A code not held by any active booking of the bakery (NFR-03)."""
        for _ in range(MAX_CODE_DRAWS):
            code = self._codes.next_code()
            if not await self._bookings.code_in_use(bakery_id, code):
                return code
        raise PickupCodesExhausted(f"{MAX_CODE_DRAWS} codes in a row are taken")
