"""A repeated POST with the same key returns the first result (AC-01.2, AC-03.7)."""

import hashlib
import json
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any

from ostatki.domain.access.errors import IdempotencyKeyReused
from ostatki.ports.idempotency import IdempotencyKeys


def fingerprint(operation: str, request: dict[str, Any]) -> str:
    """The same request gives the same print, whatever the order of fields."""
    canonical = json.dumps([operation, request], sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()


async def once[T](
    keys: IdempotencyKeys,
    *,
    owner: str,
    operation: str,
    key: str | None,
    request: dict[str, Any],
    now: datetime,
    perform: Callable[[], Awaitable[T]],
    load: Callable[[str], Awaitable[T | None]],
    identify: Callable[[T], str],
) -> tuple[T, bool]:
    """(result, created). Without a key every request is new.

    The key is claimed in the same transaction as the work: a second request with the
    key waits for the first and sees its result; if the first fails, its claim goes
    with it and the repeat does the work.
    """
    if key is None:
        return await perform(), True
    print_ = fingerprint(operation, request)
    earlier = await keys.claim(owner, operation, key, print_, now)
    if earlier is not None:
        if earlier.fingerprint != print_:
            raise IdempotencyKeyReused(f"key {key} was used with another request")
        if earlier.resource_id is not None:
            found = await load(earlier.resource_id)
            if found is not None:
                return found, False
    result = await perform()
    await keys.complete(owner, operation, key, identify(result))
    return result, True
