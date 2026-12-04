"""Steps the API tests repeat: sign in, publish, book. Each takes the client."""

import itertools
import uuid
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

KOLOSOK = "b0000000-0000-4000-8000-000000000001"
KHLEBNITSA = "b0000000-0000-4000-8000-000000000002"
PASSWORDS = {
    "buyer1@example.com": "buyer1-dev-password",
    "buyer2@example.com": "buyer2-dev-password",
    "admin@kolosok.example.com": "kolosok-admin-dev-password",
    "seller@kolosok.example.com": "kolosok-seller-dev-password",
    "admin@hlebnitsa.example.com": "hlebnitsa-admin-dev-password",
}
OMSK = ZoneInfo("Asia/Omsk")
_days = itertools.count(30)  # every test publishes on a day of its own: lists do not mix


def tokens(client: TestClient, email: str) -> dict[str, Any]:
    response = client.post("/v1/auth/tokens", json={"email": email, "password": PASSWORDS[email]})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def auth(client: TestClient, email: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens(client, email)['access_token']}"}


def new_buyer(client: TestClient) -> dict[str, str]:
    email = f"buyer-{uuid.uuid4().hex[:12]}@example.com"
    password = "a-long-enough-password"
    assert (
        client.post("/v1/accounts", json={"email": email, "password": password}).status_code == 201
    )
    response = client.post("/v1/auth/tokens", json={"email": email, "password": password})
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def offer_body(bundle_count: int = 4, day: int | None = None) -> dict[str, Any]:
    start = (datetime.now(OMSK) + timedelta(days=day or next(_days))).replace(
        hour=19, minute=0, second=0, microsecond=0
    )
    return {
        "title": "Набор выпечки",
        "contents": "2 булочки с корицей, круассан, хлеб",
        "regular_price_kopecks": 36000,
        "reduced_price_kopecks": 15000,
        "bundle_count": bundle_count,
        "pickup_starts_at": start.isoformat(),
        "pickup_ends_at": (start + timedelta(minutes=90)).isoformat(),
    }


def publish(client: TestClient, bundle_count: int = 4, day: int | None = None) -> dict[str, Any]:
    response = client.post(
        f"/v1/bakeries/{KOLOSOK}/offers",
        json=offer_body(bundle_count, day),
        headers=auth(client, "admin@kolosok.example.com"),
    )
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def book(
    client: TestClient, offer_id: str, headers: dict[str, str], count: int = 1, **extra: Any
) -> Any:
    return client.post(
        "/v1/bookings", json={"offer_id": offer_id, "bundle_count": count}, headers=headers, **extra
    )
