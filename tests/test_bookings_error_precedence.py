"""Which field a 422 names when the body has several errors.

The order was never part of a requirement (AC-01.5 asks to name every field,
debt Д-6), but clients saw it. These cases pin the original order and the error contract
for non-object input.
"""

import pytest
from fastapi.testclient import TestClient

from tests.test_bookings_api import OFFER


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


@pytest.mark.parametrize(
    ("changes", "field", "message"),
    [
        ({"title": "  ", "bundle_count": "6"}, "title", "Поле не заполнено"),
        ({"contents": "", "regular_price_kopecks": False}, "contents", "Поле не заполнено"),
        ({"bundle_count": 51, "pickup_starts_at": "x"}, "bundle_count", "От 1 до 50 наборов"),
        (
            {"reduced_price_kopecks": 0, "pickup_ends_at": None},
            "reduced_price_kopecks",
            "Цена больше нуля",
        ),
        ({"reduced_price_kopecks": 0, "bundle_count": "6"}, "bundle_count", "Нужно целое число"),
    ],
    ids=[
        "title-before-type",
        "contents-before-type",
        "count-before-date",
        "price-before-date",
        "integer-types-before-price-rule",
    ],
)
def test_publish_names_the_first_bad_field_in_the_old_order(
    client: TestClient, changes: dict[str, object], field: str, message: str
) -> None:
    response = client.post("/bakeries/kolosok/offers", json={**OFFER, **changes})

    assert response.status_code == 422
    assert response.json() == {"detail": {"field": field, "message": message}}


@pytest.mark.parametrize("route", ["/bakeries/kolosok/offers", "/bookings"])
@pytest.mark.parametrize("body", [[], "x"], ids=["array", "string"])
def test_non_object_body_keeps_the_dictionary_error(
    client: TestClient, route: str, body: object
) -> None:
    response = client.post(route, json=body)

    assert response.status_code == 422
    assert response.json()["detail"] == [
        {
            "loc": ["body"],
            "type": "dict_type",
            "msg": "Input should be a valid dictionary",
            "input": body,
        }
    ]
