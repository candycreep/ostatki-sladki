"""Operations of API v1 over PostgreSQL: the paths of the contract, end to end."""

import uuid
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from ostatki.adapters.http.dependencies import get_offer_browsing
from ostatki.adapters.system import SystemClock
from ostatki.app import create_app
from ostatki.config import Settings
from tests.api_helpers import KOLOSOK, auth, book, new_buyer, offer_body, publish


def test_offer_is_published_found_nearby_and_shown(api: TestClient) -> None:
    """AC-01.1, AC-02.1, AC-02.6: nearest first, with the bakery and the distance."""
    offer = publish(api, bundle_count=6)

    nearby = api.get("/v1/offers", params={"lat": 54.985, "lon": 73.367, "radius_m": 2000})
    card = api.get(f"/v1/offers/{offer['id']}")

    found = [item for item in nearby.json()["items"] if item["offer"]["id"] == offer["id"]]
    assert found and found[0]["distance_m"] < 200
    assert card.json()["bakery"] == {
        "id": KOLOSOK,
        "name": "Колосок",
        "address": "Омск, ул. Ленина, 10",
        "time_zone": "Asia/Omsk",
    }
    assert card.json()["remaining"] == 6


def test_offer_names_the_moment_bookings_close_and_the_api_keeps_it(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC-03.5: the list and the card show the same moment the booking rule enforces."""
    offer = publish(api)

    card = api.get(f"/v1/offers/{offer['id']}").json()
    nearby = api.get("/v1/offers", params={"lat": 54.985, "lon": 73.367, "radius_m": 2000})
    listed = [i["offer"] for i in nearby.json()["items"] if i["offer"]["id"] == offer["id"]]
    closes_at = datetime.fromisoformat(card["booking_closes_at"])
    assert [o["booking_closes_at"] for o in listed] == [card["booking_closes_at"]]
    assert closes_at == datetime.fromisoformat(card["pickup_ends_at"]) - timedelta(minutes=15)
    assert closes_at.utcoffset() == timedelta(hours=6)

    monkeypatch.setattr(SystemClock, "now", lambda _: closes_at - timedelta(seconds=1))
    accepted = book(api, offer["id"], new_buyer(api))
    monkeypatch.setattr(SystemClock, "now", lambda _: closes_at)
    refused = book(api, offer["id"], new_buyer(api))

    assert accepted.status_code == 201, accepted.text
    assert refused.status_code == 409
    assert refused.json()["type"].endswith("bookings-closed")


def test_offer_out_of_radius_and_sold_out_offer_are_not_listed(api: TestClient) -> None:
    """AC-02.2: remaining 0 — not in the list, but the card still opens (AC-02.5)."""
    offer = publish(api, bundle_count=1)
    book(api, offer["id"], new_buyer(api))

    near = api.get("/v1/offers", params={"lat": 54.985, "lon": 73.367, "radius_m": 2000})
    far = api.get("/v1/offers", params={"lat": 55.75, "lon": 37.62, "radius_m": 2000})

    assert offer["id"] not in {i["offer"]["id"] for i in near.json()["items"]}
    assert far.json()["items"] == []
    assert api.get(f"/v1/offers/{offer['id']}").json()["remaining"] == 0


def test_booking_is_created_with_a_code_and_found_at_its_location(api: TestClient) -> None:
    """AC-03.1: 201, Location, the code; the buyer is the owner of the token."""
    offer = publish(api)
    buyer = new_buyer(api)

    created = book(api, offer["id"], buyer, count=2)
    location = api.get(created.headers["Location"], headers=buyer)

    assert created.status_code == 201
    assert len(created.json()["pickup_code"]) == 6
    assert location.json() == created.json()
    listed = api.get("/v1/bookings", headers=buyer).json()["items"][0]
    for item in (created.json(), listed):
        assert item["offer_title"] == offer["title"]
        assert item["bakery_name"] == offer["bakery"]["name"]
        assert item["pickup_address"] == offer["bakery"]["address"]
        assert item["unit_price_kopecks"] == offer["reduced_price_kopecks"]
    assert api.get(f"/v1/offers/{offer['id']}").json()["remaining"] == 2


def test_repeat_with_the_same_key_returns_the_same_booking(api: TestClient) -> None:
    """AC-03.7: 200 and the first booking — not 409, not a second booking."""
    offer = publish(api)
    buyer = new_buyer(api)
    key = {"Idempotency-Key": str(uuid.uuid4())}

    first = book(api, offer["id"], {**buyer, **key})
    again = book(api, offer["id"], {**buyer, **key})
    other_body = book(api, offer["id"], {**buyer, **key}, count=2)
    no_key = book(api, offer["id"], buyer)

    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json()["id"] == first.json()["id"]
    assert other_body.status_code == 422
    assert no_key.status_code == 409
    assert no_key.json()["type"].endswith("/active-booking-exists")
    assert no_key.json()["booking_id"] == first.json()["id"]


def test_repeated_publication_with_a_key_gives_one_offer(api: TestClient) -> None:
    """AC-01.2."""
    headers = {**auth(api, "admin@kolosok.example.com"), "Idempotency-Key": str(uuid.uuid4())}
    body = offer_body()

    first = api.post(f"/v1/bakeries/{KOLOSOK}/offers", json=body, headers=headers)
    again = api.post(f"/v1/bakeries/{KOLOSOK}/offers", json=body, headers=headers)

    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json()["id"] == first.json()["id"]


def test_publication_names_every_broken_field(api: TestClient) -> None:
    """AC-01.5: one answer, every field; debt Д-6 closed."""
    body = {**offer_body(), "reduced_price_kopecks": 40000, "bundle_count": 51, "title": " "}

    response = api.post(
        f"/v1/bakeries/{KOLOSOK}/offers", json=body, headers=auth(api, "admin@kolosok.example.com")
    )

    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")
    fields = {e["field"] for e in response.json()["errors"]}
    assert fields == {"title", "reduced_price_kopecks", "bundle_count"}


def test_last_bundle_answers_sold_out(api: TestClient) -> None:
    """AC-03.2: the type tells the client what happened."""
    offer = publish(api, bundle_count=1)
    book(api, offer["id"], new_buyer(api))

    response = book(api, offer["id"], new_buyer(api))

    assert response.status_code == 409
    assert response.json()["type"].endswith("/bundles-sold-out")


def test_my_bookings_come_in_pages_by_cursor(api: TestClient) -> None:
    buyer = new_buyer(api)
    made = [book(api, publish(api)["id"], buyer).json()["id"] for _ in range(3)]

    first = api.get("/v1/bookings", params={"limit": 2}, headers=buyer).json()
    second = api.get(
        "/v1/bookings", params={"limit": 2, "cursor": first["next_cursor"]}, headers=buyer
    ).json()
    damaged = api.get("/v1/bookings", params={"cursor": "not-a-cursor"}, headers=buyer)

    assert [b["id"] for b in first["items"] + second["items"]] == made[::-1]
    assert second["next_cursor"] is None
    assert damaged.status_code == 422


def test_bakery_day_issue_and_cancellation(api: TestClient) -> None:
    """FR-04…FR-06 together: the day list, a pickup by code in lower case, a cancellation."""
    day = 3
    offer = publish(api, bundle_count=6, day=day)
    first, second = new_buyer(api), new_buyer(api)
    to_issue = book(api, offer["id"], first, count=2).json()
    to_cancel = book(api, offer["id"], second, count=1).json()
    staff = auth(api, "seller@kolosok.example.com")

    cancelled = api.post(f"/v1/bookings/{to_cancel['id']}/cancellation", headers=second)
    repeated = api.post(f"/v1/bookings/{to_cancel['id']}/cancellation", headers=second)
    date = offer["pickup_starts_at"][:10]
    listing = api.get(f"/v1/bakeries/{KOLOSOK}/bookings", params={"date": date}, headers=staff)
    early = api.post(
        f"/v1/bakeries/{KOLOSOK}/pickups",
        json={"pickup_code": to_issue["pickup_code"].lower()},
        headers=staff,
    )

    assert (cancelled.status_code, repeated.status_code) == (201, 200)
    assert repeated.json()["status_changed_at"] == cancelled.json()["status_changed_at"]
    assert listing.json()["to_collect"] == 2
    assert {b["id"]: b["status"] for b in listing.json()["bookings"]} == {
        to_issue["id"]: "created",
        to_cancel["id"]: "cancelled_by_buyer",
    }
    assert api.get(f"/v1/offers/{offer['id']}").json()["remaining"] == 4
    assert early.status_code == 409  # the window opens in three days
    assert early.json()["type"].endswith("/pickup-not-started")


def test_errors_carry_the_request_id_of_the_log(api: TestClient) -> None:
    response = api.get(f"/v1/offers/{uuid.uuid4()}", headers={"X-Request-Id": "req-42"})

    assert response.status_code == 404
    assert response.json()["request_id"] == "req-42"
    assert set(response.json()) >= {"type", "title", "status", "request_id"}


def test_internal_error_has_no_details(database_settings: Settings) -> None:
    """Details go to the log, the client gets the request_id that finds them."""
    app = create_app(settings=database_settings)

    def broken() -> None:
        raise RuntimeError('relation "offers" does not exist: SELECT * FROM offers')

    app.dependency_overrides[get_offer_browsing] = broken
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get(f"/v1/offers/{uuid.uuid4()}", headers={"X-Request-Id": "req-500"})

    assert response.status_code == 500
    assert response.headers["content-type"].startswith("application/problem+json")
    assert set(response.json()) <= {"type", "title", "status", "detail", "instance", "request_id"}
    assert "SELECT" not in response.text and "offers" not in response.text.replace("/v1/offers", "")
    assert response.json()["request_id"] == "req-500"


def test_every_answer_carries_the_security_headers(api: TestClient) -> None:
    response = api.get("/v1/offers", params={"lat": 54.98, "lon": 73.37})

    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Cache-Control"] == "no-store"


def test_cross_origin_is_allowed_only_for_listed_origins(database_settings: Settings) -> None:
    settings = database_settings.model_copy(
        update={"cors_allowed_origins": ["http://localhost:5173"]}
    )
    with TestClient(create_app(settings=settings)) as client:
        allowed = client.options(
            "/v1/bookings",
            headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"},
        )
        other = client.options(
            "/v1/bookings",
            headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"},
        )

    assert allowed.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "access-control-allow-origin" not in other.headers


def test_current_account_names_the_bakery_of_the_staff(api: TestClient) -> None:
    response = api.get("/v1/accounts/current", headers=auth(api, "seller@kolosok.example.com"))

    assert response.json()["role"] == "seller"
    assert response.json()["bakery"]["id"] == KOLOSOK


def test_integer_written_with_a_fraction_is_an_integer(api: TestClient) -> None:
    """Found by schemathesis: 1.0 is an integer in JSON Schema; "1" and true are not."""
    offer = publish(api)
    buyer = new_buyer(api)

    as_float = api.post(
        "/v1/bookings", json={"offer_id": offer["id"], "bundle_count": 1.0}, headers=buyer
    )
    as_string = api.post(
        "/v1/bookings", json={"offer_id": offer["id"], "bundle_count": "1"}, headers=buyer
    )

    assert as_float.status_code == 201
    assert as_string.status_code == 422


def test_body_that_is_not_json_is_a_validation_error(api: TestClient) -> None:
    """Found by schemathesis: the framework answered 400; the contract promises 422."""
    response = api.post(
        "/v1/auth/tokens", content=b"\xff\xfe", headers={"Content-Type": "application/json"}
    )

    assert response.status_code == 422
    assert response.json()["errors"][0]["field"] == "body"
