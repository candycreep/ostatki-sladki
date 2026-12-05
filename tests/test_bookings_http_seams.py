"""HTTP answers that depend on time or on chance: written after they became seams.

The composition root is the enabling point: the test replaces both scenario
factories with ones that get a fixed clock (and, where needed, scripted codes
or rules). Before refactoring the handler read the system clock, and «bookings
closed» could not be reached over HTTP. No test here reads the real date.
"""

from collections.abc import Iterator, Sequence
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ostatki.adapters.http.dependencies import (
    ScenarioRepositories,
    get_booking_service,
    get_offer_service,
)
from ostatki.adapters.logging_events import LoggingBookingEvents
from ostatki.adapters.system import SecretPickupCodes, UuidGenerator
from ostatki.app import create_app
from ostatki.config import Settings
from ostatki.domain.booking.errors import DomainError
from ostatki.ports.pickup_codes import PickupCodeGenerator
from ostatki.services.admission import BookingRule, default_booking_rules
from ostatki.services.booking_service import BookingService
from ostatki.services.offer_service import OfferService
from tests.doubles import FixedClock, RejectingRule, ScriptedPickupCodes, memory_storage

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


def _client(
    settings: Settings,
    clock: FixedClock,
    *,
    codes: PickupCodeGenerator | None = None,
    rules: Sequence[BookingRule] | None = None,
    raise_server_exceptions: bool = True,
) -> TestClient:
    """The application with both scenarios built on the given clock."""
    app = create_app(settings=settings, storage=memory_storage())

    def offer_service(repositories: ScenarioRepositories) -> OfferService:
        return OfferService(
            offers=repositories.offers, points=repositories.points, clock=clock, ids=UuidGenerator()
        )

    def booking_service(repositories: ScenarioRepositories) -> BookingService:
        return BookingService(
            offers=repositories.offers,
            bookings=repositories.bookings,
            clock=clock,
            ids=UuidGenerator(),
            codes=codes or SecretPickupCodes(),
            events=LoggingBookingEvents(),
            rules=default_booking_rules(repositories.bookings) if rules is None else rules,
        )

    app.dependency_overrides[get_offer_service] = offer_service
    app.dependency_overrides[get_booking_service] = booking_service
    return TestClient(app, raise_server_exceptions=raise_server_exceptions)


def _book(client: TestClient, offer_id: str, buyer: str = "buyer-1") -> Any:
    return client.post(
        "/bookings", json={"offer_id": offer_id, "buyer_id": buyer, "bundle_count": 1}
    )


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(datetime(2030, 10, 14, 18, 0, tzinfo=OMSK))


@pytest.fixture
def timed_client(settings: Settings, clock: FixedClock) -> Iterator[TestClient]:
    with _client(settings, clock) as client:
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

    response = _book(timed_client, offer["id"])

    assert response.status_code == status
    if status == 409:
        assert response.json()["detail"]["message"] == (
            "Приём броней закрыт: до конца выдачи меньше 15 минут"
        )


def test_offer_published_in_the_past_by_the_clock_is_rejected(
    settings: Settings, clock: FixedClock
) -> None:
    """AC-01.5 «окно уже закончилось» — by the scenario's clock, not by today's date."""
    clock.moment = datetime(2030, 10, 14, 20, 30, tzinfo=OMSK)  # the window's end

    with _client(settings, clock) as client:
        response = client.post("/bakeries/kolosok/offers", json=OFFER)

    assert response.status_code == 422
    assert response.json()["detail"] == {
        "field": "pickup_window",
        "message": "Окно уже закончилось",
    }


def test_no_free_pickup_code_is_503_not_a_hang(settings: Settings, clock: FixedClock) -> None:
    """NFR-03: every draw returns the code the first booking already holds."""
    codes = ScriptedPickupCodes(["ABC234"] * 20)

    with _client(settings, clock, codes=codes) as client:
        offer = client.post("/bakeries/kolosok/offers", json=OFFER).json()
        first = _book(client, offer["id"], buyer="buyer-1")
        second = _book(client, offer["id"], buyer="buyer-2")
        remaining = client.get(f"/offers/{offer['id']}").json()["remaining"]

    assert first.status_code == 201
    assert second.status_code == 503
    assert second.json()["detail"]["message"] == "Не удалось выдать код выдачи, повторите"
    assert remaining == 3  # the rejected booking took nothing


def test_domain_error_without_http_mapping_is_not_hidden(
    settings: Settings, clock: FixedClock
) -> None:
    """A new rejection nobody mapped to a status code surfaces as 500, not as a wrong 4xx."""

    class Unmapped(DomainError):
        pass

    rules = [RejectingRule(Unmapped("not mapped"))]
    with _client(settings, clock, rules=rules, raise_server_exceptions=False) as client:
        offer = client.post("/bakeries/kolosok/offers", json=OFFER).json()
        response = _book(client, offer["id"])

    assert response.status_code == 500


@pytest.mark.parametrize("body", [[], "text"], ids=["array", "string"])
def test_body_that_is_not_an_object_is_rejected(client: TestClient, body: object) -> None:
    response = client.post("/bookings", json=body)

    assert response.status_code == 422
