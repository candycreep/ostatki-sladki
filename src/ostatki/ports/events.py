"""Outgoing events of the booking context. Named after the fact, not after the channel."""

from typing import Protocol

from ostatki.domain.booking.model import BookingCreated
from ostatki.domain.events import Event


class BookingEvents(Protocol):
    async def booking_created(self, event: BookingCreated) -> None: ...


class EventBus(Protocol):
    async def publish(self, event: Event) -> None: ...


class Notices(Protocol):
    async def send(self, recipient: str, subject: str, text: str, event_id: str) -> None: ...


class TemporaryFailure(Exception):
    """The same input can succeed later."""


class PermanentFailure(Exception):
    """The message or its destination needs human attention."""
