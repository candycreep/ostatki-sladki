"""The service as deployed: HTTP in front, PostgreSQL behind, the pool made at start-up."""

import json
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from ostatki.app import create_app
from ostatki.config import Settings
from tests.doubles import OMSK_ZONE

KOLOSOK = "b0000000-0000-4000-8000-000000000001"
BUYER = "a0000000-0000-4000-8000-000000000001"


@pytest.fixture
def database_settings(settings: Settings, migrated_database_url: str, pool: object) -> Settings:
    """`pool` loads the seeds: the bakery and the buyer of these tests exist."""
    return settings.model_copy(update={"database_url": migrated_database_url, "log_level": "info"})


def _offer_body() -> dict[str, object]:
    from datetime import datetime

    start = datetime(2030, 10, 14, 19, 0, tzinfo=OMSK_ZONE)
    return {
        "title": "Набор выпечки",
        "contents": "2 булочки с корицей, круассан, хлеб",
        "regular_price_kopecks": 36000,
        "reduced_price_kopecks": 15000,
        "bundle_count": 2,
        "pickup_starts_at": start.isoformat(),
        "pickup_ends_at": (start + timedelta(minutes=90)).isoformat(),
    }


def test_booking_made_by_one_process_is_there_for_the_next(
    database_settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """NFR-06: a restart does not lose bookings; the pool opens at start, closes at stop."""
    with TestClient(create_app(settings=database_settings)) as client:
        offer = client.post(f"/bakeries/{KOLOSOK}/offers", json=_offer_body()).json()
        booked = client.post(
            "/bookings", json={"offer_id": offer["id"], "buyer_id": BUYER, "bundle_count": 2}
        )
    assert booked.status_code == 201, booked.text

    with TestClient(create_app(settings=database_settings)) as restarted:
        again = restarted.get(f"/offers/{offer['id']}")

    assert again.status_code == 200
    assert again.json()["remaining"] == 0
    assert again.json()["pickup_starts_at"] == "2030-10-14T19:00:00+06:00"  # the point's zone
    events = [json.loads(line)["event"] for line in capsys.readouterr().out.splitlines()]
    assert events.count("database_pool_created") == 2
    assert events.count("database_pool_closed") == 2


def test_unknown_bakery_and_unknown_buyer_are_named(database_settings: Settings) -> None:
    """Debt Д-5: the bakery is checked now; the buyer is checked until sign-in (Д-4)."""
    with TestClient(create_app(settings=database_settings)) as client:
        no_bakery = client.post(
            "/bakeries/b0000000-0000-4000-8000-00000000ffff/offers", json=_offer_body()
        )
        offer = client.post(f"/bakeries/{KOLOSOK}/offers", json=_offer_body()).json()
        no_buyer = client.post(
            "/bookings",
            json={
                "offer_id": offer["id"],
                "buyer_id": "a0000000-0000-4000-8000-00000000ffff",
                "bundle_count": 1,
            },
        )

    assert no_bakery.status_code == 404
    assert no_bakery.json()["detail"] == {"message": "Пекарня не найдена"}
    assert no_buyer.status_code == 422
    assert no_buyer.json()["detail"] == {"field": "buyer_id", "message": "Покупатель не найден"}
