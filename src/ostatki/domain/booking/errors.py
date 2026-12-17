"""Domain errors. They name the broken rule and carry no HTTP status codes."""

from datetime import datetime

from ostatki.domain.booking.ids import BakeryId, BookingId, OfferId
from ostatki.domain.errors import DomainError

__all__ = ["DomainError"]  # the base is shared with the other contexts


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


class UnknownBakery(InvalidOffer):
    """No such bakery, or it has no pickup point and cannot publish (И-13)."""

    def __init__(self, bakery_id: BakeryId) -> None:
        super().__init__(f"bakery {bakery_id} cannot publish offers")
        self.bakery_id = bakery_id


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


class UnknownBuyer(BookingRejected):
    """The buyer has no account. Until sign-in (lab 4B) the buyer comes in the request."""


# --- an existing booking: issue (FR-05), cancellation (FR-06) ----------------------


class BookingNotFound(DomainError):
    """No such booking — or it is someone else's: the answer is the same (NFR-02)."""


class BookingClosed(DomainError):
    """The booking is in a final state: issued, not collected or cancelled (AC-06.3)."""

    def __init__(self, status: str) -> None:
        super().__init__(f"booking is {status}")
        self.status = status


class InvalidPickupCode(DomainError):
    """The entered code is not 6 characters of the allowed alphabet (AC-05.6)."""


class IssueRejected(DomainError):
    """The bundles of this booking cannot be handed over now."""


class AlreadyIssued(IssueRejected):
    """The booking was issued already (AC-05.2, AC-05.5)."""

    def __init__(self, issued_at: datetime) -> None:
        super().__init__(f"issued at {issued_at.isoformat()}")
        self.issued_at = issued_at


class PickupNotStarted(IssueRejected):
    """The pickup window has not started yet (AC-05.4)."""

    def __init__(self, starts_at: datetime) -> None:
        super().__init__(f"pickup starts at {starts_at.isoformat()}")
        self.starts_at = starts_at


class BookingNotCollected(IssueRejected):
    """The window is over: the booking is «not collected» (AC-05.3, FR-07)."""


class CancellationRejected(DomainError):
    """The buyer cannot cancel this booking."""


class CancellationTooLate(CancellationRejected):
    """The pickup window has started (AC-06.2)."""

    def __init__(self, ends_at: datetime) -> None:
        super().__init__(f"the window has started; not collected from {ends_at.isoformat()}")
        self.ends_at = ends_at


# --- lab 4B: several broken fields at once, a bakery that is not one's own ---------------


class InvalidOfferFields(InvalidOffer):
    """Every rule the offer breaks, not only the first one (AC-01.5)."""

    def __init__(self, problems: "tuple[InvalidOffer, ...]") -> None:
        super().__init__("; ".join(str(p) for p in problems))
        self.problems = problems


class BakeryNotFound(DomainError):
    """No such bakery for this requester — or it is another bakery: the answer is
    the same (NFR-02, AC-01.6, AC-04.6)."""


class InvalidCursor(DomainError):
    """The page cursor was not produced by this API, or was damaged."""


class PlaceNotFound(DomainError):
    """The address is not recognised (AC-02.4)."""


class PlacesUnavailable(DomainError):
    """The address service does not answer."""


class MissingReason(DomainError):
    """The bakery must tell the buyer why the booking was withdrawn."""
