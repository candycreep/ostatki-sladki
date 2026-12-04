"""Adapter: the BookingEvents port on top of the structured log.

Until the broker arrives (lab 6A) an event becomes one log record. The
adapter decides which fields go out; the pickup code is not among them
(NFR-05). In lab 6A an adapter over the broker replaces this one, and
the scenario does not change.
"""

import structlog

from ostatki.domain.booking.model import BookingCreated


class LoggingBookingEvents:
    async def booking_created(self, event: BookingCreated) -> None:
        structlog.get_logger().info(
            "booking_created",
            booking_id=event.booking_id,
            offer_id=event.offer_id,
            bakery_id=event.bakery_id,
            buyer_id=event.buyer_id,
            bundle_count=event.bundle_count,
            pickup_ends_at=event.pickup_ends_at.isoformat(),
        )
