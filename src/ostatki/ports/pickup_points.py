"""What the booking context needs to know about a pickup point of the bakeries context.

Contexts exchange values, not imports (ADR-0003): the answer is a time zone,
not a PickupPoint object of the other context.
"""

from typing import Protocol
from zoneinfo import ZoneInfo

from ostatki.domain.booking.ids import BakeryId


class PickupPoints(Protocol):
    async def time_zone_of(self, bakery_id: BakeryId) -> ZoneInfo | None:
        """Time zone of the bakery's pickup point; None for an unknown bakery or one
        without a located point — such a bakery does not publish (И-13)."""
        ...
