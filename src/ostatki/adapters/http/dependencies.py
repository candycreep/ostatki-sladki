"""Composition root: the single place where implementations are chosen.

It belongs to the delivery layer — it uses FastAPI dependencies — so that
domain/ and services/ know nothing about the framework or the database.

The transaction boundary is here, around the whole scenario: a session of the
storage is opened before the handler and closed after it, before the answer is
sent (scope="function"). So the client never sees 201 for a booking that was
not committed, and an error in the handler rolls everything back.
"""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request

from ostatki.adapters.logging_events import LoggingBookingEvents
from ostatki.adapters.storage import Repositories, Storage
from ostatki.adapters.system import SecretPickupCodes, SystemClock, UuidGenerator
from ostatki.services.admission import default_booking_rules
from ostatki.services.booking_service import BookingService
from ostatki.services.offer_service import OfferService


async def get_repositories(request: Request) -> AsyncIterator[Repositories]:
    storage: Storage = request.app.state.storage
    async with storage.session() as repositories:
        yield repositories


ScenarioRepositories = Annotated[Repositories, Depends(get_repositories, scope="function")]


def get_offer_service(repositories: ScenarioRepositories) -> OfferService:
    return OfferService(
        offers=repositories.offers,
        points=repositories.points,
        clock=SystemClock(),
        ids=UuidGenerator(),
    )


def get_booking_service(repositories: ScenarioRepositories) -> BookingService:
    return BookingService(
        offers=repositories.offers,
        bookings=repositories.bookings,
        clock=SystemClock(),
        ids=UuidGenerator(),
        codes=SecretPickupCodes(),
        events=LoggingBookingEvents(),
        rules=default_booking_rules(repositories.bookings),
    )
