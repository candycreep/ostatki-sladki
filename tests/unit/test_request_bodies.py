"""Bodies of requests by equivalence classes (docs/testing/test-design.md § 1).

The number of bundles in a booking as the client may write it in JSON: each class
has one representative. Classes come from JSON Schema (`integer`, 1…3 in
docs/api/openapi.yaml) and from И-6, not from the code of the model.
"""

import uuid

import pytest
from pydantic import ValidationError

from ostatki.adapters.http.schemas import NewBookingBody

OFFER = str(uuid.uuid4())


@pytest.mark.parametrize(
    ("written", "read"),
    [(1, 1), (2, 2), (3, 3), (2.0, 2)],
    ids=["lower-bound", "inside", "upper-bound", "integer-with-a-fraction"],
)
def test_valid_classes_are_read_as_an_integer(written: object, read: int) -> None:
    body = NewBookingBody.model_validate({"offer_id": OFFER, "bundle_count": written})

    assert body.bundle_count == read
    assert type(body.bundle_count) is int


@pytest.mark.parametrize(
    "written",
    [0, -1, 4, 2.5, "2", True, None],
    ids=["zero", "negative", "above-three", "fraction", "string", "boolean", "null"],
)
def test_invalid_classes_are_refused(written: object) -> None:
    """true is 1 for Python and not an integer for JSON Schema; "2" is a string."""
    with pytest.raises(ValidationError):
        NewBookingBody.model_validate({"offer_id": OFFER, "bundle_count": written})


def test_missing_count_and_unknown_fields_are_refused() -> None:
    with pytest.raises(ValidationError):
        NewBookingBody.model_validate({"offer_id": OFFER})
    with pytest.raises(ValidationError):
        NewBookingBody.model_validate({"offer_id": OFFER, "bundle_count": 1, "buyer_id": "x"})
