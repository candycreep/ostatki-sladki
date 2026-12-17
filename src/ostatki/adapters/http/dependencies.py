"""Composition root: the single place where implementations are chosen.

It belongs to the delivery layer — it uses FastAPI dependencies — so that
domain/ and services/ know nothing about the framework or the database.

The transaction boundary is here, around the whole scenario: a session of the
storage is opened before the handler and closed after it, before the answer is
sent (scope="function"). So the client never sees 201 for a booking that was
not committed, and an error in the handler rolls everything back.
"""

from collections.abc import AsyncGenerator
from datetime import timedelta
from typing import Annotated

from fastapi import Depends, Request

from ostatki.adapters.storage import Repositories, Storage
from ostatki.adapters.system import SecretPickupCodes, SystemClock, UuidGenerator
from ostatki.config import Settings, get_settings
from ostatki.ports.catalog import BookingLedger, OfferCatalog
from ostatki.services.admission import default_booking_rules
from ostatki.services.auth_service import AuthService
from ostatki.services.booking_service import BookingService
from ostatki.services.cancellation import BakeryWithdrawal, BuyerCancellation
from ostatki.services.catalog import BookingViews, OfferBrowsing, PlaceSearch
from ostatki.services.offer_service import OfferService
from ostatki.services.pickup import IssueByCode


async def get_repositories(request: Request) -> AsyncGenerator[Repositories]:
    storage: Storage = request.app.state.storage
    async with storage.session() as repositories:
        yield repositories
    # UnitOfWork has now committed and returned its connection to the pool.
    if request.app.state.bus is not None:
        await repositories.events.flush(request.app.state.bus)


ScenarioRepositories = Annotated[Repositories, Depends(get_repositories, scope="function")]


def _catalog(repositories: Repositories) -> OfferCatalog:
    if repositories.catalog is None:
        raise RuntimeError("lists of the API are read from PostgreSQL")
    return repositories.catalog


def _ledger(repositories: Repositories) -> BookingLedger:
    if repositories.ledger is None:
        raise RuntimeError("lists of the API are read from PostgreSQL")
    return repositories.ledger


def get_offer_service(repositories: ScenarioRepositories) -> OfferService:
    return OfferService(
        offers=repositories.offers,
        points=repositories.points,
        events=repositories.events,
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
        events=repositories.events,
        rules=default_booking_rules(repositories.bookings),
    )


def get_cancellation(repositories: ScenarioRepositories) -> BuyerCancellation:
    return BuyerCancellation(
        repositories.offers, repositories.bookings, SystemClock(), repositories.events
    )


def get_withdrawal(repositories: ScenarioRepositories) -> BakeryWithdrawal:
    return BakeryWithdrawal(repositories.bookings, SystemClock(), repositories.events)


def get_issue_by_code(repositories: ScenarioRepositories) -> IssueByCode:
    return IssueByCode(repositories.bookings, SystemClock())


def get_offer_browsing(repositories: ScenarioRepositories) -> OfferBrowsing:
    return OfferBrowsing(_catalog(repositories), SystemClock())


def get_booking_views(repositories: ScenarioRepositories) -> BookingViews:
    return BookingViews(_catalog(repositories), _ledger(repositories), SystemClock())


def get_place_search(request: Request) -> PlaceSearch:
    return PlaceSearch(request.app.state.places)


def get_auth_service(
    request: Request,
    repositories: ScenarioRepositories,
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuthService:
    return AuthService(
        accounts=repositories.accounts,
        refresh_tokens=repositories.refresh_tokens,
        passwords=request.app.state.passwords,
        access_tokens=request.app.state.access_tokens,
        clock=SystemClock(),
        ids=UuidGenerator(),
        access_ttl=timedelta(minutes=settings.access_token_ttl_minutes),
        refresh_ttl=timedelta(days=settings.refresh_token_ttl_days),
    )
