"""Composition root: the single place where implementations are chosen.

It belongs to the delivery layer — it uses FastAPI dependencies — so that
domain/ and services/ know nothing about the framework. Each application
gets its own storage (built in create_app): no state is shared between
two applications, and HTTP tests do not depend on each other.
"""

from dataclasses import dataclass, field

from fastapi import Request

from ostatki.adapters.in_memory import InMemoryBookingRepository, InMemoryOfferRepository
from ostatki.adapters.logging_events import LoggingBookingEvents
from ostatki.adapters.system import SecretPickupCodes, SystemClock, UuidGenerator
from ostatki.services.admission import default_booking_rules
from ostatki.services.booking_service import BookingService
from ostatki.services.offer_service import OfferService


@dataclass(frozen=True, slots=True)
class Storage:
    """Storage of one application. In lab 4A: a connection pool to PostgreSQL."""

    offers: InMemoryOfferRepository = field(default_factory=InMemoryOfferRepository)
    bookings: InMemoryBookingRepository = field(default_factory=InMemoryBookingRepository)


def get_offer_service(request: Request) -> OfferService:
    storage: Storage = request.app.state.storage
    return OfferService(offers=storage.offers, clock=SystemClock(), ids=UuidGenerator())


def get_booking_service(request: Request) -> BookingService:
    storage: Storage = request.app.state.storage
    return BookingService(
        offers=storage.offers,
        bookings=storage.bookings,
        clock=SystemClock(),
        ids=UuidGenerator(),
        codes=SecretPickupCodes(),
        events=LoggingBookingEvents(),
        rules=default_booking_rules(storage.bookings),
    )
