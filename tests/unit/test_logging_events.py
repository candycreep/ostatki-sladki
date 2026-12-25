"""The structured-log adapter of BookingEvents: what goes out and what does not (NFR-05)."""

import io
import json
from datetime import datetime, timedelta, timezone

from ostatki.adapters.logging_events import LoggingBookingEvents
from ostatki.domain.booking.ids import BakeryId, BookingId, BuyerId, OfferId
from ostatki.domain.booking.model import BookingCreated
from ostatki.logging import configure_logging

ENDS = datetime(2030, 10, 14, 20, 30, tzinfo=timezone(timedelta(hours=6)))


async def test_booking_created_becomes_one_json_record_with_ids_only() -> None:
    stream = io.StringIO()
    configure_logging("info", "production", stream=stream)

    await LoggingBookingEvents().booking_created(
        BookingCreated(
            booking_id=BookingId("b-1"),
            offer_id=OfferId("o-1"),
            bakery_id=BakeryId("kolosok"),
            buyer_id=BuyerId("buyer-1"),
            bundle_count=2,
            pickup_ends_at=ENDS,
            pickup_starts_at=ENDS - timedelta(hours=1),
        )
    )

    record = json.loads(stream.getvalue())
    assert record["event"] == "booking_created"
    assert record["booking_id"] == "b-1"
    assert record["pickup_ends_at"] == "2030-10-14T20:30:00+06:00"
    assert "pickup_code" not in record
