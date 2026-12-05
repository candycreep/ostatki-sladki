"""Values and aggregates of the booking context: invariants without I/O."""

from dataclasses import FrozenInstanceError, fields, replace
from datetime import UTC, datetime, timedelta, timezone

import pytest

from ostatki.domain.booking import errors, rules
from ostatki.domain.booking.ids import BakeryId, BookingId, BuyerId, OfferId, StaffId
from ostatki.domain.booking.model import (
    PICKUP_CODE_ALPHABET,
    Booking,
    BookingCreated,
    BookingStatus,
    BundleDescription,
    Cancellation,
    Issue,
    Offer,
    OfferStatus,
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
    [
        (14, False),
        (15, True),
        (16, True),
        (239, True),
        (240, True),
        (241, False),
        (0, False),
        (-30, False),
    ],
    ids=["14-min", "15-min", "16-min", "3-59", "4-hours", "4-hours-1-min", "empty", "reversed"],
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


@pytest.mark.parametrize("naive", ["start", "end", "both"])
def test_window_needs_a_time_zone(naive: str) -> None:
    """Either moment without a zone is refused — by the window and by its conversion to
    the point's zone, which would otherwise read it as the server's local time."""
    starts, ends = WINDOW.starts_at, WINDOW.ends_at
    if naive in ("start", "both"):
        starts = starts.replace(tzinfo=None)
    if naive in ("end", "both"):
        ends = ends.replace(tzinfo=None)

    with pytest.raises(errors.PickupWindowWithoutTimeZone):
        PickupWindow(starts, ends)
    with pytest.raises(errors.PickupWindowWithoutTimeZone):
        PickupWindow.at_point(starts, ends, OMSK)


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


@pytest.mark.parametrize(
    ("count", "valid"), [(0, False), (1, True), (2, True), (49, True), (50, True), (51, False)]
)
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


@pytest.mark.parametrize("count", [1, 2, 3])
def test_one_two_and_three_bundles_make_a_booking(count: int) -> None:
    """The inner values of the boundaries 0|1 and 3|4: none of them is refused."""
    require_bundles_per_booking(count)
    assert _booking(count).bundle_count == count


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


# --- lab 4A: state of a booking in time — FR-05, FR-06, FR-07 -------------------------

STAFF = StaffId("seller-1")


def _at(hour: int, minute: int, second: int = 0) -> datetime:
    return START.replace(hour=hour, minute=minute, second=second)


@pytest.mark.parametrize(
    ("moment", "status"),
    [
        ((20, 29, 59), BookingStatus.CREATED),
        ((20, 30, 0), BookingStatus.NOT_COLLECTED),
        ((20, 30, 1), BookingStatus.NOT_COLLECTED),
    ],
    ids=["second-before-end", "at-end", "second-after-end"],
)
def test_created_booking_becomes_not_collected_at_the_end_of_the_window(
    moment: tuple[int, int, int], status: BookingStatus
) -> None:
    """AC-07.4: by time, without delay, without a command (ADR-0005)."""
    assert _booking().status_at(_at(*moment)) is status


@pytest.mark.parametrize(
    ("moment", "error"),
    [
        ((18, 59, 59), errors.PickupNotStarted),
        ((19, 0, 0), None),
        ((19, 0, 1), None),
        ((20, 29, 59), None),
        ((20, 30, 0), errors.BookingNotCollected),
        ((20, 30, 1), errors.BookingNotCollected),
    ],
    ids=[
        "second-before-start",
        "at-start",
        "second-after-start",
        "second-before-end",
        "at-end",
        "second-after-end",
    ],
)
def test_bundles_are_issued_only_within_the_window(
    moment: tuple[int, int, int], error: type[Exception] | None
) -> None:
    """AC-05.4: the window is half-open — issued at 19:00:00, not at 20:30:00."""
    if error is None:
        issued = _booking().issue(by=STAFF, at=_at(*moment))
        assert issued.status is BookingStatus.ISSUED
        assert issued.issued == Issue(at=_at(*moment), by=STAFF)
    else:
        with pytest.raises(error):
            _booking().issue(by=STAFF, at=_at(*moment))


def test_second_issue_names_the_moment_of_the_first() -> None:
    """AC-05.2, AC-05.5: «Уже выдана в 19:12»."""
    issued = _booking().issue(by=STAFF, at=_at(19, 12))

    with pytest.raises(errors.AlreadyIssued) as raised:
        issued.issue(by=StaffId("admin-1"), at=_at(19, 15))

    assert raised.value.issued_at == _at(19, 12)


@pytest.mark.parametrize(
    ("moment", "cancelled"),
    [((18, 59, 59), True), ((19, 0, 0), False)],
    ids=["second-before-start", "at-start"],
)
def test_buyer_cancels_only_before_the_window_starts(
    moment: tuple[int, int, int], cancelled: bool
) -> None:
    """AC-06.2; the answer names the moment the booking becomes «not collected»."""
    if cancelled:
        booking = _booking().cancel(at=_at(*moment))
        assert booking.status is BookingStatus.CANCELLED_BY_BUYER
        assert booking.cancellation == Cancellation(at=_at(*moment), by=BuyerId("buyer-1"))
    else:
        with pytest.raises(errors.CancellationTooLate) as raised:
            _booking().cancel(at=_at(*moment))
        assert raised.value.ends_at == WINDOW.ends_at


# --- State transitions, the allowed and the forbidden (docs/testing/test-design.md § 4) ---
#
# Four stored states and one read state; two commands and the passing of time.
# Forbidden transitions outnumber the allowed ones and are what corrupts data:
# a booking «cancelled» after its issue would return bundles that left the shop.


def _in_state(state: str) -> Booking:
    booking = _booking()
    if state == "issued":
        return booking.issue(by=STAFF, at=_at(19, 5))
    if state == "cancelled_by_buyer":
        return booking.cancel(at=_at(18, 0))
    if state == "cancelled_by_bakery":
        return replace(
            booking,
            status=BookingStatus.CANCELLED_BY_BAKERY,
            cancellation=Cancellation(at=_at(18, 0), by=STAFF, reason="печь сломалась"),
        )
    return booking  # created; «not_collected» is the created one read after the window


@pytest.mark.parametrize(
    ("state", "command", "moment", "expected"),
    [
        ("created", "cancel", (18, 0), BookingStatus.CANCELLED_BY_BUYER),
        ("created", "issue", (19, 5), BookingStatus.ISSUED),
        ("created", "issue", (18, 59), errors.PickupNotStarted),
        ("created", "cancel", (19, 5), errors.CancellationTooLate),
        ("issued", "issue", (19, 10), errors.AlreadyIssued),
        ("issued", "cancel", (18, 0), errors.BookingClosed),
        ("cancelled_by_buyer", "issue", (19, 5), errors.BookingClosed),
        ("cancelled_by_buyer", "cancel", (18, 0), errors.BookingClosed),
        ("cancelled_by_bakery", "issue", (19, 5), errors.BookingClosed),
        ("cancelled_by_bakery", "cancel", (18, 0), errors.BookingClosed),
        ("created", "issue", (20, 30), errors.BookingNotCollected),
        ("created", "cancel", (20, 30), errors.BookingClosed),
    ],
    ids=[
        "created-to-cancelled",
        "created-to-issued",
        "created-issue-before-window",
        "created-cancel-after-start",
        "issued-to-issued",
        "issued-to-cancelled",
        "cancelled-to-issued",
        "cancelled-to-cancelled",
        "bakery-cancelled-to-issued",
        "bakery-cancelled-to-cancelled",
        "not-collected-to-issued",
        "not-collected-to-cancelled",
    ],
)
def test_state_transitions(
    state: str,
    command: str,
    moment: tuple[int, int],
    expected: BookingStatus | type[Exception],
) -> None:
    """AC-05.1…AC-05.4, AC-06.1…AC-06.3, AC-07.3. A refused command changes nothing:
    the aggregate is immutable, so the old object is the whole proof."""
    booking = _in_state(state)

    def act() -> Booking:
        if command == "issue":
            return booking.issue(by=STAFF, at=_at(*moment))
        return booking.cancel(at=_at(*moment))

    if isinstance(expected, BookingStatus):
        assert act().status is expected
    else:
        with pytest.raises(expected):
            act()


def test_bookings_closed_by_a_command_keep_their_state_after_the_window() -> None:
    """AC-07.2, AC-07.3: only a created booking becomes «not collected»; the time does
    not move issued and cancelled ones (the bakery's cancellation included)."""
    after = _at(20, 30)
    for state in ("issued", "cancelled_by_buyer", "cancelled_by_bakery"):
        assert _in_state(state).status_at(after) is BookingStatus(state)


@pytest.mark.parametrize(
    "changes",
    [
        {"status": BookingStatus.ISSUED},
        {"issued": Issue(at=START, by=STAFF)},
        {"status": BookingStatus.CANCELLED_BY_BUYER},
        {"status": BookingStatus.NOT_COLLECTED},
        {
            "status": BookingStatus.CANCELLED_BY_BAKERY,
            "cancellation": Cancellation(at=START, by=STAFF, reason=None),
        },
    ],
    ids=[
        "issued-without-issue",
        "issue-without-state",
        "cancelled-without-cancellation",
        "not-collected-stored",
        "bakery-cancellation-without-reason",
    ],
)
def test_state_and_its_parts_agree(changes: dict[str, object]) -> None:
    """И-11: the parts of a booking match its state; «not collected» is never stored."""
    with pytest.raises(ValueError):
        replace(_booking(), **changes)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("entered", "code"),
    [("A7K3PQ", "A7K3PQ"), ("a7k3pq", "A7K3PQ"), (" A7K3PQ ", "A7K3PQ")],
    ids=["upper", "lower", "spaces"],
)
def test_entered_code_is_read_in_upper_case(entered: str, code: str) -> None:
    """AC-05.6: lower case letters count as upper case."""
    assert PickupCode.from_input(entered) == PickupCode(code)


@pytest.mark.parametrize("entered", ["A7K3P", "A7K3PQR", "A7K3P0", "A7K3P-"])
def test_entered_code_outside_the_rules_is_rejected(entered: str) -> None:
    """AC-05.6: six characters of the alphabet, before any search."""
    with pytest.raises(errors.InvalidPickupCode):
        PickupCode.from_input(entered)


def test_released_bundles_return_to_the_offer_but_not_above_its_count() -> None:
    """И-4 back and И-1: a cancellation returns exactly the booking's bundles."""
    offer = _offer(4).reserve(2)

    assert offer.release(2).remaining == 4
    with pytest.raises(ValueError):
        offer.release(3)


# --- Found by mutation testing (docs/testing/metrics.md) --------------------------------


def test_published_offer_is_active() -> None:
    assert _offer().status is OfferStatus.ACTIVE


def test_buyer_cancellation_has_no_reason() -> None:
    """A reason is the bakery's (FR-14); the buyer's cancellation stores none, not ''."""
    cancelled = _booking().cancel(at=_at(18, 0))

    assert cancelled.cancellation == Cancellation(at=_at(18, 0), by=BuyerId("buyer-1"))
    assert cancelled.cancellation.reason is None


@pytest.mark.parametrize(
    ("value", "field"),
    [
        (WINDOW, "ends_at"),
        (Price(36000, 15000), "reduced_kopecks"),
        (BundleDescription("Набор", "хлеб"), "title"),
        (PickupCode("ABC234"), "value"),
        (_offer(), "remaining"),
        (_booking(), "status"),
        (Issue(at=START, by=STAFF), "by"),
        (Cancellation(at=START, by=STAFF, reason="печь"), "reason"),
    ],
    ids=lambda v: type(v).__name__ if not isinstance(v, str) else v,
)
def test_values_and_aggregates_cannot_be_changed_in_place(value: object, field: str) -> None:
    """A command returns a new object: a refused one leaves the old untouched, and the
    tests of transitions rely on that. Changing in place would skip the invariants."""
    with pytest.raises(FrozenInstanceError):
        setattr(value, field, None)


def test_refusals_carry_what_the_answer_names() -> None:
    """The 409 answers name the moment and the state (AC-05.2, AC-05.4, AC-06.3)."""
    with pytest.raises(errors.PickupNotStarted) as early:
        _booking().issue(by=STAFF, at=_at(18, 59))
    with pytest.raises(errors.BookingClosed) as closed:
        _booking().cancel(at=_at(18, 0)).cancel(at=_at(18, 1))

    assert early.value.starts_at == WINDOW.starts_at
    assert closed.value.status is BookingStatus.CANCELLED_BY_BUYER


def test_api_names_the_moment_of_each_visible_state_change() -> None:
    from ostatki.adapters.http.schemas import BookingOut

    booking = _booking()
    before = START - timedelta(minutes=1)
    assert BookingOut.of(booking, before).status_changed_at is None
    assert BookingOut.of(booking, WINDOW.ends_at).status_changed_at == WINDOW.ends_at
    assert BookingOut.of(booking.cancel(at=before), START).status_changed_at == before
    assert (
        BookingOut.of(booking.issue(by=StaffId("seller"), at=START), START).status_changed_at
        == START
    )
