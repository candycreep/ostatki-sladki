"""Authentication and authorisation over HTTP: the most commonly broken part of an API."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from ostatki.adapters.security.tokens import JwtAccessTokens
from ostatki.domain.access.model import AccountId, Requester, Role
from tests.api_helpers import (
    KHLEBNITSA,
    KOLOSOK,
    PASSWORDS,
    auth,
    book,
    new_buyer,
    offer_body,
    publish,
    tokens,
)
from tests.conftest import TEST_JWT_SECRET


def test_request_without_token_is_rejected(api: TestClient) -> None:
    response = api.get("/v1/bookings")

    assert response.status_code == 401
    assert response.json()["type"].endswith("/unauthorized")
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_expired_token_is_rejected_as_expired(api: TestClient) -> None:
    """The client refreshes on token-expired and signs in again on unauthorized."""
    old = JwtAccessTokens(TEST_JWT_SECRET, timedelta(minutes=15)).issue(
        Requester(AccountId("a0000000-0000-4000-8000-000000000001"), Role.BUYER, None, "s"),
        datetime.now(UTC) - timedelta(minutes=16),
    )

    response = api.get("/v1/bookings", headers={"Authorization": f"Bearer {old}"})

    assert response.status_code == 401
    assert response.json()["type"].endswith("/token-expired")


def test_token_signed_with_another_secret_is_rejected(api: TestClient) -> None:
    forged = JwtAccessTokens("another-secret-another-secret-0123456789", timedelta(minutes=15))
    token = forged.issue(
        Requester(AccountId("a0000000-0000-4000-8000-000000000001"), Role.ADMIN, KOLOSOK, "s"),
        datetime.now(UTC),
    )

    response = api.get(
        f"/v1/bakeries/{KOLOSOK}/bookings", headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 401


def test_refresh_token_is_not_accepted_as_access_token(api: TestClient) -> None:
    pair = tokens(api, "buyer1@example.com")

    response = api.get("/v1/bookings", headers={"Authorization": f"Bearer {pair['refresh_token']}"})

    assert response.status_code == 401


def test_wrong_password_and_unknown_email_get_the_same_answer(api: TestClient) -> None:
    wrong = api.post(
        "/v1/auth/tokens", json={"email": "buyer1@example.com", "password": "not-the-password"}
    )
    unknown = api.post(
        "/v1/auth/tokens", json={"email": "nobody@example.com", "password": "not-the-password"}
    )

    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["type"] == unknown.json()["type"]
    assert wrong.json()["title"] == unknown.json()["title"] == "Неверные данные для входа"


def test_rate_limit_on_signing_in(api: TestClient) -> None:
    bad = {"email": "buyer1@example.com", "password": "guess-guess"}
    for _ in range(5):
        api.post("/v1/auth/tokens", json=bad)

    response = api.post("/v1/auth/tokens", json=bad)

    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) >= 1


def test_refresh_token_works_once(api: TestClient) -> None:
    pair = tokens(api, "buyer1@example.com")

    first = api.post("/v1/auth/tokens/refresh", json={"refresh_token": pair["refresh_token"]})
    again = api.post("/v1/auth/tokens/refresh", json={"refresh_token": pair["refresh_token"]})

    assert first.status_code == 200
    assert first.json()["refresh_token"] != pair["refresh_token"]
    assert again.status_code == 401


def test_sign_out_revokes_the_refresh_token(api: TestClient) -> None:
    pair = tokens(api, "buyer2@example.com")
    headers = {"Authorization": f"Bearer {pair['access_token']}"}

    assert api.delete("/v1/auth/tokens/current", headers=headers).status_code == 204
    assert api.delete("/v1/auth/tokens/current", headers=headers).status_code == 204
    response = api.post("/v1/auth/tokens/refresh", json={"refresh_token": pair["refresh_token"]})

    assert response.status_code == 401


@pytest.mark.asyncio(loop_scope="session")
async def test_disabled_account_cannot_refresh(api: TestClient, pool: object) -> None:
    """NFR-02: a disabled staff member loses access when the access token expires."""
    email = "seller@kolosok.example.com"
    pair = tokens(api, email)
    await pool.execute("UPDATE accounts SET disabled_at = now() WHERE email = $1", email)  # type: ignore[attr-defined]
    try:
        response = api.post(
            "/v1/auth/tokens/refresh", json={"refresh_token": pair["refresh_token"]}
        )
        sign_in = api.post("/v1/auth/tokens", json={"email": email, "password": PASSWORDS[email]})
    finally:
        await pool.execute("UPDATE accounts SET disabled_at = NULL WHERE email = $1", email)  # type: ignore[attr-defined]

    assert response.status_code == 401
    assert sign_in.status_code == 401


def test_other_buyers_booking_is_reported_as_absent(api: TestClient) -> None:
    """404, not 403: the answer must not confirm that the booking exists."""
    offer = publish(api)
    booking = book(api, offer["id"], auth(api, "buyer1@example.com")).json()

    seen = api.get(f"/v1/bookings/{booking['id']}", headers=auth(api, "buyer2@example.com"))
    cancelled = api.post(
        f"/v1/bookings/{booking['id']}/cancellation", headers=auth(api, "buyer2@example.com")
    )

    assert seen.status_code == 404
    assert cancelled.status_code == 404


def test_seller_cannot_publish(api: TestClient) -> None:
    """Identity is known, the role is not enough: 403, not 401 and not 404."""
    response = api.post(
        f"/v1/bakeries/{KOLOSOK}/offers",
        json=offer_body(),
        headers=auth(api, "seller@kolosok.example.com"),
    )

    assert response.status_code == 403


def test_staff_of_another_bakery_sees_no_bakery(api: TestClient) -> None:
    """AC-01.6, AC-04.6: the same answer as for a bakery that does not exist."""
    headers = auth(api, "admin@hlebnitsa.example.com")

    publish_ = api.post(f"/v1/bakeries/{KOLOSOK}/offers", json=offer_body(), headers=headers)
    day = api.get(f"/v1/bakeries/{KOLOSOK}/bookings", headers=headers)
    own = api.get(f"/v1/bakeries/{KHLEBNITSA}/bookings", headers=headers)

    assert publish_.status_code == day.status_code == 404
    assert own.status_code == 200


def test_buyer_cannot_open_the_cabinet_and_staff_cannot_book(api: TestClient) -> None:
    offer = publish(api)

    cabinet = api.get(f"/v1/bakeries/{KOLOSOK}/bookings", headers=auth(api, "buyer1@example.com"))
    booking = book(api, offer["id"], auth(api, "seller@kolosok.example.com"))

    assert cabinet.status_code == booking.status_code == 403


@pytest.mark.parametrize(
    "extra",
    [{"buyer_id": "a0000000-0000-4000-8000-000000000002"}, {"role": "admin"}],
    ids=["owner", "role"],
)
def test_owner_and_role_in_the_body_are_rejected(api: TestClient, extra: dict[str, str]) -> None:
    """Mass assignment: the owner and the role come from the token, never from the body."""
    offer = publish(api)

    response = api.post(
        "/v1/bookings",
        json={"offer_id": offer["id"], "bundle_count": 1, **extra},
        headers=auth(api, "buyer1@example.com"),
    )

    assert response.status_code == 422
    assert response.json()["errors"][0]["field"] in extra


def test_new_buyer_can_book(api: TestClient) -> None:
    offer = publish(api)

    assert book(api, offer["id"], new_buyer(api)).status_code == 201


def test_pickup_attempts_are_limited(api: TestClient) -> None:
    headers = auth(api, "seller@kolosok.example.com")
    path = f"/v1/bakeries/{KOLOSOK}/pickups"
    for _ in range(10):
        assert api.post(path, json={"pickup_code": "AAAAAA"}, headers=headers).status_code == 404
    response = api.post(path, json={"pickup_code": "AAAAAA"}, headers=headers)
    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) > 0


def test_registration_attempts_are_limited(api: TestClient) -> None:
    body = {"email": "buyer1@example.com", "password": "long-enough-password"}
    for _ in range(5):
        assert api.post("/v1/accounts", json=body).status_code == 409
    assert api.post("/v1/accounts", json=body).status_code == 429
