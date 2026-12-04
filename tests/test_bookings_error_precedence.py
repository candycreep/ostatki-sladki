"""Which field a 422 names when the body has several errors.

The order was never part of a requirement (AC-01.5 asks to name every field,
debt Д-6), but clients saw it. These cases pin the order that the refactoring
kept; the cases where it changed are listed in docs/refactoring-notes.md.
"""

import pytest
from fastapi.testclient import TestClient


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"bundle_count": 1}, "buyer_id"),
        ({"buyer_id": "", "offer_id": "", "bundle_count": 1}, "buyer_id"),
        ({"buyer_id": "b", "bundle_count": "2"}, "offer_id"),
    ],
    ids=["both-ids-missing", "both-ids-blank", "offer-missing-and-count-not-int"],
)
def test_booking_names_the_first_bad_field_in_the_old_order(
    client: TestClient, body: dict[str, object], field: str
) -> None:
    response = client.post("/bookings", json=body)

    assert response.status_code == 422
    assert response.json()["detail"]["field"] == field
