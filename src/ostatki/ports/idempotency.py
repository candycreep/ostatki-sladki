"""Repeat keys of POST requests (AC-01.2, AC-03.7)."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True, slots=True)
class EarlierAttempt:
    """The key was used before: with this request, and it produced this resource."""

    fingerprint: str
    resource_id: str | None


class IdempotencyKeys(Protocol):
    async def claim(
        self, owner: str, operation: str, key: str, fingerprint: str, now: datetime
    ) -> EarlierAttempt | None:
        """Take the key for this request. None — taken, go on. An earlier attempt —
        the key is in use; a concurrent first attempt is waited for, not raced."""
        ...

    async def complete(self, owner: str, operation: str, key: str, resource_id: str) -> None: ...
