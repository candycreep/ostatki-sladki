"""Cancellation of a booking by its buyer (FR-06). Knows nothing about HTTP or SQL."""

from dataclasses import dataclass

from ostatki.domain.booking.errors import BookingNotFound
from ostatki.domain.booking.ids import BookingId, BuyerId
from ostatki.domain.booking.model import Booking, BookingStatus
from ostatki.ports.clock import Clock
from ostatki.ports.repositories import BookingRepository, OfferRepository


@dataclass(frozen=True, slots=True)
class CancellationResult:
    booking: Booking
    repeated: bool  # AC-06.4: the same cancellation again — the first one's result


class BuyerCancellation:
    def __init__(self, offers: OfferRepository, bookings: BookingRepository, clock: Clock) -> None:
        self._offers = offers
        self._bookings = bookings
        self._clock = clock

    async def cancel(self, booking_id: BookingId, buyer_id: BuyerId) -> CancellationResult:
        booking = await self._bookings.get(booking_id)
        # AC-06.5, NFR-02: someone else's booking looks exactly like a missing one
        if booking is None or booking.buyer_id != buyer_id:
            raise BookingNotFound(f"booking {booking_id}")
        # AC-06.4: the booking is locked, so a second, simultaneous cancellation waits
        # for the first and sees it done — bundles are returned once, not twice
        if booking.status is BookingStatus.CANCELLED_BY_BUYER:
            return CancellationResult(booking, repeated=True)

        cancelled = booking.cancel(at=self._clock.now())
        offer = await self._offers.get(booking.offer_id)
        if offer is None:  # the database keeps a booking's offer (foreign key)
            raise BookingNotFound(f"offer of booking {booking_id} is gone")
        await self._offers.save(offer.release(booking.bundle_count))  # AC-06.1
        await self._bookings.save(cancelled)
        return CancellationResult(cancelled, repeated=False)
