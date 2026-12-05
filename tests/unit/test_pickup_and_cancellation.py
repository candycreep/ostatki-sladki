"""Issue by code (FR-05) and cancellation by the buyer (FR-06), without a database.

Doubles: FixedClock — a stub; InMemory*Repository — fakes built for every test.
What only a database can show — two requests at once — is in the integration
tests (test_postgres_scenarios.py).
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta

import pytest

from ostatki.adapters.in_memory import InMemoryBookingRepository, InMemoryOfferRepository
from ostatki.domain.access.errors import RoleNotAllowed
from ostatki.domain.access.model import Requester
from ostatki.domain.booking import errors
from ostatki.domain.booking.ids import BakeryId, BookingId, BuyerId, OfferId
from ostatki.domain.booking.model import (
    Booking,
    BookingStatus,
    BundleDescription,
    Offer,
    PickupCode,
    PickupWindow,
    Price,
)
from ostatki.services.cancellation import BuyerCancellation
from ostatki.services.pickup import IssueByCode
from tests.doubles import OMSK_ZONE, FixedClock, buyer, staff

START = datetime(2030, 10, 14, 19, 0, tzinfo=OMSK_ZONE)  # window 19:00-20:30
KOLOSOK, KHLEBNITSA = BakeryId("kolosok"), BakeryId("khlebnitsa")
SELLER = staff("kolosok", "seller", account="seller-1")


@dataclass
class World:
    offers: InMemoryOfferRepository = field(default_factory=InMemoryOfferRepository)
    bookings: InMemoryBookingRepository = field(default_factory=InMemoryBookingRepository)
    clock: FixedClock = field(default_factory=lambda: FixedClock(START.replace(hour=18)))

    async def offer(self, remaining: int, bakery: BakeryId = KOLOSOK) -> Offer:
        offer = Offer(
            id=OfferId(f"o-{bakery}"),
            bakery_id=bakery,
            description=BundleDescription("Набор выпечки", "хлеб"),
            price=Price(36000, 15000),
            window=PickupWindow(START, START + timedelta(minutes=90)),
            bundle_count=6,
            remaining=remaining,
        )
        await self.offers.save(offer)
        return offer

    async def booking(
        self, code: str = "A7K3PQ", bakery: BakeryId = KOLOSOK, count: int = 2
    ) -> Booking:
        offer = await self.offer(remaining=6 - count, bakery=bakery)
        booking = Booking(
            id=BookingId(f"b-{bakery}-{code}"),
            offer_id=offer.id,
            bakery_id=bakery,
            buyer_id=BuyerId("buyer-1"),
            bundle_count=count,
            pickup_code=PickupCode(code),
            window=offer.window,
            created_at=START.replace(hour=17),
        )
        await self.bookings.add(booking)
        return booking

    async def remaining(self, bakery: BakeryId = KOLOSOK) -> int:
        offer = await self.offers.get(OfferId(f"o-{bakery}"))
        assert offer is not None
        return offer.remaining

    def issue(self) -> IssueByCode:
        return IssueByCode(self.bookings, self.clock)

    def cancellation(self) -> BuyerCancellation:
        return BuyerCancellation(self.offers, self.bookings, self.clock)


@pytest.fixture
def world() -> World:
    return World()


# --- FR-05: issue by code ----------------------------------------------------------------


async def test_issue_marks_the_moment_and_the_staff_member(world: World) -> None:
    """AC-05.1."""
    await world.booking("A7K3PQ")
    world.clock.moment = START.replace(minute=12)

    issued = await world.issue().issue(KOLOSOK, "a7k3pq", SELLER)

    assert issued.status is BookingStatus.ISSUED
    assert issued.issued is not None
    assert (issued.issued.at, issued.issued.by) == (START.replace(minute=12), "seller-1")
    assert (await world.bookings.get(issued.id)) == issued


async def test_unknown_code_is_not_found(world: World) -> None:
    """AC-05.2."""
    await world.booking("A7K3PQ")
    world.clock.moment = START.replace(minute=12)

    with pytest.raises(errors.BookingNotFound):
        await world.issue().issue(KOLOSOK, "B8M4RS", SELLER)


async def test_second_issue_of_one_code_answers_already_issued(world: World) -> None:
    """AC-05.2: «Уже выдана в 19:12» — the issued booking is still found by its code."""
    await world.booking("A7K3PQ")
    world.clock.moment = START.replace(minute=12)
    await world.issue().issue(KOLOSOK, "A7K3PQ", SELLER)
    world.clock.moment = START.replace(minute=20)

    with pytest.raises(errors.AlreadyIssued) as raised:
        await world.issue().issue(KOLOSOK, "A7K3PQ", staff("kolosok", account="admin-1"))

    assert raised.value.issued_at == START.replace(minute=12)


async def test_code_of_another_bakery_is_not_found(world: World) -> None:
    """AC-05.7: the search goes among the bookings of one's own bakery only."""
    booking = await world.booking("A7K3PQ", bakery=KHLEBNITSA)
    world.clock.moment = START.replace(minute=12)

    with pytest.raises(errors.BookingNotFound):
        await world.issue().issue(KOLOSOK, "A7K3PQ", SELLER)

    assert (await world.bookings.get(booking.id)) == booking


async def test_code_outside_the_rules_is_rejected_before_the_search(world: World) -> None:
    """AC-05.6."""
    with pytest.raises(errors.InvalidPickupCode):
        await world.issue().issue(KOLOSOK, "A7K3P", SELLER)


async def test_not_collected_booking_is_not_issued(world: World) -> None:
    """AC-05.3: nothing changes."""
    booking = await world.booking("A7K3PQ")
    world.clock.moment = START + timedelta(minutes=90)

    with pytest.raises(errors.BookingNotCollected):
        await world.issue().issue(KOLOSOK, "A7K3PQ", SELLER)

    assert (await world.bookings.get(booking.id)) == booking


# --- FR-06: cancellation by the buyer ------------------------------------------------------


async def test_cancellation_returns_the_bundles_and_frees_the_code(world: World) -> None:
    """AC-06.1: remaining 0 → 2; «the code of this booking no longer works»."""
    booking = await world.booking("A7K3PQ", count=2)
    await world.offers.save((await world.offers.get(booking.offer_id)).reserve(4))  # type: ignore[union-attr]

    result = await world.cancellation().cancel(booking.id, BuyerId("buyer-1"))

    assert result.repeated is False
    assert result.booking.status is BookingStatus.CANCELLED_BY_BUYER
    assert await world.remaining() == 2
    assert not await world.bookings.code_in_use(KOLOSOK, PickupCode("A7K3PQ"))


async def test_repeated_cancellation_returns_the_bundles_once(world: World) -> None:
    """AC-06.4: the same cancellation again — the first one's result, remaining +2, not +4."""
    booking = await world.booking(count=2)

    first = await world.cancellation().cancel(booking.id, BuyerId("buyer-1"))
    second = await world.cancellation().cancel(booking.id, BuyerId("buyer-1"))

    assert second.repeated is True
    assert second.booking == first.booking
    assert await world.remaining() == 6


async def test_someone_elses_booking_is_not_found(world: World) -> None:
    """AC-06.5, NFR-02: the same answer as for a booking that does not exist."""
    booking = await world.booking()

    with pytest.raises(errors.BookingNotFound):
        await world.cancellation().cancel(booking.id, BuyerId("buyer-2"))
    with pytest.raises(errors.BookingNotFound):
        await world.cancellation().cancel(BookingId("no-such-booking"), BuyerId("buyer-1"))

    assert (await world.bookings.get(booking.id)) == booking
    assert await world.remaining() == 4


async def test_late_cancellation_changes_nothing(world: World) -> None:
    """AC-06.2."""
    booking = await world.booking()
    world.clock.moment = START

    with pytest.raises(errors.CancellationTooLate):
        await world.cancellation().cancel(booking.id, BuyerId("buyer-1"))

    assert (await world.bookings.get(booking.id)) == booking
    assert await world.remaining() == 4


# --- FR-05 as a decision table (docs/testing/test-design.md § 3) ----------------------------
#
# Conditions: who enters the code, the shape of the code, whose bakery the booking is
# in, the state of the booking at the moment of entry. Expectations come from AC-05.*
# and NFR-02, not from the code. Rows 3, 4, 8 and 11 had no test before lab 5.

ADMIN = staff("kolosok", "admin", account="admin-1")
OTHER_STAFF = staff("khlebnitsa", "seller", account="seller-2")
IN_WINDOW, BEFORE_WINDOW = START.replace(minute=12), START.replace(hour=18)


@pytest.mark.parametrize(
    ("who", "entered", "booking_in", "state", "expected"),
    [
        (SELLER, "a7k3pq", KOLOSOK, "created", BookingStatus.ISSUED),
        (ADMIN, "A7K3PQ", KOLOSOK, "created", BookingStatus.ISSUED),
        (buyer(), "A7K3PQ", KOLOSOK, "created", RoleNotAllowed),
        (OTHER_STAFF, "A7K3PQ", KOLOSOK, "created", errors.BakeryNotFound),
        (SELLER, "A7K3P", KOLOSOK, "created", errors.InvalidPickupCode),
        (SELLER, "B8M4RS", KOLOSOK, "created", errors.BookingNotFound),
        (SELLER, "A7K3PQ", KHLEBNITSA, "created", errors.BookingNotFound),
        (SELLER, "A7K3PQ", KOLOSOK, "before-window", errors.PickupNotStarted),
        (SELLER, "A7K3PQ", KOLOSOK, "issued", errors.AlreadyIssued),
        (SELLER, "A7K3PQ", KOLOSOK, "not-collected", errors.BookingNotCollected),
        (SELLER, "A7K3PQ", KOLOSOK, "cancelled", errors.BookingNotFound),
    ],
    ids=[
        "seller-issues",
        "admin-issues",
        "buyer-403",
        "other-bakery-staff-404",
        "malformed-422",
        "unknown-404",
        "code-of-other-bakery-404",
        "before-window-409",
        "issued-409",
        "not-collected-409",
        "cancelled-code-freed-404",
    ],
)
async def test_issue_by_code_decision_table(
    world: World,
    who: Requester,
    entered: str,
    booking_in: BakeryId,
    state: str,
    expected: BookingStatus | type[Exception],
) -> None:
    booking = await world.booking("A7K3PQ", bakery=booking_in)
    if state == "issued":
        world.clock.moment = START
        await world.issue().issue(booking_in, "A7K3PQ", staff(booking_in, account="seller-0"))
    if state == "cancelled":
        await world.cancellation().cancel(booking.id, BuyerId("buyer-1"))
    world.clock.moment = {
        "before-window": BEFORE_WINDOW,
        "not-collected": START + timedelta(minutes=90),
    }.get(state, IN_WINDOW)
    stored_before = await world.bookings.get(booking.id)

    if isinstance(expected, BookingStatus):
        issued = await world.issue().issue(KOLOSOK, entered, who)
        assert issued.status is expected
        assert issued.issued is not None and issued.issued.by == who.account_id
    else:
        with pytest.raises(expected):
            await world.issue().issue(KOLOSOK, entered, who)
        assert await world.bookings.get(booking.id) == stored_before  # nothing changed
