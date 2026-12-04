"""Admission rules of a booking: a chain of responsibility.

Each link looks at the attempt and either lets it pass or rejects it with
a domain error; the first rejection stops the chain. The scenario walks
the chain and does not know which rules are in it. A new rule — the pause
after three no-shows (FR-13, v1.1), a withdrawn offer (FR-10) — is a new
link and one line in `default_booking_rules`; BookingService is not edited.

Invariants of the aggregates (И-4 «not more than remains», И-6 «1 to 3
bundles») are not links: they hold inside Offer and Booking whatever the
chain contains.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from ostatki.domain.booking import rules
from ostatki.domain.booking.errors import ActiveBookingExists
from ostatki.domain.booking.ids import BuyerId
from ostatki.domain.booking.model import Offer
from ostatki.ports.repositories import BookingRepository


@dataclass(frozen=True, slots=True)
class BookingAttempt:
    """What a rule may look at: who books what, how many, and when."""

    buyer_id: BuyerId
    offer: Offer
    bundle_count: int
    now: datetime


class BookingRule(Protocol):
    async def check(self, attempt: BookingAttempt) -> None:
        """Return to let the attempt pass, raise a BookingRejected to stop it."""
        ...


class OneActiveBookingPerOffer:
    """AC-03.6: otherwise the limit of three bundles is bypassed by several bookings."""

    def __init__(self, bookings: BookingRepository) -> None:
        self._bookings = bookings

    async def check(self, attempt: BookingAttempt) -> None:
        existing = await self._bookings.find_active(attempt.buyer_id, attempt.offer.id)
        if existing is not None:
            raise ActiveBookingExists(existing.id)


class AcceptingBookingsUntilCutoff:
    """AC-03.5: no new bookings 15 minutes before the end of the window."""

    async def check(self, attempt: BookingAttempt) -> None:
        rules.require_accepting_bookings(attempt.offer, attempt.now)


def default_booking_rules(bookings: BookingRepository) -> Sequence[BookingRule]:
    """The chain in the order of the sequence diagram create-booking.mmd."""
    return (OneActiveBookingPerOffer(bookings), AcceptingBookingsUntilCutoff())
