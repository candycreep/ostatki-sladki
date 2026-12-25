"""Real broker and cache in an isolated Compose project, with no running worker."""

import asyncio
import os
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import aio_pika
import pytest
from aio_pika.abc import AbstractChannel, AbstractIncomingMessage, AbstractQueue

from ostatki.adapters.rabbit import INVALIDATE, NOTIFY, RabbitPublisher, message, topology
from ostatki.adapters.valkey import ValkeyCatalog, ValkeyProcessed, connect
from ostatki.domain.events import CANCELLED, CREATED, PUBLISHED, WITHDRAWN, Event
from ostatki.ports.events import PermanentFailure, TemporaryFailure
from ostatki.workers.consumer import Consumer

pytestmark = pytest.mark.skipif(
    not os.getenv("TEST_BROKER_URL"), reason="requires isolated broker and cache (async CI job)"
)


@pytest.fixture
async def channel() -> AsyncIterator[AbstractChannel]:
    async with (
        await aio_pika.connect(os.environ["TEST_BROKER_URL"]) as connection,
        connection.channel(publisher_confirms=True, on_return_raises=True) as ch,
    ):
        await topology(ch)
        yield ch


@pytest.fixture
async def marks() -> AsyncIterator[ValkeyProcessed]:
    client = connect(os.environ["TEST_CACHE_URL"])
    try:
        yield ValkeyProcessed(client)
    finally:
        await client.aclose()


async def take(queue: AbstractQueue) -> AbstractIncomingMessage:
    async with asyncio.timeout(6):
        while True:
            item = await queue.get(fail=False)
            if item:
                return item
            await asyncio.sleep(0.05)


async def test_failed_processing_is_retried_not_deduplicated(
    channel: AbstractChannel, marks: ValkeyProcessed
) -> None:
    event = Event(CREATED, str(uuid4()))
    calls = []

    async def transient(received: Event) -> None:
        calls.append(received)
        if len(calls) == 1:
            raise TemporaryFailure("smtp_unavailable")

    queue = await channel.get_queue(NOTIFY)
    cache_queue = await channel.get_queue(INVALIDATE)
    consumer = Consumer(NOTIFY, channel.default_exchange, marks, transient, 3)
    publisher = RabbitPublisher(os.environ["TEST_BROKER_URL"])
    try:
        await publisher.publish(event)
        await consumer(await take(queue))
        retry = await take(queue)
        assert retry.headers["attempt"] == 2
        await consumer(retry)
        await publisher.publish(event)
        await consumer(await take(queue))
        assert calls == [event, event]
        # Two original publications; the private retry never entered the cache queue.
        for _ in range(2):
            other = await take(cache_queue)
            assert other.message_id == event.event_id
            await other.ack()
        assert await cache_queue.get(fail=False) is None
    finally:
        await publisher.close()


@pytest.mark.parametrize(
    ("failure", "attempts"),
    [(TemporaryFailure("smtp_unavailable"), 3), (PermanentFailure("recipient_refused"), 1)],
    ids=["temporary-exhausts-attempts", "permanent-at-once"],
)
async def test_dead_letter_keeps_the_event_and_the_diagnosis(
    channel: AbstractChannel, marks: ValkeyProcessed, failure: Exception, attempts: int
) -> None:
    """What the operator needs to investigate survives in the queue of the failed consumer only."""
    event = Event(CREATED, str(uuid4()), payload={"bundle_count": "2"})
    calls = []

    async def fail(received: Event) -> None:
        calls.append(received)
        raise failure

    queue = await channel.get_queue(NOTIFY)
    dead = await channel.get_queue(f"{NOTIFY}.dead")
    cache_queue = await channel.get_queue(INVALIDATE)
    cache_dead = await channel.get_queue(f"{INVALIDATE}.dead")
    consumer = Consumer(NOTIFY, channel.default_exchange, marks, fail, 3)
    publisher = RabbitPublisher(os.environ["TEST_BROKER_URL"])
    started = datetime.now(UTC)
    try:
        await publisher.publish(event)
    finally:
        await publisher.close()

    for _ in range(attempts):
        await consumer(await take(queue))
    letter = await take(dead)
    await letter.ack()
    original = await take(cache_queue)
    await original.ack()

    assert calls == [event] * attempts
    assert letter.message_id == original.message_id == event.event_id
    assert letter.body == original.body == message(event).body
    assert letter.headers["attempt"] == attempts
    assert letter.headers["kind"] == CREATED
    assert letter.headers["reason"] == str(failure)
    failed_at = datetime.fromisoformat(str(letter.headers["failed_at"]))
    assert failed_at.utcoffset() == timedelta(0)
    assert started <= failed_at <= datetime.now(UTC)
    for drained in (queue, dead, cache_queue, cache_dead):
        assert await drained.get(fail=False) is None


async def test_crash_mid_processing_does_not_lose_the_event(
    channel: AbstractChannel, marks: ValkeyProcessed
) -> None:
    event = Event(WITHDRAWN, str(uuid4()))
    await channel.default_exchange.publish(message(event), routing_key=NOTIFY)
    key = f"processed:{NOTIFY}:{event.event_id}"
    # A separate channel takes the message and dies after claiming, before ACK.
    async with await aio_pika.connect(os.environ["TEST_BROKER_URL"]) as connection:
        lost = await connection.channel()
        received = await take(await lost.get_queue(NOTIFY))
        assert received.message_id == event.event_id
        assert await marks.claim(key, "crashed") == "held"
    effects = []

    async def deliver(item: Event) -> None:
        effects.append(item.event_id)

    consumer = Consumer(NOTIFY, channel.default_exchange, marks, deliver, 3)
    queue = await channel.get_queue(NOTIFY)
    redelivery = await take(queue)
    assert redelivery.redelivered
    await consumer(redelivery)
    assert effects == []
    # Shorten just this lease to exercise real expiry without waiting twenty seconds.
    await marks.client.pexpire(key, 1)
    async with asyncio.timeout(3):
        while await marks.client.exists(key):
            await asyncio.sleep(0.01)
    deferred = await take(queue)
    assert deferred.headers["attempt"] == 1
    await consumer(deferred)
    assert effects == [event.event_id]
    assert await marks.claim(key, "duplicate") == "done"


async def test_processing_records_are_atomic_and_owner_checked(marks: ValkeyProcessed) -> None:
    key = f"processed:test:{uuid4()}"
    claims = await asyncio.gather(*(marks.claim(key, str(i)) for i in range(8)))
    assert claims.count("held") == 1 and claims.count("busy") == 7
    await marks.release(key, "outsider")
    with pytest.raises(TemporaryFailure):
        await marks.complete(key, "outsider")
    await marks.complete(key, str(claims.index("held")))
    assert await marks.claim(key, "later") == "done"


async def test_catalog_changes_get_independent_delivery_and_bust_all_searches(
    channel: AbstractChannel, marks: ValkeyProcessed
) -> None:
    cache = ValkeyCatalog(marks.client)
    publisher = RabbitPublisher(os.environ["TEST_BROKER_URL"])
    queue = await channel.get_queue(INVALIDATE)
    notices = await channel.get_queue(NOTIFY)

    async def invalidate(event: Event) -> None:
        await cache.invalidate()

    consumer = Consumer(INVALIDATE, channel.default_exchange, marks, invalidate, 3)
    try:
        for kind in (PUBLISHED, CREATED, CANCELLED, WITHDRAWN):
            before = await cache.generation()
            await cache.write(f"nearby:{before}:query", b"old", 5)
            event = Event(kind, str(uuid4()))
            await publisher.publish(event)
            await consumer(await take(queue))
            after = await cache.generation()
            assert after != before and await cache.read(f"nearby:{after}:query") is None
            if kind != PUBLISHED:
                notice = await take(notices)
                assert notice.message_id == event.event_id
                await notice.ack()
    finally:
        await publisher.close()
