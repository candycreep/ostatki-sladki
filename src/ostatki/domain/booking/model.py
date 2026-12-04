"""Aggregates Offer and Booking with their values, as in docs/domain/aggregates.md.

Names come from docs/domain/ubiquitous-language.md. Invariants are checked
when an object is built: an object that breaks one cannot exist.
"""

import string
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import StrEnum

from ostatki.domain.booking.errors import (
    BlankContents,
    BlankTitle,
    NonPositivePrice,
    NotEnoughBundles,
    OfferBundleCountOutOfRange,
    PickupWindowLengthOutOfRange,
    PickupWindowSpansTwoDays,
    PickupWindowWithoutTimeZone,
    ReducedPriceNotBelowRegular,
    TooFewBundles,
    TooManyBundles,
)
from ostatki.domain.booking.ids import BakeryId, BookingId, BuyerId, OfferId

MIN_PICKUP_WINDOW = timedelta(minutes=15)
MAX_PICKUP_WINDOW = timedelta(hours=4)
BOOKING_CUTOFF_BEFORE_END = timedelta(minutes=15)
MAX_BUNDLES_PER_OFFER = 50
MAX_BUNDLES_PER_BOOKING = 3

# NFR-03: 23 letters and 8 digits; 0, O, 1, I and L are confused by ear and by eye
PICKUP_CODE_ALPHABET = "".join(
    c for c in string.ascii_uppercase + string.digits if c not in "0O1IL"
)
PICKUP_CODE_LENGTH = 6


class OfferStatus(StrEnum):
    ACTIVE = "active"
    WITHDRAWN = "withdrawn"  # FR-10, v1.1


class BookingStatus(StrEnum):
    """Stored states. «not_collected» is not stored: it is read from the window (ADR-0005)."""

    CREATED = "created"
    ISSUED = "issued"
    CANCELLED_BY_BUYER = "cancelled_by_buyer"
    CANCELLED_BY_BAKERY = "cancelled_by_bakery"


@dataclass(frozen=True, slots=True)
class PickupWindow:
    """Half-open interval [starts_at, ends_at) in the time zone of the pickup point.

    At the moment `ends_at` the window is already over. Invariant И-3:
    from 15 minutes to 4 hours, start and end on the same local day.
    """

    starts_at: datetime
    ends_at: datetime

    def __post_init__(self) -> None:
        if self.starts_at.tzinfo is None or self.ends_at.tzinfo is None:
            raise PickupWindowWithoutTimeZone("start and end need a time zone")
        if not MIN_PICKUP_WINDOW <= self.duration <= MAX_PICKUP_WINDOW:
            raise PickupWindowLengthOutOfRange(f"window lasts {self.duration}")
        if self.ends_at.astimezone(self.starts_at.tzinfo).date() != self.starts_at.date():
            raise PickupWindowSpansTwoDays("window crosses local midnight")

    @property
    def duration(self) -> timedelta:
        return self.ends_at - self.starts_at

    @property
    def booking_cutoff(self) -> datetime:
        """From this moment on new bookings are not accepted."""
        return self.ends_at - BOOKING_CUTOFF_BEFORE_END

    def has_ended_at(self, moment: datetime) -> bool:
        return moment >= self.ends_at

    def accepts_bookings_at(self, moment: datetime) -> bool:
        return moment < self.booking_cutoff


@dataclass(frozen=True, slots=True)
class BundleDescription:
    """Title and contents of the bundle. Two equal descriptions are one description."""

    title: str
    contents: str

    def __post_init__(self) -> None:
        if not self.title.strip():
            raise BlankTitle("title is blank")
        if not self.contents.strip():
            raise BlankContents("contents are blank")
        object.__setattr__(self, "title", self.title.strip())
        object.__setattr__(self, "contents", self.contents.strip())


@dataclass(frozen=True, slots=True)
class Price:
    """Regular and reduced price in kopecks. Invariant И-2: 0 < reduced < regular."""

    regular_kopecks: int
    reduced_kopecks: int

    def __post_init__(self) -> None:
        if self.reduced_kopecks <= 0:
            raise NonPositivePrice("reduced price must be above zero")
        if self.reduced_kopecks >= self.regular_kopecks:
            raise ReducedPriceNotBelowRegular("reduced price must be below the regular one")


@dataclass(frozen=True, slots=True)
class PickupCode:
    """Six characters out of 31 allowed (NFR-03). Never logged, never in events (NFR-05)."""

    value: str

    def __post_init__(self) -> None:
        if len(self.value) != PICKUP_CODE_LENGTH or any(
            c not in PICKUP_CODE_ALPHABET for c in self.value
        ):
            raise ValueError("pickup code must be 6 characters of the allowed alphabet")

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class Offer:
    """Aggregate root: today's leftovers of one bakery. Invariants И-1…И-4."""

    id: OfferId
    bakery_id: BakeryId
    description: BundleDescription
    price: Price
    window: PickupWindow
    bundle_count: int
    remaining: int
    status: OfferStatus = OfferStatus.ACTIVE

    def __post_init__(self) -> None:
        require_bundles_per_offer(self.bundle_count)
        if not 0 <= self.remaining <= self.bundle_count:  # И-1
            raise ValueError("remaining must stay within 0…bundle_count")

    @classmethod
    def publish(
        cls,
        *,
        id: OfferId,
        bakery_id: BakeryId,
        description: BundleDescription,
        price: Price,
        window: PickupWindow,
        bundle_count: int,
    ) -> "Offer":
        """A new offer: everything published is still available."""
        return cls(
            id=id,
            bakery_id=bakery_id,
            description=description,
            price=price,
            window=window,
            bundle_count=bundle_count,
            remaining=bundle_count,
        )

    def accepts_bookings_at(self, moment: datetime) -> bool:
        return self.window.accepts_bookings_at(moment)

    def reserve(self, count: int) -> "Offer":
        """Invariant И-4: remaining drops by exactly `count`, only if that many remain."""
        if count > self.remaining:
            raise NotEnoughBundles(available=self.remaining)
        return replace(self, remaining=self.remaining - count)


def require_bundles_per_offer(count: int) -> None:
    """An offer holds from 1 to 50 bundles."""
    if not 1 <= count <= MAX_BUNDLES_PER_OFFER:
        raise OfferBundleCountOutOfRange(f"{count} bundles")


def require_bundles_per_booking(count: int) -> None:
    """Invariant И-6: a booking holds from 1 to 3 bundles."""
    if count < 1:
        raise TooFewBundles(f"{count} bundles")
    if count > MAX_BUNDLES_PER_BOOKING:
        raise TooManyBundles(f"{count} bundles, at most {MAX_BUNDLES_PER_BOOKING}")


@dataclass(frozen=True, slots=True)
class Booking:
    """Aggregate root: bundles of one offer held for a buyer, with a pickup code."""

    id: BookingId
    offer_id: OfferId
    bakery_id: BakeryId
    buyer_id: BuyerId
    bundle_count: int
    pickup_code: PickupCode
    window: PickupWindow  # copy of the offer's window: rules run without loading the offer
    created_at: datetime
    status: BookingStatus = BookingStatus.CREATED

    def __post_init__(self) -> None:
        require_bundles_per_booking(self.bundle_count)

    @property
    def is_active(self) -> bool:
        """Holds bundles and its pickup code is in use."""
        return self.status is BookingStatus.CREATED


@dataclass(frozen=True, slots=True)
class BookingCreated:
    """Event of the Booking aggregate. Carries no pickup code: only buyer and bakery see it."""

    booking_id: BookingId
    offer_id: OfferId
    bakery_id: BakeryId
    buyer_id: BuyerId
    bundle_count: int
    pickup_ends_at: datetime

    @classmethod
    def of(cls, booking: Booking) -> "BookingCreated":
        return cls(
            booking_id=booking.id,
            offer_id=booking.offer_id,
            bakery_id=booking.bakery_id,
            buyer_id=booking.buyer_id,
            bundle_count=booking.bundle_count,
            pickup_ends_at=booking.window.ends_at,
        )
