"""Reading bookings (FR-04, «my bookings», a booking by id) without a database.

Gaps found by branch coverage of the fast run (docs/testing/metrics.md): services/
catalog.py was at 37 % — the cursor, the page boundary and the day count were
reached only by API tests over PostgreSQL.
"""

import base64
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

import pytest

from ostatki.domain.access.errors import RoleNotAllowed
from ostatki.domain.booking.errors import BakeryNotFound, BookingNotFound, InvalidCursor
from ostatki.domain.booking.ids import BakeryId, BookingId, BuyerId, OfferId
from ostatki.domain.booking.model import Booking, PickupCode, PickupWindow
from ostatki.ports.catalog import BakeryCard, OfferListing, Position
from ostatki.services.catalog import BookingViews
from tests.doubles import OMSK_ZONE, FixedClock, buyer, staff

START = datetime(2030, 10, 14, 19, 0, tzinfo=OMSK_ZONE)
WINDOW = PickupWindow(START, START + timedelta(minutes=90))
BEFORE = START.replace(hour=18)
KOLOSOK = BakeryId("kolosok")
CODES = iter(f"A7K3{a}{b}" for a in "ABCDEFGH" for b in "ABCDEFGH")


def _booking(
    number: int, owner: str = "buyer-1", count: int = 1, window: PickupWindow = WINDOW
) -> Booking:
    return Booking(
        id=BookingId(f"b-{number:02}"),
        offer_id=OfferId("o-1"),
        bakery_id=KOLOSOK,
        buyer_id=BuyerId(owner),
        bundle_count=count,
        pickup_code=PickupCode(next(CODES)),
        window=window,
        created_at=START.replace(hour=12) + timedelta(minutes=number),
    )


@dataclass
class Ledger:
    """Fake of the BookingLedger port: the order of the SQL, newest first."""

    bookings: list[Booking] = field(default_factory=list)

    async def find(self, booking_id: BookingId) -> Booking | None:
        return next((b for b in self.bookings if b.id == booking_id), None)

    async def of_buyer(
        self, buyer_id: BuyerId, limit: int, after: Position | None
    ) -> list[Booking]:
        newest = sorted(
            (b for b in self.bookings if b.buyer_id == buyer_id),
            key=lambda b: (b.created_at, b.id),
            reverse=True,
        )
        if after is not None:
            newest = [
                b for b in newest if (b.created_at, b.id) < (after.created_at, after.booking_id)
            ]
        return newest[:limit]

    async def of_bakery_on(self, bakery_id: BakeryId, day: date) -> list[Booking]:
        return [b for b in self.bookings if b.bakery_id == bakery_id]


class Catalog:
    """Fake of the OfferCatalog port: one bakery, no offers."""

    async def bakery(self, bakery_id: BakeryId) -> BakeryCard | None:
        if bakery_id != KOLOSOK:
            return None
        return BakeryCard(KOLOSOK, "Колосок", "Омск, ул. Ленина, 10", "Asia/Omsk")

    async def of_bakery_on(self, bakery_id: BakeryId, day: date) -> list[OfferListing]:
        return []


def _views(*bookings: Booking, now: datetime = BEFORE) -> BookingViews:
    return BookingViews(Catalog(), Ledger(list(bookings)), FixedClock(now))  # type: ignore[arg-type]


# --- «My bookings» in pages ------------------------------------------------------------


@pytest.mark.parametrize(
    ("made", "first_page", "has_next"),
    [(1, 1, False), (2, 2, False), (3, 2, True)],
    ids=["below-limit", "at-limit", "above-limit"],
)
async def test_next_page_exists_only_beyond_the_limit(
    made: int, first_page: int, has_next: bool
) -> None:
    """Boundary of the page of 2: the cursor is given only when a booking is left."""
    views = _views(*(_booking(n) for n in range(made)))

    page, cursor = await views.mine(buyer(), limit=2, cursor=None)

    assert len(page) == first_page
    assert (cursor is not None) is has_next


async def test_pages_go_newest_first_without_gaps_or_repeats() -> None:
    views = _views(*(_booking(n) for n in range(5)), _booking(9, owner="buyer-2"))

    seen: list[str] = []
    page, cursor = await views.mine(buyer(), limit=2, cursor=None)
    seen += [b.id for b in page]
    while cursor is not None:
        page, cursor = await views.mine(buyer(), limit=2, cursor=cursor)
        seen += [b.id for b in page]

    assert seen == ["b-04", "b-03", "b-02", "b-01", "b-00"]


def _cursor(raw: str) -> str:
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


@pytest.mark.parametrize(
    "cursor",
    [
        "!!not-base64!!",
        _cursor("no separator at all"),
        _cursor("yesterday|b-01"),
        _cursor("2030-10-14T12:00:00|b-01"),
        _cursor("2030-10-14T12:00:00+06:00|"),
        base64.urlsafe_b64encode(b"\xff\xfe|b-01").decode(),
    ],
    ids=["not-base64", "no-separator", "not-a-moment", "no-time-zone", "no-id", "not-utf8"],
)
async def test_damaged_cursor_is_an_error_not_the_first_page(cursor: str) -> None:
    """A damaged cursor read as «from the start» would show the first page twice."""
    with pytest.raises(InvalidCursor):
        await _views(_booking(1)).mine(buyer(), limit=2, cursor=cursor)


async def test_staff_have_no_bookings_of_their_own() -> None:
    with pytest.raises(RoleNotAllowed):
        await _views().mine(staff("kolosok"), limit=2, cursor=None)


# --- A booking by id ---------------------------------------------------------------------


async def test_someone_elses_booking_is_absent_like_a_missing_one() -> None:
    """NFR-02: 404 for both, so the answer does not confirm that the booking exists."""
    views = _views(_booking(1, owner="buyer-2"))

    with pytest.raises(BookingNotFound):
        await views.one(buyer("buyer-1"), BookingId("b-01"))
    with pytest.raises(BookingNotFound):
        await views.one(buyer("buyer-1"), BookingId("b-99"))
    assert (await views.one(buyer("buyer-2"), BookingId("b-01"))).id == "b-01"


# --- The day of the bakery (FR-04) ----------------------------------------------------


async def test_to_collect_counts_bundles_of_created_bookings_only() -> None:
    """AC-04.1: bundles still to hand over; issued, cancelled and not collected are not."""
    created = _booking(1, count=2)
    issued = _booking(2, count=3).issue(by=staff("kolosok").account_id, at=START)  # type: ignore[arg-type]
    cancelled = _booking(3, count=1).cancel(at=START.replace(hour=18))
    early = PickupWindow(START.replace(hour=16), START.replace(hour=17))
    not_collected = _booking(4, count=3, window=early)

    day = await _views(created, issued, cancelled, not_collected, now=START).bakery_day(
        staff("kolosok", "seller"), KOLOSOK, None
    )

    assert day.to_collect == 2
    assert day.day == date(2030, 10, 14)


async def test_day_of_another_bakery_is_not_found() -> None:
    with pytest.raises(BakeryNotFound):
        await _views().bakery_day(staff("khlebnitsa"), KOLOSOK, None)
