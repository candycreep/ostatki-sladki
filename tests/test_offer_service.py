"""Publication of an offer, without a server: the clock is a stub."""

from datetime import datetime, timedelta, timezone

import pytest

from ostatki.adapters.in_memory import InMemoryOfferRepository
from ostatki.domain.booking import errors
from ostatki.domain.booking.ids import BakeryId, OfferId
from ostatki.services.offer_service import OfferService, PublishOffer
from tests.doubles import FixedClock, SequentialIds

OMSK = timezone(timedelta(hours=6))
START = datetime(2030, 10, 14, 19, 0, tzinfo=OMSK)
END = START + timedelta(minutes=90)


def _request(**changes: object) -> PublishOffer:
    values: dict[str, object] = {
        "bakery_id": BakeryId("kolosok"),
        "title": "Набор выпечки",
        "contents": "2 булочки с корицей, круассан, хлеб",
        "regular_price_kopecks": 36000,
        "reduced_price_kopecks": 15000,
        "bundle_count": 6,
        "pickup_starts_at": START,
        "pickup_ends_at": END,
    }
    return PublishOffer(**{**values, **changes})  # type: ignore[arg-type]


def _service(now: datetime, offers: InMemoryOfferRepository | None = None) -> OfferService:
    return OfferService(offers or InMemoryOfferRepository(), FixedClock(now), SequentialIds())


async def test_published_offer_is_stored_with_full_remaining() -> None:
    """AC-01.1 at 18:10."""
    offers = InMemoryOfferRepository()

    offer = await _service(START.replace(hour=18, minute=10), offers).publish(_request())

    assert offer.id == "id-1"
    assert offer.remaining == 6
    assert await offers.get(OfferId("id-1")) == offer


@pytest.mark.parametrize(
    ("now", "published"),
    [(END - timedelta(seconds=1), True), (END, False), (END + timedelta(hours=1), False)],
    ids=["second-before-end", "at-end", "after-end"],
)
async def test_window_that_has_ended_cannot_be_published(now: datetime, published: bool) -> None:
    """AC-01.5 at the boundary, impossible to test while the handler read the system clock."""
    if published:
        assert (await _service(now).publish(_request())).remaining == 6
    else:
        with pytest.raises(errors.PickupWindowEnded):
            await _service(now).publish(_request())


async def test_rejected_offer_is_not_stored() -> None:
    offers = InMemoryOfferRepository()

    with pytest.raises(errors.ReducedPriceNotBelowRegular):
        await _service(START, offers).publish(_request(reduced_price_kopecks=36000))

    assert await offers.get(OfferId("id-1")) is None


async def test_checks_keep_their_order_title_first() -> None:
    """Several broken fields: the first one named is the title, as before refactoring."""
    with pytest.raises(errors.BlankTitle):
        await _service(START).publish(_request(title=" ", bundle_count=0, reduced_price_kopecks=0))
