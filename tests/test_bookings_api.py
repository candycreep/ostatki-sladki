"""Behaviour of the offer and booking scenarios over HTTP, recorded before refactoring.

These tests use only the public API: they must stay unchanged while the
code behind the endpoints is restructured.
"""

import re
from typing import Any

import pytest
from fastapi.testclient import TestClient

OFFER: dict[str, Any] = {
    "title": "Набор выпечки",
    "contents": "2 булочки с корицей, круассан, хлеб",
    "regular_price_kopecks": 36000,
    "reduced_price_kopecks": 15000,
    "bundle_count": 4,
    "pickup_starts_at": "2030-10-14T19:00:00+06:00",
    "pickup_ends_at": "2030-10-14T20:30:00+06:00",
}
PICKUP_CODE = re.compile(r"^[ABCDEFGHJKMNPQRSTUVWXYZ23456789]{6}$")


def _publish(client: TestClient, bakery: str = "kolosok", **changes: Any) -> dict[str, Any]:
    response = client.post(f"/bakeries/{bakery}/offers", json={**OFFER, **changes})
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def _book(client: TestClient, offer_id: str, buyer: str = "buyer-1", count: Any = 2) -> Any:
    return client.post(
        "/bookings", json={"offer_id": offer_id, "buyer_id": buyer, "bundle_count": count}
    )


# --- FR-01: publication -------------------------------------------------------


def test_published_offer_has_remaining_equal_to_count(client: TestClient) -> None:
    """AC-01.1"""
    offer = _publish(client)

    assert offer["remaining"] == 4
    assert offer["bundle_count"] == 4
    assert offer["bakery_id"] == "kolosok"
    assert client.get(f"/offers/{offer['id']}").json()["remaining"] == 4


@pytest.mark.parametrize(
    ("ends_at", "created"),
    [
        ("2030-10-14T19:15:00+06:00", True),
        ("2030-10-14T19:14:00+06:00", False),
        ("2030-10-14T23:00:00+06:00", True),
        ("2030-10-14T23:01:00+06:00", False),
    ],
    ids=["15-min", "14-min", "4-hours", "4-hours-1-min"],
)
def test_pickup_window_length_is_limited(client: TestClient, ends_at: str, created: bool) -> None:
    """AC-01.3: from 15 minutes to 4 hours, both ends included."""
    response = client.post("/bakeries/kolosok/offers", json={**OFFER, "pickup_ends_at": ends_at})

    assert response.status_code == (201 if created else 422)
    if not created:
        assert "pickup_window" in response.text


@pytest.mark.parametrize(
    ("starts_at", "ends_at", "created"),
    [
        ("2030-10-14T21:00:00+06:00", "2030-10-14T23:59:00+06:00", True),
        ("2030-10-14T22:00:00+06:00", "2030-10-15T00:30:00+06:00", False),
    ],
    ids=["ends-23-59", "ends-next-day"],
)
def test_pickup_window_stays_within_one_day(
    client: TestClient, starts_at: str, ends_at: str, created: bool
) -> None:
    """AC-01.4: local day of the pickup point."""
    response = client.post(
        "/bakeries/kolosok/offers",
        json={**OFFER, "pickup_starts_at": starts_at, "pickup_ends_at": ends_at},
    )

    assert response.status_code == (201 if created else 422)


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        (
            {
                "pickup_ends_at": "2020-10-14T20:30:00+06:00",
                "pickup_starts_at": "2020-10-14T19:00:00+06:00",
            },
            "pickup_window",
        ),
        ({"reduced_price_kopecks": 36000}, "reduced_price_kopecks"),
        ({"reduced_price_kopecks": 0}, "reduced_price_kopecks"),
        ({"bundle_count": 0}, "bundle_count"),
        ({"bundle_count": 51}, "bundle_count"),
        ({"title": "  "}, "title"),
        ({"contents": ""}, "contents"),
        ({"bundle_count": "6"}, "bundle_count"),
        ({"pickup_starts_at": "2030-10-14T19:00:00"}, "pickup_window"),
        ({"pickup_starts_at": "вечером"}, "pickup_window"),
    ],
    ids=[
        "window-ended",
        "reduced-not-below-regular",
        "zero-price",
        "zero-bundles",
        "more-than-50",
        "blank-title",
        "empty-contents",
        "count-not-a-number",
        "no-time-zone",
        "not-a-time",
    ],
)
def test_invalid_offer_is_rejected_and_names_the_field(
    client: TestClient, changes: dict[str, Any], field: str
) -> None:
    """AC-01.5"""
    response = client.post("/bakeries/kolosok/offers", json={**OFFER, **changes})

    assert response.status_code == 422
    assert field in response.text


def test_unknown_offer_is_not_found(client: TestClient) -> None:
    assert client.get("/offers/no-such-offer").status_code == 404


# --- FR-03: booking -------------------------------------------------------------


def test_booking_is_created_and_remaining_decreases(client: TestClient) -> None:
    """AC-03.1"""
    offer = _publish(client)

    response = _book(client, offer["id"], count=2)

    assert response.status_code == 201
    booking = response.json()
    assert booking["status"] == "created"
    assert booking["bundle_count"] == 2
    assert booking["offer_id"] == offer["id"]
    assert booking["id"]
    assert booking["pickup_starts_at"] == offer["pickup_starts_at"]
    assert booking["pickup_ends_at"] == offer["pickup_ends_at"]
    assert client.get(f"/offers/{offer['id']}").json()["remaining"] == 2


def test_pickup_code_is_six_unambiguous_characters(client: TestClient) -> None:
    """NFR-03: no 0, O, 1, I, L."""
    offer = _publish(client, bundle_count=50)

    codes = [_book(client, offer["id"], buyer=f"b-{n}", count=1).json() for n in range(20)]

    assert all(PICKUP_CODE.match(booking["pickup_code"]) for booking in codes)


def test_pickup_codes_differ_within_a_bakery(client: TestClient) -> None:
    offer = _publish(client, bundle_count=50)

    codes = {
        _book(client, offer["id"], buyer=f"b-{n}", count=1).json()["pickup_code"] for n in range(20)
    }

    assert len(codes) == 20


def test_last_bundle_cannot_be_booked_twice(client: TestClient) -> None:
    """AC-03.2 (sequential form; the concurrent race is lab 4A)."""
    offer = _publish(client, bundle_count=1)
    _book(client, offer["id"], buyer="first", count=1)

    response = _book(client, offer["id"], buyer="second", count=1)

    assert response.status_code == 409
    assert response.json()["detail"]["message"] == "Наборы закончились"
    assert client.get(f"/offers/{offer['id']}").json()["remaining"] == 0


def test_booking_more_than_remaining_names_the_available_count(client: TestClient) -> None:
    """AC-03.3"""
    offer = _publish(client, bundle_count=2)

    response = _book(client, offer["id"], count=3)

    assert response.status_code == 409
    assert response.json()["detail"]["available"] == 2
    assert client.get(f"/offers/{offer['id']}").json()["remaining"] == 2


@pytest.mark.parametrize(("count", "status"), [(3, 201), (4, 422)], ids=["three", "four"])
def test_at_most_three_bundles_per_booking(client: TestClient, count: int, status: int) -> None:
    """AC-03.4"""
    offer = _publish(client, bundle_count=10)

    response = _book(client, offer["id"], count=count)

    assert response.status_code == status
    if status == 422:
        assert "Не больше 3 наборов в одной брони" in response.text


def test_second_active_booking_on_the_same_offer_is_rejected(client: TestClient) -> None:
    """AC-03.6: the answer points at the existing booking."""
    offer = _publish(client, bundle_count=10)
    first = _book(client, offer["id"], count=1).json()

    response = _book(client, offer["id"], count=1)

    assert response.status_code == 409
    assert response.json()["detail"]["booking_id"] == first["id"]
    assert client.get(f"/offers/{offer['id']}").json()["remaining"] == 9


def test_other_buyer_can_book_the_same_offer(client: TestClient) -> None:
    offer = _publish(client, bundle_count=10)
    _book(client, offer["id"], buyer="first", count=1)

    response = _book(client, offer["id"], buyer="second", count=1)

    assert response.status_code == 201


@pytest.mark.parametrize(
    "count",
    [0, -1, 1.5, "2", None, True],
    ids=["zero", "negative", "fraction", "string", "missing", "bool"],
)
def test_invalid_bundle_count_is_rejected_and_names_the_field(
    client: TestClient, count: Any
) -> None:
    """AC-03.8"""
    offer = _publish(client)

    response = _book(client, offer["id"], count=count)

    assert response.status_code == 422
    assert "bundle_count" in response.text
    assert client.get(f"/offers/{offer['id']}").json()["remaining"] == 4


@pytest.mark.parametrize("field", ["offer_id", "buyer_id"])
def test_missing_identifier_is_rejected(client: TestClient, field: str) -> None:
    offer = _publish(client)
    body = {"offer_id": offer["id"], "buyer_id": "buyer-1", "bundle_count": 1}
    del body[field]

    response = client.post("/bookings", json=body)

    assert response.status_code == 422
    assert field in response.text


def test_booking_an_unknown_offer_is_not_found(client: TestClient) -> None:
    assert _book(client, "no-such-offer").status_code == 404
