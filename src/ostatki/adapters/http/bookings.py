"""HTTP layer of offers and bookings: request ↔ scenario, domain error ↔ status code.

The paths have no /v1 and the buyer comes in the body until lab 4B adds
tokens (tech debt Д-4). The shape of error answers is the one the API had
before the refactoring: {"detail": {"field": …, "message": …}} for 422.
"""

from datetime import datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import (
    BaseModel,
    Field,
    StrictInt,
    StrictStr,
    StringConstraints,
    ValidationInfo,
    field_validator,
    model_validator,
)
from pydantic_core import PydanticKnownError

from ostatki.adapters.http.dependencies import get_booking_service, get_offer_service
from ostatki.domain.booking import errors
from ostatki.domain.booking.ids import BakeryId, BuyerId, OfferId
from ostatki.domain.booking.model import (
    BOOKING_CUTOFF_BEFORE_END,
    MAX_BUNDLES_PER_BOOKING,
    MAX_BUNDLES_PER_OFFER,
    MAX_PICKUP_WINDOW,
    MIN_PICKUP_WINDOW,
    Booking,
    Offer,
    Price,
    require_bundles_per_offer,
)
from ostatki.services.booking_service import BookingRequest, BookingService
from ostatki.services.offer_service import OfferService, PublishOffer

router = APIRouter(tags=["bookings"])

_FILLED = "Поле не заполнено"
_INTEGER = "Нужно целое число"
_ISO_TIME = "Время в формате ISO 8601"


def _minutes(span: timedelta) -> int:
    return int(span.total_seconds()) // 60


# Messages quote the domain's limits instead of repeating them: a changed limit changes
# the answer too. Today's text is the original one (scripts/compare_with_baseline.py).
_BOOKING_COUNT = f"Количество наборов — целое от 1 до {MAX_BUNDLES_PER_BOOKING}"
_WINDOW_LENGTH = (
    f"Окно выдачи от {_minutes(MIN_PICKUP_WINDOW)} минут"
    f" до {_minutes(MAX_PICKUP_WINDOW) // 60} часов"
)
_BOOKINGS_CLOSED = (
    f"Приём броней закрыт: до конца выдачи меньше {_minutes(BOOKING_CUTOFF_BEFORE_END)} минут"
)

# Domain error → (status, field, message). Knowledge of HTTP lives here, not in the domain.
_INVALID_INPUT: dict[type[errors.DomainError], tuple[str, str]] = {
    errors.BlankTitle: ("title", _FILLED),
    errors.BlankContents: ("contents", _FILLED),
    errors.NonPositivePrice: ("reduced_price_kopecks", "Цена больше нуля"),
    errors.ReducedPriceNotBelowRegular: ("reduced_price_kopecks", "Сниженная цена меньше обычной"),
    errors.OfferBundleCountOutOfRange: ("bundle_count", f"От 1 до {MAX_BUNDLES_PER_OFFER} наборов"),
    errors.PickupWindowWithoutTimeZone: ("pickup_window", "Нужен часовой пояс"),
    errors.PickupWindowLengthOutOfRange: ("pickup_window", _WINDOW_LENGTH),
    errors.PickupWindowSpansTwoDays: ("pickup_window", "Окно выдачи в пределах одних суток"),
    errors.PickupWindowEnded: ("pickup_window", "Окно уже закончилось"),
    errors.TooFewBundles: ("bundle_count", _BOOKING_COUNT),
    errors.TooManyBundles: (
        "bundle_count",
        f"Не больше {MAX_BUNDLES_PER_BOOKING} наборов в одной брони",
    ),
    # Until sign-in (lab 4B, debt Д-4) the buyer comes in the body and may be unknown
    errors.UnknownBuyer: ("buyer_id", "Покупатель не найден"),
}


NonBlankText = Annotated[StrictStr, StringConstraints(strip_whitespace=True, min_length=1)]


class JsonObjectBody(BaseModel):
    @model_validator(mode="before")
    @classmethod
    def require_json_object(cls, value: object) -> object:
        if not isinstance(value, dict):
            raise PydanticKnownError("dict_type")
        return value


class PublishOfferBody(JsonObjectBody):
    title: NonBlankText
    contents: NonBlankText
    regular_price_kopecks: StrictInt
    reduced_price_kopecks: StrictInt
    bundle_count: StrictInt = Field(examples=[6])
    pickup_starts_at: StrictStr = Field(examples=["2030-10-14T19:00:00+06:00"])
    pickup_ends_at: StrictStr = Field(examples=["2030-10-14T20:30:00+06:00"])

    @field_validator("bundle_count")
    @classmethod
    def validate_price_and_count(cls, count: int, info: ValidationInfo) -> int:
        """The original API checked all integer types, then price and quantity, then dates."""
        # Pydantic omits earlier fields that failed validation. Keep their error first.
        if {
            "title",
            "contents",
            "regular_price_kopecks",
            "reduced_price_kopecks",
        } <= info.data.keys():
            try:
                Price(info.data["regular_price_kopecks"], info.data["reduced_price_kopecks"])
                require_bundles_per_offer(count)
            except errors.DomainError as error:
                raise _http_error(error) from error
        return count


class OfferResponse(BaseModel):
    id: str
    bakery_id: str
    title: str
    contents: str
    regular_price_kopecks: int
    reduced_price_kopecks: int
    bundle_count: int
    remaining: int
    pickup_starts_at: str
    pickup_ends_at: str
    status: str

    @classmethod
    def of(cls, offer: Offer) -> "OfferResponse":
        return cls(
            id=offer.id,
            bakery_id=offer.bakery_id,
            title=offer.description.title,
            contents=offer.description.contents,
            regular_price_kopecks=offer.price.regular_kopecks,
            reduced_price_kopecks=offer.price.reduced_kopecks,
            bundle_count=offer.bundle_count,
            remaining=offer.remaining,
            pickup_starts_at=offer.window.starts_at.isoformat(),
            pickup_ends_at=offer.window.ends_at.isoformat(),
            status=offer.status,
        )


class CreateBookingBody(JsonObjectBody):
    # Field order is the order of checks: with several bad fields the first one is named,
    # as before the refactoring (buyer, then offer, then count).
    buyer_id: StrictStr = Field(min_length=1)  # until lab 4B: from the access token
    offer_id: StrictStr = Field(min_length=1)
    bundle_count: StrictInt = Field(examples=[2])


class BookingResponse(BaseModel):
    id: str
    offer_id: str
    bakery_id: str
    buyer_id: str
    bundle_count: int
    pickup_code: str
    status: str
    pickup_starts_at: str
    pickup_ends_at: str

    @classmethod
    def of(cls, booking: Booking) -> "BookingResponse":
        return cls(
            id=booking.id,
            offer_id=booking.offer_id,
            bakery_id=booking.bakery_id,
            buyer_id=booking.buyer_id,
            bundle_count=booking.bundle_count,
            pickup_code=str(booking.pickup_code),
            status=booking.status,
            pickup_starts_at=booking.window.starts_at.isoformat(),
            pickup_ends_at=booking.window.ends_at.isoformat(),
        )


@router.post("/bakeries/{bakery_id}/offers", status_code=201, response_model=OfferResponse)
async def publish_offer(
    bakery_id: str,
    body: PublishOfferBody,
    service: Annotated[OfferService, Depends(get_offer_service)],
) -> OfferResponse:
    try:
        request = PublishOffer(
            bakery_id=BakeryId(bakery_id),
            title=body.title,
            contents=body.contents,
            regular_price_kopecks=body.regular_price_kopecks,
            reduced_price_kopecks=body.reduced_price_kopecks,
            bundle_count=body.bundle_count,
            pickup_starts_at=_moment(body.pickup_starts_at),
            pickup_ends_at=_moment(body.pickup_ends_at),
        )
        offer = await service.publish(request)
    except errors.DomainError as error:
        raise _http_error(error) from error
    return OfferResponse.of(offer)


@router.get("/offers/{offer_id}", response_model=OfferResponse)
async def get_offer(
    offer_id: str,
    service: Annotated[OfferService, Depends(get_offer_service)],
) -> OfferResponse:
    offer = await service.get(OfferId(offer_id))
    if offer is None:
        raise _http_error(errors.OfferNotFound(OfferId(offer_id)))
    return OfferResponse.of(offer)


@router.post("/bookings", status_code=201, response_model=BookingResponse)
async def create_booking(
    body: CreateBookingBody,
    service: Annotated[BookingService, Depends(get_booking_service)],
) -> BookingResponse:
    # The scenario is synchronous and called from an async handler: between the check of
    # `remaining` and the reservation there is no await, so with in-memory storage two
    # requests cannot interleave. A plain `def` handler would run in a thread pool and lose
    # that. With a database the guarantee moves to a transaction (NFR-04, lab 4A).
    try:
        booking = await service.create(
            BookingRequest(
                offer_id=OfferId(body.offer_id),
                buyer_id=BuyerId(body.buyer_id),
                bundle_count=body.bundle_count,
            )
        )
    except errors.DomainError as error:
        raise _http_error(error) from error
    return BookingResponse.of(booking)


def _moment(raw: str) -> datetime:
    try:
        return datetime.fromisoformat(raw)
    except ValueError:
        raise _invalid("pickup_window", _ISO_TIME) from None


def _invalid(field: str, message: str) -> HTTPException:
    return HTTPException(422, {"field": field, "message": message})


def _http_error(error: errors.DomainError) -> HTTPException:
    if type(error) in _INVALID_INPUT:
        field, message = _INVALID_INPUT[type(error)]
        return _invalid(field, message)
    match error:
        case errors.OfferNotFound():
            return HTTPException(404, {"message": "Предложение не найдено"})
        case errors.UnknownBakery():
            return HTTPException(404, {"message": "Пекарня не найдена"})
        case errors.ActiveBookingExists(booking_id=booking_id):
            return HTTPException(
                409,
                {"message": "У вас уже есть бронь на это предложение", "booking_id": booking_id},
            )
        case errors.BookingsClosed():
            return HTTPException(409, {"message": _BOOKINGS_CLOSED})
        case errors.PickupCodesExhausted():
            return HTTPException(503, {"message": "Не удалось выдать код выдачи, повторите"})
        case errors.NotEnoughBundles(available=0):
            return HTTPException(409, {"message": "Наборы закончились", "available": 0})
        case errors.NotEnoughBundles(available=available):
            return HTTPException(
                409, {"message": f"Доступно наборов: {available}", "available": available}
            )
    raise error  # a domain error without an HTTP mapping is a bug: let it surface as 500


# Body fields that failed type validation → the field name and message clients already know
_FIELD_OF: dict[str, str] = {"pickup_starts_at": "pickup_window", "pickup_ends_at": "pickup_window"}
_TYPE_MESSAGES: dict[str, str] = {
    "title": _FILLED,
    "contents": _FILLED,
    "offer_id": _FILLED,
    "buyer_id": _FILLED,
    "regular_price_kopecks": _INTEGER,
    "reduced_price_kopecks": _INTEGER,
    "bundle_count": _INTEGER,
    "pickup_starts_at": _ISO_TIME,
    "pickup_ends_at": _ISO_TIME,
}
_BOOKING_TYPE_MESSAGES = {**_TYPE_MESSAGES, "bundle_count": _BOOKING_COUNT}


async def invalid_body(request: Request, error: Exception) -> Response:
    """422 for a body field of the wrong type, in the shape of the domain errors."""
    assert isinstance(error, RequestValidationError)
    first: dict[str, Any] = error.errors()[0]
    messages = _BOOKING_TYPE_MESSAGES if request.url.path == "/bookings" else _TYPE_MESSAGES
    match tuple(first["loc"]):
        case ("body", str(name)) if name in messages:
            pass
        case _:  # the body is not an object, or a path parameter: the framework's answer
            return await request_validation_exception_handler(request, error)
    return JSONResponse(
        status_code=422,
        content={"detail": {"field": _FIELD_OF.get(name, name), "message": messages[name]}},
    )
