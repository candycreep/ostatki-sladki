"""The service as deployed: the pool made at start-up, bookings that survive a restart."""

import json

import pytest
from fastapi.testclient import TestClient

from ostatki.app import create_app
from ostatki.config import Settings
from tests.api_helpers import book, new_buyer, publish


def test_booking_made_by_one_process_is_there_for_the_next(
    database_settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """NFR-06: a restart does not lose bookings; the pool opens at start, closes at stop."""
    logged = database_settings.model_copy(update={"log_level": "info"})
    with TestClient(create_app(settings=logged)) as client:
        offer = publish(client, bundle_count=2)
        buyer = new_buyer(client)
        booked = book(client, offer["id"], buyer, count=2)
    assert booked.status_code == 201, booked.text

    with TestClient(create_app(settings=logged)) as restarted:
        again = restarted.get(f"/v1/bookings/{booked.json()['id']}", headers=buyer)
        card = restarted.get(f"/v1/offers/{offer['id']}")

    assert again.json() == booked.json()
    assert card.json()["remaining"] == 0
    events = [json.loads(line)["event"] for line in capsys.readouterr().out.splitlines()]
    assert events.count("database_pool_created") == 2
    assert events.count("database_pool_closed") == 2
