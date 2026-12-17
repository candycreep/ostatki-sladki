"""One buffer per transaction. A rolled-back session never reaches flush()."""

import structlog

from ostatki.domain.booking.model import BookingCreated
from ostatki.domain.events import Event
from ostatki.ports.events import EventBus


class AfterCommit:
    def __init__(self) -> None:
        self._pending: list[Event] = []

    async def booking_created(self, event: BookingCreated) -> None:
        self.record(Event.created(event))

    def record(self, event: Event) -> None:
        self._pending.append(event)

    async def flush(self, bus: EventBus) -> None:
        while self._pending:
            event = self._pending.pop(0)
            try:
                await bus.publish(event)
            except Exception as error:
                # The transaction has committed. Returning an error would invite a duplicate.
                structlog.get_logger().warning(
                    "event_publish_failed",
                    event_id=event.event_id,
                    kind=event.kind,
                    reason=type(error).__name__,
                )
