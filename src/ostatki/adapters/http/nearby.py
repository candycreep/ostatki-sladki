"""Cache the public list only. Neither a hit nor a miss shares a user's data."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from hashlib import sha256

import structlog
from redis.exceptions import RedisError

from ostatki.adapters.http.schemas import OfferListOut
from ostatki.ports.cache import CatalogCache


async def nearby_list(
    cache: CatalogCache | None,
    parameters: tuple[float, float, int | None, int],
    ttl: int,
    load: Callable[[], Awaitable[OfferListOut]],
) -> OfferListOut:
    if cache is None:
        return await load()
    log = structlog.get_logger()
    try:
        generation = await cache.generation()
        digest = sha256(repr(parameters).encode()).hexdigest()
        key = f"nearby:{generation}:{digest}"
        data = await cache.read(key)
        if data is not None:
            result = OfferListOut.model_validate_json(data)
            log.info("nearby_cache_hit")
            return result
    except (RedisError, ValueError) as error:
        log.warning("nearby_cache_unavailable", reason=type(error).__name__)
        return await load()

    result = await load()
    now = datetime.now(UTC)
    # Never keep an offer beyond the end of its pickup window.
    if result.items:
        earliest = min(item.offer.pickup_ends_at for item in result.items)
        ttl = min(ttl, int((earliest - now).total_seconds()))
    if ttl > 0:
        try:
            await cache.write(key, result.model_dump_json().encode(), ttl)
        except RedisError as error:
            log.warning("nearby_cache_write_failed", reason=type(error).__name__)
    return result
