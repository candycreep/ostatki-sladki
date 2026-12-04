"""Outgoing events of the booking context. Named after the fact, not after the channel."""

from typing import Protocol

from ostatki.domain.booking.model import BookingCreated


class BookingEvents(Protocol):
    async def booking_created(self, event: BookingCreated) -> None: ...
