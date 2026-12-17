"""Settle the incoming delivery only after the effect or a confirmed handoff."""

import asyncio
import json
import random
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from uuid import uuid4

import aio_pika
import structlog
from aio_pika.abc import AbstractExchange, AbstractIncomingMessage

from ostatki.domain.events import Event
from ostatki.ports.cache import ProcessedEvents
from ostatki.ports.events import PermanentFailure, TemporaryFailure

type Handler = Callable[[Event], Awaitable[None]]
log = structlog.get_logger()


def decode(delivery: AbstractIncomingMessage) -> Event:
    body = json.loads(delivery.body)
    if not delivery.message_id or body["event_id"] != delivery.message_id:
        raise PermanentFailure("event_id_mismatch")
    if not isinstance(body["kind"], str) or not isinstance(body["subject_id"], str):
        raise PermanentFailure("invalid_envelope")
    if delivery.type and body["kind"] != delivery.type:
        raise PermanentFailure("event_type_mismatch")
    if delivery.exchange and delivery.routing_key != body["kind"]:
        raise PermanentFailure("routing_key_mismatch")
    payload = body.get("payload", {})
    if not isinstance(payload, dict) or not all(isinstance(v, str) for v in payload.values()):
        raise PermanentFailure("invalid_payload")
    return Event(
        body["kind"],
        body["subject_id"],
        delivery.message_id,
        datetime.fromisoformat(body["occurred_at"]),
        payload,
    )


class Consumer:
    def __init__(
        self,
        name: str,
        exchange: AbstractExchange,
        marks: ProcessedEvents,
        handle: Handler,
        max_attempts: int,
    ) -> None:
        self.name = name
        self.exchange = exchange
        self.marks = marks
        self.handle = handle
        self.max_attempts = max_attempts

    async def process(self, event: Event) -> bool:
        key = f"processed:{self.name}:{event.event_id}"
        owner = uuid4().hex
        claim = await self.marks.claim(key, owner)
        if claim == "done":
            log.info("event_already_processed", consumer=self.name, event_id=event.event_id)
            return True
        if claim == "busy":
            return False
        try:
            # Less than the 20 s lease, even with separate DB and SMTP timeouts.
            async with asyncio.timeout(10):
                await self.handle(event)
            await self.marks.complete(key, owner)
        except Exception:
            await self.marks.release(key, owner)
            raise
        log.info("event_processed", consumer=self.name, kind=event.kind, event_id=event.event_id)
        return True

    async def __call__(self, delivery: AbstractIncomingMessage) -> None:
        async with delivery.process(requeue=True):
            attempt = 1
            try:
                header = delivery.headers.get("attempt", 1)
                if not isinstance(header, int) or header < 1:
                    raise PermanentFailure("invalid_attempt")
                attempt = header
                event = decode(delivery)
                handled = await self.process(event)
            except (TemporaryFailure, TimeoutError) as error:
                retry = attempt < self.max_attempts
                reason = str(error) or "processing_timeout"
            except Exception as error:
                retry = False
                reason = str(error) if isinstance(error, PermanentFailure) else type(error).__name__
            else:
                if handled:
                    return
                # Another delivery still has the lease. Do not consume a retry attempt.
                await asyncio.sleep(1)
                await self.forward(delivery, self.name, attempt, "lease_busy")
                return

            target = self.name if retry else f"{self.name}.dead"
            if retry:
                ceiling = min(8, 2 ** (attempt - 1))
                await asyncio.sleep(random.uniform(ceiling / 2, ceiling))
            await self.forward(delivery, target, attempt + int(retry), reason)

    async def forward(
        self, delivery: AbstractIncomingMessage, target: str, attempt: int, reason: str
    ) -> None:
        kind = delivery.type or delivery.routing_key or "unknown"
        copy = aio_pika.Message(
            delivery.body,
            message_id=delivery.message_id,
            type=kind,
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
            content_type="application/json",
            headers={
                "attempt": attempt,
                "kind": kind,
                "reason": reason,
                "failed_at": datetime.now(UTC).isoformat(),
            },
        )
        # Default exchange routes directly to the named queue, never to both consumers.
        await self.exchange.publish(copy, routing_key=target, mandatory=True, timeout=4)
        log.warning(
            "event_forwarded",
            target=target,
            event_id=delivery.message_id,
            attempt=attempt,
            reason=reason,
            kind=kind,
        )
