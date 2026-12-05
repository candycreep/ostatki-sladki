"""Publication of an offer, without a server: the clock is a stub, storage is a fake."""

from datetime import datetime, timedelta, timezone

import pytest

from ostatki.adapters.in_memory import InMemoryOfferRepository, InMemoryPickupPoints
from ostatki.domain.booking import errors
from ostatki.domain.booking.ids import BakeryId, OfferId
from ostatki.services.offer_service import OfferService, PublishOffer
from tests.doubles import OMSK_ZONE, FixedClock, SequentialIds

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
    return OfferService(
        offers or InMemoryOfferRepository(),
        InMemoryPickupPoints({BakeryId("kolosok"): OMSK_ZONE}),  # «khlebnitsa» has no point
        FixedClock(now),
        SequentialIds(),
    )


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


# --- lab 4A: the bakery and its pickup point ------------------------------------------


async def test_bakery_without_a_pickup_point_cannot_publish() -> None:
    """Debt Д-5 closed: an unknown bakery, or one not located (И-13), publishes nothing."""
    offers = InMemoryOfferRepository()

    with pytest.raises(errors.UnknownBakery):
        await _service(START, offers).publish(_request(bakery_id=BakeryId("khlebnitsa")))

    assert await offers.get(OfferId("id-1")) is None


MOSCOW = timezone(timedelta(hours=3))


@pytest.mark.parametrize(
    ("starts_at", "ends_at", "published"),
    [
        # 20:00-22:00 in Moscow is 23:00-01:00 in Omsk: crosses the point's midnight
        (
            datetime(2030, 10, 14, 20, 0, tzinfo=MOSCOW),
            datetime(2030, 10, 14, 22, 0, tzinfo=MOSCOW),
            False,
        ),
        # 16:00-17:30 in Moscow is 19:00-20:30 in Omsk: the same local day
        (
            datetime(2030, 10, 14, 16, 0, tzinfo=MOSCOW),
            datetime(2030, 10, 14, 17, 30, tzinfo=MOSCOW),
            True,
        ),
    ],
    ids=["crosses-point-midnight", "same-point-day"],
)
async def test_local_day_is_the_day_of_the_pickup_point(
    starts_at: datetime, ends_at: datetime, published: bool
) -> None:
    """AC-01.4: the day is the pickup point's, not that of the offset the client sent."""
    request = _request(pickup_starts_at=starts_at, pickup_ends_at=ends_at)

    if published:
        offer = await _service(START.replace(hour=12)).publish(request)
        assert offer.window.starts_at.tzinfo == OMSK_ZONE
        assert offer.window.starts_at.hour == 19
    else:
        with pytest.raises(errors.PickupWindowSpansTwoDays):
            await _service(START.replace(hour=12)).publish(request)


async def test_moment_without_a_zone_is_rejected_not_guessed() -> None:
    naive = START.replace(tzinfo=None)

    with pytest.raises(errors.PickupWindowWithoutTimeZone):
        await _service(START.replace(hour=12)).publish(
            _request(pickup_starts_at=naive, pickup_ends_at=naive + timedelta(hours=1))
        )
