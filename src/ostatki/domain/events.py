"""Public event envelope. Personal data and pickup codes stay in storage."""

from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from uuid import uuid4

from ostatki.domain.booking.model import Booking, BookingCreated

CREATED = "booking.created"
CANCELLED = "booking.cancelled"
WITHDRAWN = "booking.withdrawn"
PUBLISHED = "offer.published"
CATALOG_EVENTS = (CREATED, CANCELLED, WITHDRAWN, PUBLISHED)


@dataclass(frozen=True, slots=True)
class BookingCancelled:
    booking_id: str
    offer_id: str
    bakery_id: str
    buyer_id: str
    pickup_starts_at: str
    pickup_ends_at: str

    @classmethod
    def of(cls, booking: Booking) -> "BookingCancelled":
        return cls(
            booking.id,
            booking.offer_id,
            booking.bakery_id,
            booking.buyer_id,
            booking.window.starts_at.isoformat(),
            booking.window.ends_at.isoformat(),
        )


@dataclass(frozen=True, slots=True)
class BookingWithdrawn:
    booking: BookingCancelled
    reason: str
    withdrawn_by: str

    def event(self) -> "Event":
        details = asdict(self.booking)
        details.update(reason=self.reason, withdrawn_by=self.withdrawn_by)
        return Event(WITHDRAWN, self.booking.booking_id, payload=details)


@dataclass(frozen=True, slots=True)
class Event:
    kind: str
    subject_id: str
    event_id: str = field(default_factory=lambda: str(uuid4()))
    occurred_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    payload: dict[str, str] = field(default_factory=dict)

    @classmethod
    def created(cls, booking: BookingCreated) -> "Event":
        return cls(
            CREATED,
            booking.booking_id,
            payload={
                "booking_id": booking.booking_id,
                "buyer_id": booking.buyer_id,
                "offer_id": booking.offer_id,
                "bakery_id": booking.bakery_id,
                "pickup_starts_at": booking.pickup_starts_at.isoformat(),
                "pickup_ends_at": booking.pickup_ends_at.isoformat(),
                "bundle_count": str(booking.bundle_count),
            },
        )
