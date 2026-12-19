"""FR-14 and catalog behaviour without network services."""

from datetime import datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from redis.exceptions import ConnectionError as CacheOffline

from ostatki.adapters.http.nearby import nearby_list
from ostatki.adapters.http.schemas import OfferListOut
from ostatki.adapters.in_memory import InMemoryAccounts, InMemoryBookingRepository
from ostatki.adapters.storage import MemoryStorage
from ostatki.domain.access.model import Account, AccountId, AccountKind, Email
from ostatki.domain.booking.errors import BookingClosed, BookingNotFound, MissingReason
from ostatki.domain.booking.ids import BookingId, StaffId
from ostatki.domain.booking.model import BookingCreated, BookingStatus
from ostatki.domain.events import CANCELLED, CREATED, WITHDRAWN, Event
from ostatki.ports.events import PermanentFailure
from ostatki.services.after_commit import AfterCommit
from ostatki.services.cancellation import BakeryWithdrawal
from ostatki.services.notifications import prepare_notice
from ostatki.workers.__main__ import Notify
from tests.doubles import FixedClock, staff
from tests.unit.test_booking_model import START, WINDOW, _booking


@pytest.mark.parametrize("moment", [START, WINDOW.ends_at - timedelta(microseconds=1)])
async def test_bakery_withdrawal_preserves_reason_and_does_not_release_stock(
    moment: datetime,
) -> None:
    booking = _booking()
    repo = InMemoryBookingRepository()
    await repo.add(booking)
    events = AfterCommit()
    action = BakeryWithdrawal(repo, FixedClock(moment), events)
    with pytest.raises(BookingNotFound):
        await action.withdraw(staff("kolosok"), booking.bakery_id, BookingId("other"), "x")
    admin = staff("kolosok")
    result = await action.withdraw(admin, booking.bakery_id, booking.id, "  Sold out  ")
    assert result.status == BookingStatus.CANCELLED_BY_BAKERY
    assert result.cancellation and result.cancellation.reason == "Sold out"
    assert result.cancellation.by == admin.account_id and result.cancellation.at == moment
    with pytest.raises(BookingClosed):
        await action.withdraw(admin, booking.bakery_id, booking.id, "again")
    bus = AsyncMock()
    await events.flush(bus)
    assert bus.publish.await_args.args[0].kind == WITHDRAWN


def test_withdrawal_needs_a_reason_and_an_open_window() -> None:
    with pytest.raises(MissingReason):
        _booking().withdraw(by=StaffId("admin"), at=START, reason="  ")
    with pytest.raises(BookingClosed):
        _booking().withdraw(by=StaffId("admin"), at=WINDOW.ends_at, reason="late")


async def test_mail_uses_the_committed_recipient_and_reason_without_the_pickup_code() -> None:
    booking = _booking()
    event = Event(CREATED, booking.id)
    accounts = InMemoryAccounts()
    with pytest.raises(PermanentFailure):
        await prepare_notice(event, accounts)
    event = Event.created(BookingCreated.of(booking))
    with pytest.raises(PermanentFailure):
        await prepare_notice(event, accounts)
    await accounts.add(
        Account(AccountId(booking.buyer_id), Email("a@example.com"), AccountKind.BUYER, None)
    )
    notice = await prepare_notice(event, accounts)
    assert notice.recipient == "a@example.com" and str(booking.pickup_code) not in notice.text
    withdrawn = Event(WITHDRAWN, booking.id, payload=event.payload)
    with pytest.raises(PermanentFailure):
        await prepare_notice(withdrawn, accounts)
    withdrawn = Event(
        WITHDRAWN,
        booking.id,
        payload={**event.payload, "reason": "shortage", "withdrawn_by": "admin"},
    )
    assert "shortage" in (await prepare_notice(withdrawn, accounts)).text


@pytest.mark.parametrize("kind", [CANCELLED, "booking.unknown"])
async def test_irrelevant_kinds_are_acknowledged_without_sending(kind: str) -> None:
    sender = AsyncMock()
    await Notify(MemoryStorage(), sender)(Event(kind, "b"))
    sender.send.assert_not_awaited()


async def test_catalog_hit_does_not_require_a_database_and_miss_has_a_ttl() -> None:
    result = OfferListOut(items=[])
    cache = AsyncMock()
    cache.generation.return_value = "42"
    load = AsyncMock(return_value=result)
    args = (54.9, 73.3, 500, 10)
    cache.read.side_effect = [None, result.model_dump_json().encode(), CacheOffline(), None]
    assert await nearby_list(cache, args, 5, load) == result
    key = cache.read.await_args.args[0]
    cache.write.assert_awaited_once_with(key, result.model_dump_json().encode(), 5)
    assert await nearby_list(cache, args, 5, load) == result
    load.assert_awaited_once()
    assert await nearby_list(cache, args, 5, load) == result
    cache.write.side_effect = CacheOffline()
    assert await nearby_list(cache, args, 5, load) == result
    assert await nearby_list(None, args, 5, load) == result
    assert load.await_count == 4
