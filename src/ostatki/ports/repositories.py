"""What the scenarios need from storage: only the methods they call."""

from typing import Protocol

from ostatki.domain.booking.ids import BakeryId, BuyerId, OfferId
from ostatki.domain.booking.model import Booking, Offer, PickupCode


class OfferRepository(Protocol):
    def get(self, offer_id: OfferId) -> Offer | None: ...

    def save(self, offer: Offer) -> None: ...


class BookingRepository(Protocol):
    def add(self, booking: Booking) -> None: ...

    def find_active(self, buyer_id: BuyerId, offer_id: OfferId) -> Booking | None:
        """The buyer's booking in state «created» on this offer, if any."""
        ...

    def code_in_use(self, bakery_id: BakeryId, code: PickupCode) -> bool:
        """Whether an active booking of this bakery already holds the code."""
        ...
