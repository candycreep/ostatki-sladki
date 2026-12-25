"""Delivery guarantees independent of the transport and of wall-clock time."""

from contextlib import nullcontext
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aio_pika.abc import AbstractIncomingMessage
from aiosmtplib.errors import SMTPRecipientRefused, SMTPRecipientsRefused, SMTPResponseException
from redis.exceptions import ConnectionError as CacheOffline

from ostatki.adapters.rabbit import INVALIDATE, NOTIFY, RabbitPublisher, message
from ostatki.adapters.smtp import SmtpNotices
from ostatki.adapters.valkey import ValkeyProcessed
from ostatki.domain.events import CANCELLED, CREATED, PUBLISHED, WITHDRAWN, Event
from ostatki.ports.events import PermanentFailure, TemporaryFailure
from ostatki.services.after_commit import AfterCommit
from ostatki.workers.consumer import Consumer


def delivery(event: Event) -> MagicMock:
    incoming = MagicMock(spec=AbstractIncomingMessage)
    incoming.process.return_value = nullcontext()
    incoming.body = message(event).body
    incoming.message_id = event.event_id
    incoming.type = event.kind
    incoming.exchange = "ostatki.events"
    incoming.routing_key = event.kind
    incoming.headers = {}
    return incoming


@pytest.mark.parametrize("claim", ["held", "busy", "done"])
async def test_duplicate_waits_for_the_owner_or_skips_after_success(claim: str) -> None:
    marks, handler, exchange = AsyncMock(), AsyncMock(), AsyncMock()
    marks.claim.return_value = claim
    incoming = delivery(Event(CREATED, "b1"))
    consumer = Consumer(NOTIFY, exchange, marks, handler, 3)
    with patch("ostatki.workers.consumer.asyncio.sleep", new_callable=AsyncMock):
        await consumer(incoming)
    assert handler.await_count == marks.complete.await_count == int(claim == "held")
    if claim == "busy":
        assert exchange.publish.await_args.kwargs["routing_key"] == NOTIFY
        assert exchange.publish.await_args.args[0].headers["attempt"] == 1
    else:
        exchange.publish.assert_not_awaited()


@pytest.mark.parametrize(
    ("failure", "attempt", "target"),
    [
        (TemporaryFailure("offline"), 1, NOTIFY),
        (TimeoutError(), 3, NOTIFY + ".dead"),
        (PermanentFailure("invalid"), 1, NOTIFY + ".dead"),
        (RuntimeError(), 1, NOTIFY + ".dead"),
    ],
)
async def test_failure_releases_lease_and_routes_to_consumer_only(
    failure: Exception, attempt: int, target: str
) -> None:
    marks, exchange = AsyncMock(), AsyncMock()
    marks.claim.return_value = "held"
    event = Event(WITHDRAWN, "b1")
    incoming = delivery(event)
    incoming.headers = {"attempt": attempt}
    consumer = Consumer(NOTIFY, exchange, marks, AsyncMock(side_effect=failure), 3)
    with patch("ostatki.workers.consumer.asyncio.sleep", new_callable=AsyncMock):
        await consumer(incoming)
    marks.release.assert_awaited_once_with(*marks.claim.await_args.args)
    marks.complete.assert_not_awaited()
    sent = exchange.publish.await_args
    assert sent.kwargs["routing_key"] == target
    copy = sent.args[0]
    assert copy.message_id == event.event_id
    assert copy.headers["attempt"] == (2 if target == NOTIFY else attempt)
    assert (
        copy.headers["kind"] == event.kind and copy.headers["reason"] and copy.headers["failed_at"]
    )


@pytest.mark.parametrize("broken", ["attempt", "identity", "payload"])
async def test_bad_envelope_is_quarantined_without_claiming_it(broken: str) -> None:
    incoming = delivery(Event(CREATED, "b1"))
    if broken == "attempt":
        incoming.headers = {"attempt": -1}
    elif broken == "identity":
        incoming.message_id = None
    else:
        incoming.body = message(Event(CREATED, 123, incoming.message_id)).body  # type: ignore[arg-type]
    marks, exchange = AsyncMock(), AsyncMock()
    await Consumer(NOTIFY, exchange, marks, AsyncMock(), 3)(incoming)
    assert exchange.publish.await_args.kwargs["routing_key"] == NOTIFY + ".dead"
    marks.claim.assert_not_awaited()


async def test_unconfirmed_retry_does_not_acknowledge_the_original() -> None:
    incoming = delivery(Event(CREATED, "b1"))
    exchange = AsyncMock()
    exchange.publish.side_effect = ConnectionError()
    marks = AsyncMock()
    marks.claim.side_effect = TemporaryFailure("offline")
    with pytest.raises(ConnectionError):
        await Consumer(NOTIFY, exchange, marks, AsyncMock(), 1)(incoming)
    incoming.process.assert_called_once_with(requeue=True)


async def test_lease_ownership_and_failure_are_distinct() -> None:
    client = AsyncMock()
    client.execute_command.side_effect = [1, 0, 2, 0, 1, CacheOffline()]
    marks = ValkeyProcessed(client)
    assert await marks.claim("key", "a") == "held"
    assert await marks.claim("key", "b") == "busy"
    assert await marks.claim("key", "c") == "done"
    with pytest.raises(TemporaryFailure):
        await marks.complete("key", "expired")
    await marks.complete("key", "a")
    with pytest.raises(TemporaryFailure):
        await marks.claim("key", "d")


async def test_api_declares_both_consumers_even_if_the_worker_is_down() -> None:
    connection, channel = AsyncMock(), AsyncMock()
    connection.is_closed = channel.is_closed = False
    connection.channel.return_value = channel
    queue1, queue2 = AsyncMock(), AsyncMock()
    channel.declare_queue.side_effect = [queue1, AsyncMock(), queue2, AsyncMock()]
    publisher = RabbitPublisher("amqp://unused")
    with patch("ostatki.adapters.rabbit.aio_pika.connect", return_value=connection) as connect:
        await publisher.close()
        for kind in (CREATED, CANCELLED):
            await publisher.publish(Event(kind, "b1"))
        await publisher.close()
    connect.assert_awaited_once()
    assert connection.channel.await_args.kwargs["publisher_confirms"]
    assert all(call.kwargs["durable"] for call in channel.declare_queue.await_args_list)
    assert channel.declare_queue.await_args_list[2].args == (INVALIDATE,)
    keys = {call.kwargs["routing_key"] for call in queue2.bind.await_args_list}
    assert keys == {CREATED, CANCELLED, WITHDRAWN, PUBLISHED}
    assert channel.declare_exchange.return_value.publish.await_count == 2


async def test_publish_failure_does_not_reverse_an_already_committed_booking() -> None:
    bus = AsyncMock()
    bus.publish.side_effect = OSError()
    buffer = AfterCommit()
    buffer.record(Event(CREATED, "b"))
    bus.publish.assert_not_awaited()
    await buffer.flush(bus)
    await buffer.flush(bus)
    bus.publish.assert_awaited_once()


async def test_dedup_store_outage_defers_delivery_without_calling_the_handler() -> None:
    marks, exchange, handler = AsyncMock(), AsyncMock(), AsyncMock()
    marks.claim.side_effect = TemporaryFailure("processing records unavailable")
    event = Event(CREATED, "b")
    with patch("ostatki.workers.consumer.asyncio.sleep", new_callable=AsyncMock):
        await Consumer(NOTIFY, exchange, marks, handler, 3)(delivery(event))
    handler.assert_not_awaited()
    sent = exchange.publish.await_args
    assert sent.kwargs["routing_key"] == NOTIFY
    assert sent.args[0].headers["attempt"] == 2


async def test_rolled_back_session_discards_the_buffer() -> None:
    from fastapi import Request

    from ostatki.adapters.http.dependencies import get_repositories
    from tests.doubles import memory_storage

    request = MagicMock(spec=Request)
    request.app.state.storage = memory_storage()
    request.app.state.bus = AsyncMock()
    session = get_repositories(request)
    repositories = await anext(session)
    repositories.events.record(Event(CREATED, "rollback"))
    with pytest.raises(RuntimeError, match="rollback"):
        await session.athrow(RuntimeError("rollback"))
    request.app.state.bus.publish.assert_not_awaited()


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (SMTPResponseException(450, "mailbox busy"), TemporaryFailure),
        (SMTPResponseException(550, "rejected"), PermanentFailure),
        (
            SMTPRecipientsRefused([SMTPRecipientRefused(451, "busy", "a@example.org")]),
            TemporaryFailure,
        ),
        (
            SMTPRecipientsRefused([SMTPRecipientRefused(550, "unknown", "a@example.org")]),
            PermanentFailure,
        ),
        (ConnectionError(), TemporaryFailure),
    ],
)
async def test_smtp_classifies_temporary_and_permanent_refusals(
    error: Exception, expected: type[Exception]
) -> None:
    with patch("ostatki.adapters.smtp.aiosmtplib.send", side_effect=error), pytest.raises(expected):
        await SmtpNotices("mailpit", 1025).send("a@example.org", "subject", "body", "event-1")
