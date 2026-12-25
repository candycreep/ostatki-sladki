"""The booking scenario, tested without a server and without a database.

Doubles: FixedClock, SequentialIds, ScriptedPickupCodes — stubs, they set
the input; SpyBookingEvents — a spy, the outgoing event is the requirement;
InMemory*Repository — fakes, working storage built anew for every test.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import pytest

from ostatki.adapters.in_memory import InMemoryBookingRepository, InMemoryOfferRepository
from ostatki.domain.booking import errors
from ostatki.domain.booking.ids import BakeryId, BuyerId, OfferId
from ostatki.domain.booking.model import (
    BookingCreated,
    BundleDescription,
    Offer,
    PickupCode,
    PickupWindow,
    Price,
)
from ostatki.services.admission import BookingRule, default_booking_rules
from ostatki.services.booking_service import BookingRequest, BookingService
from tests.doubles import (
    FixedClock,
    RejectingRule,
    ScriptedPickupCodes,
    SequentialIds,
    SpyBookingEvents,
)

OMSK = timezone(timedelta(hours=6))
START = datetime(2030, 10, 14, 19, 0, tzinfo=OMSK)  # window 19:00-20:30
BEFORE_WINDOW = START - timedelta(minutes=30)


@dataclass
class World:
    """Everything a scenario test arranges and observes."""

    offers: InMemoryOfferRepository = field(default_factory=InMemoryOfferRepository)
    bookings: InMemoryBookingRepository = field(default_factory=InMemoryBookingRepository)
    clock: FixedClock = field(default_factory=lambda: FixedClock(BEFORE_WINDOW))
    events: SpyBookingEvents = field(default_factory=SpyBookingEvents)
    codes: list[str] = field(default_factory=lambda: [f"ABC2{n}{n}" for n in range(2, 10)])
    extra_rules: list[BookingRule] = field(default_factory=list)

    def service(self) -> BookingService:
        return BookingService(
            offers=self.offers,
            bookings=self.bookings,
            clock=self.clock,
            ids=SequentialIds(),
            codes=ScriptedPickupCodes(self.codes),
            events=self.events,
            rules=[*default_booking_rules(self.bookings), *self.extra_rules],
        )

    async def offer(
        self, bundle_count: int = 4, offer_id: str = "o-1", bakery: str = "kolosok"
    ) -> Offer:
        offer = Offer.publish(
            id=OfferId(offer_id),
            bakery_id=BakeryId(bakery),
            description=BundleDescription("Набор выпечки", "хлеб"),
            price=Price(36000, 15000),
            window=PickupWindow(START, START + timedelta(minutes=90)),
            bundle_count=bundle_count,
        )
        await self.offers.save(offer)
        return offer


def _request(count: int = 2, buyer: str = "buyer-1", offer: str = "o-1") -> BookingRequest:
    return BookingRequest(offer_id=OfferId(offer), buyer_id=BuyerId(buyer), bundle_count=count)


@pytest.fixture
def world() -> World:
    return World()


# --- AC-03.1 ---------------------------------------------------------------------------


async def test_booking_is_created_with_generated_id_and_code(world: World) -> None:
    await world.offer()

    booking = await world.service().create(_request(2))

    assert booking.id == "id-1"
    assert booking.pickup_code == PickupCode("ABC222")
    assert booking.window == (await world.offers.get(OfferId("o-1"))).window  # type: ignore[union-attr]
    assert booking.created_at == BEFORE_WINDOW


async def test_booking_reduces_the_stored_remaining(world: World) -> None:
    await world.offer(bundle_count=4)

    await world.service().create(_request(2))

    assert (await world.offers.get(OfferId("o-1"))).remaining == 2  # type: ignore[union-attr]


async def test_created_booking_is_stored_as_active(world: World) -> None:
    await world.offer()

    booking = await world.service().create(_request(1))

    assert await world.bookings.find_active(BuyerId("buyer-1"), OfferId("o-1")) == booking


# --- AC-03.5: impossible to test before the clock became a seam ------------------------


@pytest.mark.parametrize(
    ("now", "created"),
    [
        (START.replace(hour=20, minute=14, second=59), True),
        (START.replace(hour=20, minute=15), False),
    ],
    ids=["20:14:59", "20:15:00"],
)
async def test_bookings_close_15_minutes_before_the_end(
    world: World, now: datetime, created: bool
) -> None:
    await world.offer()
    world.clock.moment = now

    if created:
        assert (await world.service().create(_request(1))).created_at == now
    else:
        with pytest.raises(errors.BookingsClosed):
            await world.service().create(_request(1))
        assert (await world.offers.get(OfferId("o-1"))).remaining == 4  # type: ignore[union-attr]


# --- NFR-03: code uniqueness, impossible to test while the code came from `secrets` ----


async def test_code_held_by_an_active_booking_is_drawn_again(world: World) -> None:
    await world.offer()
    world.codes = ["ABC234", "ABC234", "XYZ789"]
    service = world.service()
    await service.create(_request(1, buyer="first"))

    second = await service.create(_request(1, buyer="second"))

    assert second.pickup_code == PickupCode("XYZ789")


async def test_same_code_is_allowed_in_another_bakery(world: World) -> None:
    """Uniqueness is among active bookings of one bakery, not of the whole city."""
    await world.offer(offer_id="o-1", bakery="kolosok")
    await world.offer(offer_id="o-2", bakery="khlebnitsa")
    world.codes = ["ABC234", "ABC234"]
    service = world.service()
    await service.create(_request(1, offer="o-1"))

    other = await service.create(_request(1, offer="o-2"))

    assert other.pickup_code == PickupCode("ABC234")


async def test_endless_taken_codes_stop_the_booking_instead_of_hanging(world: World) -> None:
    """Before the fix the loop had no bound: a broken generator hung the request forever."""
    await world.offer()
    world.codes = ["ABC234"] * 20
    service = world.service()
    await service.create(_request(1, buyer="first"))

    with pytest.raises(errors.PickupCodesExhausted):
        await service.create(_request(1, buyer="second"))

    assert (await world.offers.get(OfferId("o-1"))).remaining == 3  # type: ignore[union-attr]
    assert len(world.events.created) == 1


# --- AC-03.2, AC-03.3, AC-03.4, AC-03.6 -----------------------------------------------


async def test_last_bundle_cannot_be_booked_twice(world: World) -> None:
    await world.offer(bundle_count=1)
    service = world.service()
    await service.create(_request(1, buyer="first"))

    with pytest.raises(errors.NotEnoughBundles) as error:
        await service.create(_request(1, buyer="second"))

    assert error.value.available == 0


async def test_rejected_booking_changes_nothing(world: World) -> None:
    await world.offer(bundle_count=2)

    with pytest.raises(errors.NotEnoughBundles):
        await world.service().create(_request(3))

    assert (await world.offers.get(OfferId("o-1"))).remaining == 2  # type: ignore[union-attr]
    assert await world.bookings.find_active(BuyerId("buyer-1"), OfferId("o-1")) is None


async def test_second_active_booking_points_at_the_first(world: World) -> None:
    await world.offer()
    service = world.service()
    first = await service.create(_request(1))

    with pytest.raises(errors.ActiveBookingExists) as error:
        await service.create(_request(1))

    assert error.value.booking_id == first.id


async def test_bundle_count_is_checked_before_the_offer_is_looked_up(world: World) -> None:
    """Order of checks as before refactoring: 4 bundles of a missing offer → 422, not 404."""
    with pytest.raises(errors.TooManyBundles):
        await world.service().create(_request(4, offer="no-such-offer"))


async def test_unknown_offer_is_reported(world: World) -> None:
    with pytest.raises(errors.OfferNotFound) as error:
        await world.service().create(_request(1, offer="no-such-offer"))

    assert error.value.offer_id == "no-such-offer"


# --- BookingCreated: a spy, because the outgoing event is the requirement ---------------


async def test_booking_created_event_is_published(world: World) -> None:
    await world.offer()

    booking = await world.service().create(_request(2))

    assert world.events.created == [
        BookingCreated(
            booking_id=booking.id,
            offer_id=OfferId("o-1"),
            bakery_id=BakeryId("kolosok"),
            buyer_id=BuyerId("buyer-1"),
            bundle_count=2,
            pickup_ends_at=START + timedelta(minutes=90),
            pickup_starts_at=START,
        )
    ]


async def test_rejected_booking_publishes_nothing(world: World) -> None:
    await world.offer(bundle_count=1)

    with pytest.raises(errors.NotEnoughBundles):
        await world.service().create(_request(2))

    assert world.events.created == []


# --- the admission chain: open for new rules, BookingService untouched ------------------


class _PausedBuyer(errors.BookingRejected):
    """Stand-in for the FR-13 rejection, which does not exist yet."""


async def test_new_admission_rule_is_a_link_not_an_edit_of_the_service(world: World) -> None:
    """FR-13-like rule plugged in: the attempt is stopped before anything is reserved."""
    await world.offer()
    world.extra_rules = [RejectingRule(_PausedBuyer("three no-shows in a row"))]

    with pytest.raises(_PausedBuyer):
        await world.service().create(_request(1))

    assert (await world.offers.get(OfferId("o-1"))).remaining == 4  # type: ignore[union-attr]
    assert world.events.created == []


async def test_chain_order_reports_the_active_booking_before_the_cutoff(world: World) -> None:
    """Sequence diagram create-booking.mmd: AC-03.6 is checked before AC-03.5."""
    await world.offer()
    service = world.service()
    await service.create(_request(1))
    world.clock.moment = START.replace(hour=20, minute=20)

    with pytest.raises(errors.ActiveBookingExists):
        await service.create(_request(1))
