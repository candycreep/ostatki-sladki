"""Disposable nearby lists and durable, owner-checked delivery marks."""

from uuid import uuid4

from redis.asyncio import Redis
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from redis.retry import Retry

from ostatki.ports.cache import Claim
from ostatki.ports.events import TemporaryFailure

LEASE_SECONDS = 20
PROCESSED_SECONDS = 86400
GENERATION = "nearby:generation"

_CLAIM = """
local value = redis.call('get', KEYS[1])
if value == 'done' then return 2 end
if value then return 0 end
redis.call('set', KEYS[1], ARGV[1], 'EX', ARGV[2])
return 1
"""
_COMPLETE = """
if redis.call('get', KEYS[1]) ~= ARGV[1] then return 0 end
redis.call('set', KEYS[1], 'done', 'EX', ARGV[2])
return 1
"""
_RELEASE = """
if redis.call('get', KEYS[1]) ~= ARGV[1] then return 0 end
return redis.call('del', KEYS[1])
"""


def connect(url: str) -> Redis:
    return Redis.from_url(
        url, socket_timeout=0.4, socket_connect_timeout=0.4, retry=Retry(NoBackoff(), 0)
    )


class ValkeyCatalog:
    def __init__(self, client: Redis) -> None:
        self.client = client

    async def generation(self) -> str:
        value = await self.client.get(GENERATION)
        return value.decode() if value else "0"

    async def read(self, key: str) -> bytes | None:
        data: bytes | None = await self.client.get(key)
        return data

    async def write(self, key: str, data: bytes, ttl: int) -> None:
        await self.client.set(key, data, ex=ttl)

    async def invalidate(self) -> None:
        # A nearby list spans every date and radius. An old fill cannot resurrect it.
        try:
            await self.client.set(GENERATION, uuid4().hex)
        except RedisError as error:
            raise TemporaryFailure("catalog unavailable") from error


class ValkeyProcessed:
    def __init__(self, client: Redis) -> None:
        self.client = client

    async def _run(self, script: str, key: str, owner: str, ttl: int) -> int:
        try:
            return int(await self.client.execute_command("EVAL", script, 1, key, owner, ttl))
        except RedisError as error:
            raise TemporaryFailure("processing records unavailable") from error

    async def claim(self, key: str, owner: str) -> Claim:
        result = await self._run(_CLAIM, key, owner, LEASE_SECONDS)
        if result == 2:
            return "done"
        return "held" if result else "busy"

    async def complete(self, key: str, owner: str) -> None:
        if not await self._run(_COMPLETE, key, owner, PROCESSED_SECONDS):
            raise TemporaryFailure("delivery lease expired")

    async def release(self, key: str, owner: str) -> None:
        await self._run(_RELEASE, key, owner, 0)
