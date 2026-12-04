"""Scenario rules: they need the current moment, so it is an argument, not a clock call."""

from datetime import datetime

from ostatki.domain.booking.errors import BookingsClosed, PickupWindowEnded
from ostatki.domain.booking.model import Offer, PickupWindow


def require_window_not_ended(window: PickupWindow, now: datetime) -> None:
    """AC-01.5: an offer whose window is over cannot be published."""
    if window.has_ended_at(now):
        raise PickupWindowEnded("window ends before the moment of publication")


def require_accepting_bookings(offer: Offer, now: datetime) -> None:
    """AC-03.5: bookings close 15 minutes before the end of the window."""
    if not offer.accepts_bookings_at(now):
        raise BookingsClosed(f"bookings closed at {offer.window.booking_cutoff.isoformat()}")
