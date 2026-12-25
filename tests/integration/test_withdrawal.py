"""FR-14 through the API with real role checks and a PostgreSQL transaction."""

from typing import Any

from fastapi.testclient import TestClient

from ostatki.domain.events import CREATED, WITHDRAWN, Event
from tests.api_helpers import KHLEBNITSA, KOLOSOK, auth, book, publish


def test_only_the_bakery_admin_can_withdraw_without_returning_bundles(api: TestClient) -> None:
    offer = publish(api, bundle_count=4)
    buyer = auth(api, "buyer1@example.com")
    booking = book(api, offer["id"], buyer, count=2).json()
    seller = auth(api, "seller@kolosok.example.com")
    admin = auth(api, "admin@kolosok.example.com")
    path = f"/v1/bakeries/{KOLOSOK}/bookings/{booking['id']}/cancellation"
    body = {"reason": "Печь сломалась"}
    assert api.post(path, json=body, headers=seller).status_code == 403
    assert api.post(path.replace(KOLOSOK, KHLEBNITSA), json=body, headers=admin).status_code == 404
    stranger = auth(api, "admin@hlebnitsa.example.com")
    foreign = api.post(path.replace(KOLOSOK, KHLEBNITSA), json=body, headers=stranger)
    assert foreign.status_code == 404  # an admin, but the booking is of another bakery
    assert api.post(path, json={"reason": "  "}, headers=admin).status_code == 422
    response = api.post(path, json=body, headers=admin)
    assert response.status_code == 201
    assert response.json()["reason"] == body["reason"]
    listed = api.get("/v1/bookings", headers=buyer).json()["items"]
    assert listed[0]["cancellation_reason"] == body["reason"]
    assert api.get(f"/v1/offers/{offer['id']}").json()["remaining"] == 2
    conflict = api.post(f"/v1/bookings/{booking['id']}/cancellation", headers=buyer)
    assert conflict.status_code == conflict.json()["status"] == 409
    assert conflict.json()["booking_status"] == "cancelled_by_bakery"


def test_publication_observes_committed_rows_on_a_second_connection(api: TestClient) -> None:
    app: Any = api.app
    seen = []

    class Reader:
        async def publish(self, event: Event) -> None:
            async with app.state.storage.session() as repositories:
                row = await repositories.ledger.find(event.subject_id)
                seen.append((event.kind, row.status.value if row else None))

    offer = publish(api)
    app.state.bus = Reader()
    buyer = auth(api, "buyer1@example.com")
    booking = book(api, offer["id"], buyer).json()
    admin = auth(api, "admin@kolosok.example.com")
    path = f"/v1/bakeries/{KOLOSOK}/bookings/{booking['id']}/cancellation"
    assert api.post(path, headers=admin, json={"reason": "sold out"}).status_code == 201
    assert api.post(path, headers=admin, json={"reason": "again"}).status_code == 409
    assert seen == [(CREATED, "created"), (WITHDRAWN, "cancelled_by_bakery")]
