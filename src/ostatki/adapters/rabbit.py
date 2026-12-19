"""RabbitMQ topology shared by the API and the worker, in either startup order."""

import asyncio
import json
from dataclasses import asdict

import aio_pika
from aio_pika.abc import AbstractChannel, AbstractConnection, AbstractExchange, AbstractQueue

from ostatki.domain.events import CATALOG_EVENTS, Event

EXCHANGE = "ostatki.events"
NOTIFY = "ostatki.notifications"
INVALIDATE = "ostatki.invalidate"


async def topology(channel: AbstractChannel) -> tuple[AbstractExchange, list[AbstractQueue]]:
    exchange = await channel.declare_exchange(EXCHANGE, aio_pika.ExchangeType.TOPIC, durable=True)
    queues = []
    for name in (NOTIFY, INVALIDATE):
        queue = await channel.declare_queue(name, durable=True)
        await channel.declare_queue(f"{name}.dead", durable=True)
        keys = ("booking.*",) if name == NOTIFY else CATALOG_EVENTS
        for key in keys:
            await queue.bind(exchange, routing_key=key)
        queues.append(queue)
    return exchange, queues


def message(event: Event) -> aio_pika.Message:
    return aio_pika.Message(
        json.dumps(asdict(event), default=str).encode(),
        message_id=event.event_id,
        type=event.kind,
        delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
        content_type="application/json",
    )


class RabbitPublisher:
    """Connect lazily so broker downtime never prevents API startup."""

    def __init__(self, url: str) -> None:
        self.url = url
        self._connection: AbstractConnection | None = None
        self._channel: AbstractChannel | None = None
        self._exchange: AbstractExchange | None = None
        self._lock = asyncio.Lock()

    async def _get_exchange(self) -> AbstractExchange:
        async with self._lock:
            if self._connection is None or self._connection.is_closed:
                self._connection = await aio_pika.connect(self.url, timeout=1)
                self._exchange = None
            if self._exchange is None or self._channel is None or self._channel.is_closed:
                channel = await self._connection.channel(
                    publisher_confirms=True, on_return_raises=True
                )
                self._channel = channel
                self._exchange, _ = await topology(channel)
            return self._exchange

    async def publish(self, event: Event) -> None:
        async with asyncio.timeout(2):
            exchange = await self._get_exchange()
            await exchange.publish(message(event), routing_key=event.kind, mandatory=True)

    async def close(self) -> None:
        if self._connection is not None:
            await self._connection.close()
