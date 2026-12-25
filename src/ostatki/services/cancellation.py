"""Cancellation of a booking by its buyer (FR-06). Knows nothing about HTTP or SQL."""

from dataclasses import asdict, dataclass

from ostatki.domain.access.model import Requester
from ostatki.domain.booking.errors import BookingNotFound
from ostatki.domain.booking.ids import BakeryId, BookingId, BuyerId
from ostatki.domain.booking.model import Booking, BookingStatus
from ostatki.domain.events import CANCELLED, BookingCancelled, BookingWithdrawn, Event
from ostatki.ports.clock import Clock
from ostatki.ports.repositories import BookingRepository, OfferRepository
from ostatki.services.access import require_staff_of
from ostatki.services.after_commit import AfterCommit


@dataclass(frozen=True, slots=True)
class CancellationResult:
    booking: Booking
    repeated: bool  # AC-06.4: the same cancellation again — the first one's result


class BuyerCancellation:
    def __init__(
        self,
        offers: OfferRepository,
        bookings: BookingRepository,
        clock: Clock,
        events: AfterCommit | None = None,
    ) -> None:
        self._offers = offers
        self._bookings = bookings
        self._clock = clock
        self._events = events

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
        if self._events is not None:
            self._events.record(
                Event(CANCELLED, booking.id, payload=asdict(BookingCancelled.of(booking)))
            )
        return CancellationResult(cancelled, repeated=False)


class BakeryWithdrawal:
    def __init__(self, bookings: BookingRepository, clock: Clock, events: AfterCommit) -> None:
        self._bookings = bookings
        self._clock = clock
        self._events = events

    async def withdraw(
        self, requester: Requester, bakery_id: BakeryId, booking_id: BookingId, reason: str
    ) -> Booking:
        author = require_staff_of(requester, bakery_id, admin=True)
        booking = await self._bookings.get(booking_id)
        if booking is None or booking.bakery_id != bakery_id:
            raise BookingNotFound("unknown booking")
        # FR-14: the bakery no longer has the bundles. Never return them to stock.
        withdrawn = booking.withdraw(by=author, at=self._clock.now(), reason=reason)
        await self._bookings.save(withdrawn)
        payload = BookingWithdrawn(
            BookingCancelled.of(booking), reason=reason.strip(), withdrawn_by=author
        )
        self._events.record(payload.event())
        return withdrawn
