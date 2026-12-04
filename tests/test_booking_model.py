"""Values and aggregates of the booking context: invariants without I/O."""

from dataclasses import fields
from datetime import UTC, datetime, timedelta, timezone

import pytest

from ostatki.domain.booking import errors, rules
from ostatki.domain.booking.ids import BakeryId, BookingId, BuyerId, OfferId
from ostatki.domain.booking.model import (
    PICKUP_CODE_ALPHABET,
    Booking,
    BookingCreated,
    BundleDescription,
    Offer,
    PickupCode,
    PickupWindow,
    Price,
    require_bundles_per_booking,
    require_bundles_per_offer,
)

OMSK = timezone(timedelta(hours=6))
START = datetime(2030, 10, 14, 19, 0, tzinfo=OMSK)
WINDOW = PickupWindow(START, START + timedelta(minutes=90))  # 19:00-20:30


def _offer(bundle_count: int = 4) -> Offer:
    return Offer.publish(
        id=OfferId("o-1"),
        bakery_id=BakeryId("kolosok"),
        description=BundleDescription("Набор выпечки", "хлеб"),
        price=Price(36000, 15000),
        window=WINDOW,
        bundle_count=bundle_count,
    )


# --- PickupWindow (И-3) ---------------------------------------------------------


@pytest.mark.parametrize(
    ("minutes", "valid"),
    [(14, False), (15, True), (240, True), (241, False), (0, False), (-30, False)],
    ids=["14-min", "15-min", "4-hours", "4-hours-1-min", "empty", "reversed"],
)
def test_window_length_is_from_15_minutes_to_4_hours(minutes: int, valid: bool) -> None:
    ends = START + timedelta(minutes=minutes)

    if valid:
        assert PickupWindow(START, ends).duration == timedelta(minutes=minutes)
    else:
        with pytest.raises(errors.PickupWindowLengthOutOfRange):
            PickupWindow(START, ends)


def test_window_may_end_at_23_59_but_not_after_midnight() -> None:
    late = START.replace(hour=21)

    assert PickupWindow(late, late.replace(hour=23, minute=59))
    with pytest.raises(errors.PickupWindowSpansTwoDays):
        PickupWindow(late.replace(hour=22), late.replace(hour=22) + timedelta(hours=2, minutes=30))


def test_local_day_is_the_day_of_the_pickup_point() -> None:
    """19:00-20:30 in Omsk is 13:00-14:30 UTC: the same day in both, valid."""
    assert PickupWindow(START, (START + timedelta(minutes=90)).astimezone(UTC))


def test_window_needs_a_time_zone() -> None:
    with pytest.raises(errors.PickupWindowWithoutTimeZone):
        PickupWindow(START.replace(tzinfo=None), WINDOW.ends_at)


def test_window_is_half_open() -> None:
    assert not WINDOW.has_ended_at(WINDOW.ends_at - timedelta(microseconds=1))
    assert WINDOW.has_ended_at(WINDOW.ends_at)


@pytest.mark.parametrize(
    ("moment", "accepts"),
    [("20:14:59", True), ("20:15:00", False), ("20:29:59", False)],
    ids=["second-before-cutoff", "at-cutoff", "inside-last-15-min"],
)
def test_bookings_close_15_minutes_before_the_end(moment: str, accepts: bool) -> None:
    """AC-03.5. Window 19:00-20:30, cutoff 20:15:00."""
    hour, minute, second = map(int, moment.split(":"))
    now = START.replace(hour=hour, minute=minute, second=second)

    assert WINDOW.booking_cutoff == START.replace(hour=20, minute=15)
    assert WINDOW.accepts_bookings_at(now) is accepts


# --- Price (И-2), description, codes -------------------------------------------------


@pytest.mark.parametrize(
    ("regular", "reduced", "error"),
    [
        (36000, 0, errors.NonPositivePrice),
        (36000, -100, errors.NonPositivePrice),
        (36000, 36000, errors.ReducedPriceNotBelowRegular),
        (36000, 40000, errors.ReducedPriceNotBelowRegular),
    ],
    ids=["zero", "negative", "equal", "above"],
)
def test_reduced_price_is_positive_and_below_regular(
    regular: int, reduced: int, error: type[Exception]
) -> None:
    with pytest.raises(error):
        Price(regular, reduced)


def test_lowest_valid_reduced_price() -> None:
    assert Price(2, 1).reduced_kopecks == 1


@pytest.mark.parametrize(
    ("title", "contents", "error"),
    [("  ", "хлеб", errors.BlankTitle), ("Набор", "", errors.BlankContents)],
    ids=["blank-title", "empty-contents"],
)
def test_bundle_description_is_not_blank(title: str, contents: str, error: type[Exception]) -> None:
    with pytest.raises(error):
        BundleDescription(title, contents)


def test_bundle_description_is_trimmed() -> None:
    assert BundleDescription("  Набор ", " хлеб\n") == BundleDescription("Набор", "хлеб")


def test_pickup_code_alphabet_has_31_unambiguous_characters() -> None:
    """NFR-03: 31^6 ≈ 887 million codes; 0, O, 1, I, L are excluded."""
    assert len(PICKUP_CODE_ALPHABET) == 31
    assert not set("0O1IL") & set(PICKUP_CODE_ALPHABET)


@pytest.mark.parametrize("raw", ["ABC23", "ABC2345", "ABC23O", "abc234", "ABC 23"])
def test_malformed_pickup_code_cannot_exist(raw: str) -> None:
    with pytest.raises(ValueError, match="pickup code"):
        PickupCode(raw)


# --- Offer (И-1, И-4) -----------------------------------------------------------------


@pytest.mark.parametrize(("count", "valid"), [(0, False), (1, True), (50, True), (51, False)])
def test_offer_holds_from_1_to_50_bundles(count: int, valid: bool) -> None:
    if valid:
        assert _offer(count).remaining == count
    else:
        with pytest.raises(errors.OfferBundleCountOutOfRange):
            require_bundles_per_offer(count)


def test_reserving_decreases_remaining_by_exactly_the_count() -> None:
    offer = _offer(4)

    reserved = offer.reserve(3)

    assert reserved.remaining == 1
    assert offer.remaining == 4  # values are immutable: the old state is untouched


@pytest.mark.parametrize(
    ("bundle_count", "request_count", "available"),
    [(1, 2, 1), (2, 3, 2)],
    ids=["one-left", "two-left"],
)
def test_reserving_more_than_remains_names_what_is_available(
    bundle_count: int, request_count: int, available: int
) -> None:
    with pytest.raises(errors.NotEnoughBundles) as error:
        _offer(bundle_count).reserve(request_count)

    assert error.value.available == available


def test_sold_out_offer_rejects_any_reservation() -> None:
    sold_out = _offer(1).reserve(1)

    with pytest.raises(errors.NotEnoughBundles) as error:
        sold_out.reserve(1)

    assert error.value.available == 0


def test_remaining_cannot_exceed_the_count() -> None:
    """И-1 holds even for an object built directly, not through publish()."""
    with pytest.raises(ValueError, match="remaining"):
        Offer(
            id=OfferId("o-1"),
            bakery_id=BakeryId("kolosok"),
            description=BundleDescription("Набор", "хлеб"),
            price=Price(2, 1),
            window=WINDOW,
            bundle_count=2,
            remaining=3,
        )


# --- Booking (И-6), event -------------------------------------------------------------


@pytest.mark.parametrize(
    ("count", "error"),
    [(0, errors.TooFewBundles), (-1, errors.TooFewBundles), (4, errors.TooManyBundles)],
    ids=["zero", "negative", "four"],
)
def test_booking_holds_from_1_to_3_bundles(count: int, error: type[Exception]) -> None:
    with pytest.raises(error):
        require_bundles_per_booking(count)


def _booking(count: int = 2) -> Booking:
    return Booking(
        id=BookingId("b-1"),
        offer_id=OfferId("o-1"),
        bakery_id=BakeryId("kolosok"),
        buyer_id=BuyerId("buyer-1"),
        bundle_count=count,
        pickup_code=PickupCode("ABC234"),
        window=WINDOW,
        created_at=START - timedelta(hours=1),
    )


def test_booking_with_four_bundles_cannot_exist() -> None:
    with pytest.raises(errors.TooManyBundles):
        _booking(4)


def test_new_booking_is_active() -> None:
    assert _booking().is_active


def test_booking_created_event_carries_no_pickup_code() -> None:
    """NFR-05 and aggregates.md: the code is seen only by the buyer and the bakery."""
    event = BookingCreated.of(_booking())

    assert "pickup_code" not in {f.name for f in fields(event)}
    assert "ABC234" not in repr(event)
    assert event.pickup_ends_at == WINDOW.ends_at


# --- scenario rules -------------------------------------------------------------------


def test_offer_with_a_window_ending_now_cannot_be_published() -> None:
    """AC-01.5 at the boundary: the window is half-open, at `ends_at` it is over."""
    rules.require_window_not_ended(WINDOW, WINDOW.ends_at - timedelta(seconds=1))
    with pytest.raises(errors.PickupWindowEnded):
        rules.require_window_not_ended(WINDOW, WINDOW.ends_at)


def test_booking_after_cutoff_is_rejected_by_the_rule() -> None:
    with pytest.raises(errors.BookingsClosed):
        rules.require_accepting_bookings(_offer(), WINDOW.booking_cutoff)
