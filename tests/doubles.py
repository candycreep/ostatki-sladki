"""Hand-written test doubles. Conformance to the ports is checked by mypy, not at run time.

No unittest.mock: a MagicMock accepts any method name, so renaming a port
method would leave tests green while the code no longer works.
"""

from collections.abc import Iterable
from datetime import datetime
from zoneinfo import ZoneInfo

from ostatki.adapters.in_memory import InMemoryPickupPoints
from ostatki.adapters.storage import MemoryStorage
from ostatki.domain.access.model import AccountId, Requester, Role
from ostatki.domain.booking.ids import BakeryId
from ostatki.domain.booking.model import BookingCreated, PickupCode
from ostatki.services.admission import BookingAttempt

OMSK_ZONE = ZoneInfo("Asia/Omsk")
# Bakeries the tests publish for: their pickup points are in Omsk
TEST_BAKERIES = ("kolosok", "khlebnitsa")


def memory_storage() -> MemoryStorage:
    """Fake storage with the test bakeries located: HTTP tests need no database."""
    return MemoryStorage(
        points=InMemoryPickupPoints({BakeryId(bakery): OMSK_ZONE for bakery in TEST_BAKERIES})
    )


class FixedClock:
    """Stub: «now» is whatever the test says."""

    def __init__(self, moment: datetime) -> None:
        self.moment = moment

    def now(self) -> datetime:
        return self.moment


class SequentialIds:
    """Stub: predictable identifiers id-1, id-2, …"""

    def __init__(self) -> None:
        self._counter = 0

    def next_id(self) -> str:
        self._counter += 1
        return f"id-{self._counter}"


class ScriptedPickupCodes:
    """Stub: hands out the given codes in order — including the same code twice."""

    def __init__(self, codes: Iterable[str]) -> None:
        self._codes = iter(codes)

    def next_code(self) -> PickupCode:
        return PickupCode(next(self._codes))


class SpyBookingEvents:
    """Spy: records published events so that the test can assert on them."""

    def __init__(self) -> None:
        self.created: list[BookingCreated] = []

    async def booking_created(self, event: BookingCreated) -> None:
        self.created.append(event)


class RejectingRule:
    """Stub link of the admission chain: rejects every attempt with the given error."""

    def __init__(self, error: Exception) -> None:
        self._error = error

    async def check(self, attempt: BookingAttempt) -> None:
        raise self._error


def staff(bakery: str, role: str = "admin", account: str | None = None) -> Requester:
    """A staff member of the bakery, as an access token would describe them."""
    return Requester(
        account_id=AccountId(account or f"{role}-of-{bakery}"),
        role=Role(role),
        bakery_id=bakery,
        session_id="session-1",
    )


def buyer(account: str = "buyer-1") -> Requester:
    return Requester(AccountId(account), Role.BUYER, None, "session-1")
