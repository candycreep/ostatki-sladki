"""HTTP answers that depend on time: written after the clock became a seam.

The composition root is the enabling point: the test replaces the service
factory with one that gets a fixed clock. Before refactoring the handler
read the system clock, and «bookings closed» could not be reached over HTTP.
"""

from collections.abc import Iterator
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import Request
from fastapi.testclient import TestClient

from ostatki.adapters.http.dependencies import Storage, get_booking_service
from ostatki.adapters.logging_events import LoggingBookingEvents
from ostatki.adapters.system import SecretPickupCodes, UuidGenerator
from ostatki.app import create_app
from ostatki.config import Settings
from ostatki.domain.booking.errors import DomainError
from ostatki.services.admission import default_booking_rules
from ostatki.services.booking_service import BookingService
from tests.doubles import FixedClock, RejectingRule

OMSK = timezone(timedelta(hours=6))
OFFER = {
    "title": "Набор выпечки",
    "contents": "хлеб",
    "regular_price_kopecks": 36000,
    "reduced_price_kopecks": 15000,
    "bundle_count": 4,
    "pickup_starts_at": "2030-10-14T19:00:00+06:00",
    "pickup_ends_at": "2030-10-14T20:30:00+06:00",
}


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(datetime(2030, 10, 14, 18, 0, tzinfo=OMSK))


@pytest.fixture
def timed_client(settings: Settings, clock: FixedClock) -> Iterator[TestClient]:
    app = create_app(settings=settings)

    def service_with_fixed_clock(request: Request) -> BookingService:
        storage: Storage = request.app.state.storage
        return BookingService(
            offers=storage.offers,
            bookings=storage.bookings,
            clock=clock,
            ids=UuidGenerator(),
            codes=SecretPickupCodes(),
            events=LoggingBookingEvents(),
            rules=default_booking_rules(storage.bookings),
        )

    app.dependency_overrides[get_booking_service] = service_with_fixed_clock
    with TestClient(app) as client:
        yield client


@pytest.mark.parametrize(
    ("moment", "status"),
    [((20, 14, 59), 201), ((20, 15, 0), 409)],
    ids=["20:14:59", "20:15:00"],
)
def test_bookings_close_15_minutes_before_the_end(
    timed_client: TestClient, clock: FixedClock, moment: tuple[int, int, int], status: int
) -> None:
    """AC-03.5 over HTTP."""
    offer = timed_client.post("/bakeries/kolosok/offers", json=OFFER).json()
    hour, minute, second = moment
    clock.moment = clock.moment.replace(hour=hour, minute=minute, second=second)

    response = timed_client.post(
        "/bookings", json={"offer_id": offer["id"], "buyer_id": "buyer-1", "bundle_count": 1}
    )

    assert response.status_code == status
    if status == 409:
        assert response.json()["detail"]["message"] == (
            "Приём броней закрыт: до конца выдачи меньше 15 минут"
        )


def test_domain_error_without_http_mapping_is_not_hidden(settings: Settings) -> None:
    """A new rejection nobody mapped to a status code surfaces as 500, not as a wrong 4xx."""

    class Unmapped(DomainError):
        pass

    app = create_app(settings=settings)

    def rejecting_service(request: Request) -> BookingService:
        storage: Storage = request.app.state.storage
        return BookingService(
            offers=storage.offers,
            bookings=storage.bookings,
            clock=FixedClock(datetime(2030, 10, 14, 18, 0, tzinfo=OMSK)),
            ids=UuidGenerator(),
            codes=SecretPickupCodes(),
            events=LoggingBookingEvents(),
            rules=[RejectingRule(Unmapped("not mapped"))],
        )

    app.dependency_overrides[get_booking_service] = rejecting_service
    with TestClient(app, raise_server_exceptions=False) as client:
        offer = client.post("/bakeries/kolosok/offers", json=OFFER).json()
        response = client.post(
            "/bookings", json={"offer_id": offer["id"], "buyer_id": "b", "bundle_count": 1}
        )

    assert response.status_code == 500


@pytest.mark.parametrize("body", [[], "text"], ids=["array", "string"])
def test_body_that_is_not_an_object_is_rejected(client: TestClient, body: object) -> None:
    response = client.post("/bookings", json=body)

    assert response.status_code == 422
