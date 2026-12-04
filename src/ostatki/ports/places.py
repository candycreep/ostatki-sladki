"""Coordinates by address: an external service (FR-02; conflict K-1 of the requirements)."""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class Place:
    address: str
    latitude: float
    longitude: float


class Places(Protocol):
    async def find(self, query: str) -> Place | None:
        """None — the address is not recognised. PlacesUnavailable — the service is down."""
        ...
