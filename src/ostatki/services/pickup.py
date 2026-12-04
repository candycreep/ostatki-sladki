"""Issue by pickup code (FR-05). Knows nothing about HTTP or SQL.

Whether the staff member works in this bakery is checked before the scenario
(sign-in and rights, lab 4B); the scenario looks only among the bookings of
the bakery it is given, so a code of another bakery is «not found» (AC-05.7).
"""

from ostatki.domain.booking.errors import BookingNotFound
from ostatki.domain.booking.ids import BakeryId, StaffId
from ostatki.domain.booking.model import Booking, PickupCode
from ostatki.ports.clock import Clock
from ostatki.ports.repositories import BookingRepository


class IssueByCode:
    def __init__(self, bookings: BookingRepository, clock: Clock) -> None:
        self._bookings = bookings
        self._clock = clock

    async def issue(self, bakery_id: BakeryId, entered_code: str, staff_id: StaffId) -> Booking:
        code = PickupCode.from_input(entered_code)  # AC-05.6, before any search
        booking = await self._bookings.find_by_code(bakery_id, code)
        if booking is None:
            raise BookingNotFound(f"no booking with this code in bakery {bakery_id}")
        # AC-05.5: the repository locked the booking, so of two staff members entering
        # the same code the second one sees it issued and gets AlreadyIssued
        issued = booking.issue(by=staff_id, at=self._clock.now())
        await self._bookings.save(issued)
        return issued
