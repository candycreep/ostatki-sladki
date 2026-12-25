"""Bodies of requests and answers of API v1 — the shapes of docs/api/openapi.yaml.

Separate from the domain and from storage on purpose: a request model that accepted
the fields of the stored object would let a client set the owner or the state
(mass assignment). Unknown fields are an error (extra="forbid").
"""

from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

from ostatki.domain.booking.model import Booking, BookingStatus
from ostatki.ports.catalog import BakeryCard, OfferListing


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _json_integer(value: object) -> object:
    """An integer as JSON Schema sees it: 3 and 3.0 are integers, "3" and true are not.
    Found by schemathesis: a strict model refused 3.0, which the contract allows."""
    if isinstance(value, (bool, str)):
        raise ValueError("an integer is expected")
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


JsonInteger = Annotated[int, BeforeValidator(_json_integer)]


class NewAccountBody(_Request):
    email: str = Field(max_length=254)
    password: str = Field(min_length=8, max_length=256)


class CredentialsBody(_Request):
    email: str = Field(max_length=254)
    password: str = Field(min_length=1, max_length=256)


class RefreshBody(_Request):
    refresh_token: str = Field(min_length=1, max_length=200)


class NewOfferBody(_Request):
    """Types and sizes only. The rules — blank text, prices, the count, the window —
    are checked by the domain all at once, so that 422 names every field (AC-01.5)."""

    title: str = Field(max_length=120)
    contents: str = Field(max_length=1000)
    regular_price_kopecks: JsonInteger = Field(le=10_000_000)
    reduced_price_kopecks: JsonInteger = Field(le=10_000_000)
    bundle_count: JsonInteger
    pickup_starts_at: datetime
    pickup_ends_at: datetime


class NewBookingBody(_Request):
    offer_id: UUID
    bundle_count: JsonInteger = Field(ge=1, le=3)
    # buyer_id is NOT accepted: the buyer comes from the access token


class WithdrawalBody(_Request):
    reason: str = Field(min_length=1, max_length=500)


class WithdrawalOut(BaseModel):
    booking_id: str
    reason: str
    cancelled_at: datetime


class PickupBody(_Request):
    pickup_code: str = Field(min_length=1, max_length=20)


class AccountOut(BaseModel):
    id: str
    email: str
    kind: Literal["buyer", "staff"]


class TokenPairOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["Bearer"] = "Bearer"
    expires_in: int


class PlaceOut(BaseModel):
    address: str
    latitude: float
    longitude: float


class BakeryCardOut(BaseModel):
    id: str
    name: str
    address: str
    time_zone: str

    @classmethod
    def of(cls, card: BakeryCard) -> "BakeryCardOut":
        return cls(id=card.id, name=card.name, address=card.address, time_zone=card.time_zone)


class CurrentAccountOut(BaseModel):
    id: str
    email: str
    role: Literal["buyer", "admin", "seller"]
    bakery: BakeryCardOut | None


class OfferOut(BaseModel):
    id: str
    bakery: BakeryCardOut
    title: str
    contents: str
    regular_price_kopecks: int
    reduced_price_kopecks: int
    bundle_count: int
    remaining: int
    pickup_starts_at: datetime
    pickup_ends_at: datetime
    booking_closes_at: datetime
    status: str

    @classmethod
    def of(cls, listing: OfferListing) -> "OfferOut":
        offer = listing.offer
        return cls(
            id=offer.id,
            bakery=BakeryCardOut.of(listing.bakery),
            title=offer.description.title,
            contents=offer.description.contents,
            regular_price_kopecks=offer.price.regular_kopecks,
            reduced_price_kopecks=offer.price.reduced_kopecks,
            bundle_count=offer.bundle_count,
            remaining=offer.remaining,
            pickup_starts_at=offer.window.starts_at,
            pickup_ends_at=offer.window.ends_at,
            booking_closes_at=offer.window.booking_cutoff,
            status=offer.status.value,
        )


class NearbyOfferOut(BaseModel):
    offer: OfferOut
    distance_m: int


class OfferListOut(BaseModel):
    items: list[NearbyOfferOut]


class BakeryOffersOut(BaseModel):
    date: date
    items: list[OfferOut]


def _local(booking: Booking, moment: datetime) -> datetime:
    """Every moment of a booking is shown in the time zone of its pickup point."""
    return moment.astimezone(booking.window.starts_at.tzinfo)


def _changed_at(booking: Booking, now: datetime) -> datetime | None:
    """Moment of the last change: issue, cancellation, or the end of the window."""
    if booking.issued is not None:
        return _local(booking, booking.issued.at)
    if booking.cancellation is not None:
        return _local(booking, booking.cancellation.at)
    if booking.status_at(now) is BookingStatus.NOT_COLLECTED:
        return booking.window.ends_at
    return None


class BookingOut(BaseModel):
    id: str
    offer_id: str
    bakery_id: str
    bundle_count: int
    pickup_code: str
    status: str
    created_at: datetime
    pickup_starts_at: datetime
    pickup_ends_at: datetime
    status_changed_at: datetime | None
    offer_title: str | None = None
    bakery_name: str | None = None
    pickup_address: str | None = None
    unit_price_kopecks: int | None = None
    cancellation_reason: str | None = None

    @classmethod
    def of(
        cls, booking: Booking, now: datetime, listing: OfferListing | None = None
    ) -> "BookingOut":
        return cls(
            id=booking.id,
            offer_id=booking.offer_id,
            bakery_id=booking.bakery_id,
            bundle_count=booking.bundle_count,
            pickup_code=str(booking.pickup_code),
            status=booking.status_at(now).value,
            created_at=_local(booking, booking.created_at),
            pickup_starts_at=booking.window.starts_at,
            pickup_ends_at=booking.window.ends_at,
            status_changed_at=_changed_at(booking, now),
            offer_title=listing.offer.description.title if listing else None,
            bakery_name=listing.bakery.name if listing else None,
            pickup_address=listing.bakery.address if listing else None,
            unit_price_kopecks=listing.offer.price.reduced_kopecks if listing else None,
            cancellation_reason=booking.cancellation.reason if booking.cancellation else None,
        )


class BookingPageOut(BaseModel):
    items: list[BookingOut]
    next_cursor: str | None


class DayBookingOut(BaseModel):
    id: str
    offer_id: str
    pickup_code: str
    bundle_count: int
    status: str
    created_at: datetime
    status_changed_at: datetime | None

    @classmethod
    def of(cls, booking: Booking, now: datetime) -> "DayBookingOut":
        return cls(
            id=booking.id,
            offer_id=booking.offer_id,
            pickup_code=str(booking.pickup_code),
            bundle_count=booking.bundle_count,
            status=booking.status_at(now).value,
            created_at=_local(booking, booking.created_at),
            status_changed_at=_changed_at(booking, now),
        )


class BakeryDayOut(BaseModel):
    date: date
    to_collect: int
    offers: list[OfferOut]
    bookings: list[DayBookingOut]


class PickupOut(BaseModel):
    booking_id: str
    bundle_count: int
    issued_at: datetime
    issued_by: str
