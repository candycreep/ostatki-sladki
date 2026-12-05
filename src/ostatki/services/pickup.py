"""Issue by pickup code (FR-05). Knows nothing about HTTP or SQL.

The staff member must work in this bakery: another bakery looks absent (NFR-02).
The scenario looks only among the bookings of the bakery, so a code of another
bakery is «not found» (AC-05.7).
"""

from ostatki.domain.access.model import Requester
from ostatki.domain.booking.errors import BookingNotFound
from ostatki.domain.booking.ids import BakeryId
from ostatki.domain.booking.model import Booking, PickupCode
from ostatki.ports.clock import Clock
from ostatki.ports.repositories import BookingRepository
from ostatki.services.access import require_staff_of


class IssueByCode:
    def __init__(self, bookings: BookingRepository, clock: Clock) -> None:
        self._bookings = bookings
        self._clock = clock

    async def issue(self, bakery_id: BakeryId, entered_code: str, requester: Requester) -> Booking:
        staff_id = require_staff_of(requester, bakery_id)
        code = PickupCode.from_input(entered_code)  # AC-05.6, before any search
        booking = await self._bookings.find_by_code(bakery_id, code)
        if booking is None:
            raise BookingNotFound(f"no booking with this code in bakery {bakery_id}")
        # AC-05.5: the repository locked the booking, so of two staff members entering
        # the same code the second one sees it issued and gets AlreadyIssued
        issued = booking.issue(by=staff_id, at=self._clock.now())
        await self._bookings.save(issued)
        return issued
