"""Source of pickup codes."""

from typing import Protocol

from ostatki.domain.booking.model import PickupCode


class PickupCodeGenerator(Protocol):
    def next_code(self) -> PickupCode: ...
