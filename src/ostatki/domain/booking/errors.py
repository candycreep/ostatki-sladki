"""Domain errors. They name the broken rule and carry no HTTP status codes."""

from ostatki.domain.booking.ids import BookingId, OfferId


class DomainError(Exception):
    """Base class for rule violations."""


# --- publication of an offer (FR-01) -------------------------------------------


class InvalidOffer(DomainError):
    """The offer cannot be published as described."""


class BlankTitle(InvalidOffer):
    """The bundle has no title."""


class BlankContents(InvalidOffer):
    """The bundle has no description of its contents."""


class InvalidPrice(InvalidOffer):
    """Prices break invariant И-2."""


class NonPositivePrice(InvalidPrice):
    """The reduced price is zero or negative."""


class ReducedPriceNotBelowRegular(InvalidPrice):
    """The reduced price is not lower than the regular one."""


class OfferBundleCountOutOfRange(InvalidOffer):
    """An offer holds from 1 to 50 bundles."""


class InvalidPickupWindow(InvalidOffer):
    """The pickup window breaks invariant И-3 or has already ended."""


class PickupWindowWithoutTimeZone(InvalidPickupWindow):
    """A moment without a time zone cannot be placed on the local day."""


class PickupWindowLengthOutOfRange(InvalidPickupWindow):
    """The window lasts less than 15 minutes or more than 4 hours."""


class PickupWindowSpansTwoDays(InvalidPickupWindow):
    """Start and end fall on different local days."""


class PickupWindowEnded(InvalidPickupWindow):
    """The window ends at or before the moment of publication."""


# --- booking (FR-03) ---------------------------------------------------------------


class BookingRejected(DomainError):
    """A booking cannot be created."""


class TooFewBundles(BookingRejected):
    """A booking holds at least one bundle."""


class TooManyBundles(BookingRejected):
    """A booking holds at most three bundles (И-6)."""


class OfferNotFound(BookingRejected):
    """There is no offer with this id."""

    def __init__(self, offer_id: OfferId) -> None:
        super().__init__(f"offer {offer_id} does not exist")
        self.offer_id = offer_id


class ActiveBookingExists(BookingRejected):
    """The buyer already holds a created booking on this offer (AC-03.6)."""

    def __init__(self, booking_id: BookingId) -> None:
        super().__init__(f"booking {booking_id} is already active on this offer")
        self.booking_id = booking_id


class BookingsClosed(BookingRejected):
    """Bookings close 15 minutes before the end of the pickup window (AC-03.5)."""


class NotEnoughBundles(BookingRejected):
    """Fewer bundles remain than requested (И-4)."""

    def __init__(self, available: int) -> None:
        super().__init__(f"only {available} bundles remain")
        self.available = available


class PickupCodesExhausted(BookingRejected):
    """No free pickup code after several draws: the code source is broken."""
