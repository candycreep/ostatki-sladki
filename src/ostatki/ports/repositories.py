"""What the scenarios need from storage: only the methods they call.

Methods are asynchronous: the PostgreSQL implementation (lab 4A) waits for
the database without holding the event loop. The in-memory one keeps the
same signatures.
"""

from typing import Protocol

from ostatki.domain.booking.ids import BakeryId, BookingId, BuyerId, OfferId
from ostatki.domain.booking.model import Booking, Offer, PickupCode


class OfferRepository(Protocol):
    async def get(self, offer_id: OfferId) -> Offer | None: ...

    async def save(self, offer: Offer) -> None: ...


class BookingRepository(Protocol):
    async def add(self, booking: Booking) -> None: ...

    async def find_active(self, buyer_id: BuyerId, offer_id: OfferId) -> Booking | None:
        """The buyer's booking in state «created» on this offer, if any."""
        ...

    async def code_in_use(self, bakery_id: BakeryId, code: PickupCode) -> bool:
        """Whether an active booking of this bakery already holds the code."""
        ...

    async def get(self, booking_id: BookingId) -> Booking | None:
        """A booking about to change. The PostgreSQL implementation locks it until
        the end of the transaction: two changes of one booking go one after another."""
        ...

    async def find_by_code(self, bakery_id: BakeryId, code: PickupCode) -> Booking | None:
        """The created booking of the bakery with this code; failing that, the latest
        issued one — to say «already issued at 19:12» (AC-05.2). Locked like get."""
        ...

    async def save(self, booking: Booking) -> None:
        """Store the new state of an existing booking."""
        ...
