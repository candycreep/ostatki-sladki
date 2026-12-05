"""The system as it is started from compose.yaml: image, migrations, seeds, network.

Checks only what the levels below cannot: the parts put together — the image with its
settings, the schema applied by the `migrate` service, two requests through real
connections at once. Rules and status codes are checked below (docs/testing/strategy.md).

    docker compose up -d --build --wait
    for f in seeds/*.sql; do docker compose exec -T db psql -q -U ostatki -d ostatki < "$f"; done
    E2E_BASE_URL=http://localhost:8080 uv run pytest tests/e2e
"""

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import httpx
import pytest

from tests.api_helpers import KOLOSOK, OMSK, PASSWORDS

BASE_URL = os.environ.get("E2E_BASE_URL", "")

pytestmark = pytest.mark.skipif(not BASE_URL, reason="E2E_BASE_URL: the system is not started")


def _client() -> httpx.Client:
    return httpx.Client(base_url=BASE_URL, timeout=10)


def _auth(client: httpx.Client, email: str) -> dict[str, str]:
    response = client.post("/v1/auth/tokens", json={"email": email, "password": PASSWORDS[email]})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture(scope="module")
def sessions() -> dict[str, dict[str, str]]:
    """Sign in once per account, as a client does during a session."""
    with _client() as client:
        return {
            email: _auth(client, email)
            for email in (
                "admin@kolosok.example.com",
                "buyer1@example.com",
                "buyer2@example.com",
                "seller@kolosok.example.com",
            )
        }


def _publish(client: httpx.Client, bundle_count: int, headers: dict[str, str]) -> dict[str, object]:
    start = (datetime.now(OMSK) + timedelta(days=1)).replace(
        hour=19, minute=0, second=0, microsecond=0
    )
    response = client.post(
        f"/v1/bakeries/{KOLOSOK}/offers",
        json={
            "title": "Набор выпечки",
            "contents": "хлеб, булочки",
            "regular_price_kopecks": 36000,
            "reduced_price_kopecks": 15000,
            "bundle_count": bundle_count,
            "pickup_starts_at": start.isoformat(),
            "pickup_ends_at": (start + timedelta(minutes=90)).isoformat(),
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    offer: dict[str, object] = response.json()
    return offer


def test_service_is_up_protected_and_reports_its_version() -> None:
    expected = os.environ.get("E2E_EXPECTED_VERSION")
    with _client() as client:
        health = client.get("/health")
        version = client.get("/version")
        anonymous = client.get("/v1/bookings")

    assert health.json() == {"status": "ok"}
    assert expected is None or version.json()["version"] == expected
    assert anonymous.status_code == 401
    assert anonymous.headers["X-Content-Type-Options"] == "nosniff"


def test_buyer_books_and_the_bakery_sees_the_booking(sessions: dict[str, dict[str, str]]) -> None:
    """The main path through every part: publish, find nearby, book, the day of the bakery."""
    with _client() as client:
        offer = _publish(client, 3, sessions["admin@kolosok.example.com"])
        nearby = client.get("/v1/offers", params={"lat": 54.985, "lon": 73.367, "radius_m": 2000})
        booked = client.post(
            "/v1/bookings",
            json={"offer_id": offer["id"], "bundle_count": 2},
            headers=sessions["buyer1@example.com"],
        )
        day = client.get(
            f"/v1/bakeries/{KOLOSOK}/bookings",
            params={"date": str(offer["pickup_starts_at"])[:10]},
            headers=sessions["seller@kolosok.example.com"],
        )

    assert offer["id"] in {item["offer"]["id"] for item in nearby.json()["items"]}
    assert booked.status_code == 201, booked.text
    assert booked.json()["id"] in {b["id"] for b in day.json()["bookings"]}
    assert day.json()["to_collect"] >= 2


def test_two_bookings_of_the_last_bundle_at_once_give_201_and_409(
    sessions: dict[str, dict[str, str]],
) -> None:
    """NFR-04 through the network, two connections, the pool of the started service."""
    with _client() as client:
        offer = _publish(client, 1, sessions["admin@kolosok.example.com"])
        buyers = [sessions["buyer1@example.com"], sessions["buyer2@example.com"]]

    def book(headers: dict[str, str]) -> int:
        with _client() as own:
            response = own.post(
                "/v1/bookings", json={"offer_id": offer["id"], "bundle_count": 1}, headers=headers
            )
        return response.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = sorted(pool.map(book, buyers))

    assert codes == [201, 409]
