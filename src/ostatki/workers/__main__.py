"""Run with python -m ostatki.workers. The API and worker use the same image."""

import asyncio
import signal

import aio_pika
import structlog

from ostatki.adapters.postgres.db import create_pool
from ostatki.adapters.rabbit import NOTIFY, topology
from ostatki.adapters.smtp import SmtpNotices
from ostatki.adapters.storage import PostgresStorage, Storage
from ostatki.adapters.valkey import ValkeyCatalog, ValkeyProcessed, connect
from ostatki.config import Settings, get_settings
from ostatki.domain.errors import StorageUnavailable
from ostatki.domain.events import CATALOG_EVENTS, CREATED, WITHDRAWN, Event
from ostatki.logging import configure_logging
from ostatki.ports.events import Notices, TemporaryFailure
from ostatki.services.notifications import prepare_notice
from ostatki.workers.consumer import Consumer


class Notify:
    def __init__(self, storage: Storage, sender: Notices) -> None:
        self.storage = storage
        self.sender = sender

    async def __call__(self, event: Event) -> None:
        if event.kind not in (CREATED, WITHDRAWN):
            structlog.get_logger().info("event_kind_not_notified", kind=event.kind)
            return
        try:
            async with self.storage.session() as repos:
                notice = await prepare_notice(event, repos.accounts)
        except StorageUnavailable as error:
            raise TemporaryFailure("database_unavailable") from error
        await self.sender.send(notice.recipient, notice.subject, notice.text, event.event_id)


async def run(settings: Settings, stop: asyncio.Event) -> None:
    pool = await create_pool(str(settings.database_url))
    client = connect(str(settings.cache_url))
    cache = ValkeyCatalog(client)
    marks = ValkeyProcessed(client)
    notify = Notify(PostgresStorage(pool), SmtpNotices(settings.smtp_host, settings.smtp_port))

    async def invalidate(event: Event) -> None:
        if event.kind in CATALOG_EVENTS:
            await cache.invalidate()

    try:
        async with await aio_pika.connect_robust(str(settings.broker_url)) as connection:
            channel = await connection.channel(publisher_confirms=True, on_return_raises=True)
            await channel.set_qos(prefetch_count=settings.prefetch)
            _, queues = await topology(channel)
            consumers = []
            for queue in queues:
                callback = Consumer(
                    queue.name,
                    channel.default_exchange,
                    marks,
                    notify if queue.name == NOTIFY else invalidate,
                    settings.max_attempts,
                )
                consumers.append((queue, await queue.consume(callback)))
            structlog.get_logger().info("worker_ready")
            await stop.wait()
            for queue, tag in consumers:
                await queue.cancel(tag, timeout=3)
            # Closing the channel returns outstanding unacked deliveries to the broker.
    finally:
        await client.aclose()
        await pool.close()


async def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level, settings.environment)
    stop = asyncio.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        asyncio.get_running_loop().add_signal_handler(sig, stop.set)
    await run(settings, stop)


if __name__ == "__main__":
    asyncio.run(main())
