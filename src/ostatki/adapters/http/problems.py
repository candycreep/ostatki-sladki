"""One error format for the whole API: RFC 9457 plus request_id.

The table below is the only place where a domain error becomes a status code and a
`type`. Handlers never choose codes. A 500 says nothing about the insides: the details
go to the log, the client gets the request_id that finds them there.
"""

from collections.abc import Callable
from datetime import datetime
from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from ostatki.domain.access import errors as access
from ostatki.domain.booking import errors as booking
from ostatki.domain.errors import DomainError, StorageUnavailable

PROBLEM_BASE = "https://ostatki.example/problems"
MEDIA_TYPE = "application/problem+json"


class TooManyRequests(Exception):
    """Raised by the rate limiter of the delivery layer, not by the domain."""

    def __init__(self, retry_after: int) -> None:
        super().__init__(f"retry after {retry_after} s")
        self.retry_after = retry_after


Extra = Callable[[Any], dict[str, Any]]


def _moment(value: datetime) -> str:
    return value.isoformat()


def _no_extra(_: Any) -> dict[str, Any]:
    return {}


# Domain error → (status, type, title, extra fields). Order matters for subclasses:
# the first entry whose class matches is taken.
_TABLE: list[tuple[type[DomainError], int, str, str, Extra]] = [
    (access.InvalidCredentials, 401, "invalid-credentials", "Неверные данные для входа", _no_extra),
    (access.TokenExpired, 401, "token-expired", "Срок маркера истёк", _no_extra),
    (access.TokenInvalid, 401, "unauthorized", "Требуется вход", _no_extra),
    (access.RoleNotAllowed, 403, "forbidden", "Недостаточно прав", _no_extra),
    (booking.OfferNotFound, 404, "not-found", "Предложение не найдено", _no_extra),
    (booking.BookingNotFound, 404, "booking-not-found", "Бронь не найдена", _no_extra),
    (booking.BakeryNotFound, 404, "not-found", "Пекарня не найдена", _no_extra),
    (booking.UnknownBakery, 404, "not-found", "Пекарня не найдена", _no_extra),
    (
        booking.PlaceNotFound,
        404,
        "place-not-found",
        "Не удалось найти адрес, уточните улицу и дом",
        _no_extra,
    ),
    (access.EmailTaken, 409, "email-taken", "Почта уже зарегистрирована", _no_extra),
    (booking.BookingsClosed, 409, "bookings-closed", "Приём броней закрыт", _no_extra),
    (
        booking.ActiveBookingExists,
        409,
        "active-booking-exists",
        "У вас уже есть бронь на это предложение",
        lambda e: {"booking_id": e.booking_id},
    ),
    (
        booking.AlreadyIssued,
        409,
        "already-issued",
        "Набор уже выдан",
        lambda e: {"issued_at": _moment(e.issued_at)},
    ),
    (
        booking.PickupNotStarted,
        409,
        "pickup-not-started",
        "Окно выдачи ещё не началось",
        lambda e: {"starts_at": _moment(e.starts_at)},
    ),
    (
        booking.BookingNotCollected,
        409,
        "booking-not-collected",
        "Окно выдачи закончилось, бронь не забрана",
        _no_extra,
    ),
    (
        booking.CancellationTooLate,
        409,
        "cancellation-too-late",
        "Отмена возможна до начала окна выдачи",
        lambda e: {"not_collected_at": _moment(e.ends_at)},
    ),
    (
        booking.BookingClosed,
        409,
        "booking-closed",
        "Бронь уже завершена",
        lambda e: {"booking_status": str(e.status)},
    ),
    (
        booking.PickupCodesExhausted,
        503,
        "pickup-codes-exhausted",
        "Не удалось выдать код выдачи, повторите",
        _no_extra,
    ),
    (
        booking.PlacesUnavailable,
        503,
        "places-unavailable",
        "Поиск адреса временно недоступен",
        _no_extra,
    ),
]

# Rule broken by a value of the request → (field, message). Answered as 422 with errors.
_FIELD_OF: dict[type[DomainError], tuple[str, str]] = {
    booking.MissingReason: ("reason", "Укажите причину отмены"),
    booking.BlankTitle: ("title", "Поле не заполнено"),
    booking.BlankContents: ("contents", "Поле не заполнено"),
    booking.NonPositivePrice: ("reduced_price_kopecks", "Цена больше нуля"),
    booking.ReducedPriceNotBelowRegular: ("reduced_price_kopecks", "Сниженная цена меньше обычной"),
    booking.OfferBundleCountOutOfRange: ("bundle_count", "От 1 до 50 наборов"),
    booking.PickupWindowWithoutTimeZone: ("pickup_window", "Нужен часовой пояс"),
    booking.PickupWindowLengthOutOfRange: ("pickup_window", "Окно выдачи от 15 минут до 4 часов"),
    booking.PickupWindowSpansTwoDays: ("pickup_window", "Окно выдачи в пределах одних суток"),
    booking.PickupWindowEnded: ("pickup_window", "Окно уже закончилось"),
    booking.TooFewBundles: ("bundle_count", "Количество наборов — целое от 1 до 3"),
    booking.TooManyBundles: ("bundle_count", "Не больше 3 наборов в одной брони"),
    booking.InvalidPickupCode: ("pickup_code", "Код — 6 знаков: латинские буквы и цифры"),
    booking.InvalidCursor: ("cursor", "Курсор повреждён: возьмите next_cursor из ответа"),
    access.InvalidEmail: ("email", "Нужен адрес электронной почты"),
    access.WeakPassword: ("password", "Пароль — от 8 до 256 знаков"),
    access.IdempotencyKeyReused: (
        "Idempotency-Key",
        "Ключ уже использован с другим запросом",
    ),
}

# Types of the framework's validation → message in the language of the product
_VALIDATION_MESSAGES = {
    "missing": "Поле обязательно",
    "extra_forbidden": "Лишнее поле: его не принимают",
    "int_type": "Нужно целое число",
    "int_parsing": "Нужно целое число",
    "string_type": "Нужна строка",
    "float_parsing": "Нужно число",
    "uuid_parsing": "Нужен идентификатор в формате UUID",
    "uuid_type": "Нужен идентификатор в формате UUID",
    "datetime_parsing": "Время в формате ISO 8601 с часовым поясом",
    "datetime_from_date_parsing": "Время в формате ISO 8601 с часовым поясом",
    "date_from_datetime_parsing": "Дата в формате ГГГГ-ММ-ДД",
    "date_parsing": "Дата в формате ГГГГ-ММ-ДД",
    "json_invalid": "Тело не разобрано как JSON",
    "model_attributes_type": "Тело — объект JSON",
    "dict_type": "Тело — объект JSON",
    "value_error": "Недопустимое значение",
}


def problem(
    request: Request,
    status: int,
    slug: str,
    title: str,
    *,
    detail: str | None = None,
    headers: dict[str, str] | None = None,
    **extra: Any,
) -> JSONResponse:
    body: dict[str, Any] = {
        "type": f"{PROBLEM_BASE}/{slug}",
        "title": title,
        "status": status,
        "instance": request.url.path,
        "request_id": getattr(request.state, "request_id", ""),
    }
    if detail:
        body["detail"] = detail
    body.update(extra)
    return JSONResponse(status_code=status, content=body, media_type=MEDIA_TYPE, headers=headers)


def _field_errors(errors: list[DomainError]) -> list[dict[str, str]]:
    found = []
    for error in errors:
        field, message = next(
            (v for k, v in _FIELD_OF.items() if isinstance(error, k)), ("body", str(error))
        )
        found.append({"field": field, "message": message})
    return found


def _invalid(request: Request, errors: list[dict[str, str]]) -> JSONResponse:
    return problem(request, 422, "validation-failed", "Данные не прошли проверку", errors=errors)


async def _domain(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, DomainError)
    if isinstance(error, booking.InvalidOfferFields):
        return _invalid(request, _field_errors(list(error.problems)))
    if isinstance(error, tuple(_FIELD_OF)):
        return _invalid(request, _field_errors([error]))
    if isinstance(error, booking.NotEnoughBundles):
        if error.available == 0:
            return problem(request, 409, "bundles-sold-out", "Наборы закончились", available=0)
        return problem(
            request,
            409,
            "not-enough-bundles",
            "Доступно наборов меньше, чем запрошено",
            detail=f"Доступно наборов: {error.available}",
            available=error.available,
        )
    for kind, status, slug, title, extra in _TABLE:
        if isinstance(error, kind):
            headers = {"WWW-Authenticate": "Bearer"} if status == 401 else None
            return problem(request, status, slug, title, headers=headers, **extra(error))
    # A domain error nobody mapped is a defect of this table: a 500, not a guessed 4xx
    return await _unexpected(request, error)


async def _validation(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, RequestValidationError)
    errors = []
    for item in error.errors():
        location = [str(part) for part in item["loc"]]
        field = location[-1] if len(location) > 1 else location[0]
        if item["type"] == "json_invalid" or field.isdigit():  # the body as a whole
            field = "body"
        if location[0] == "header":
            field = field.replace("_", "-").title()
        message = _VALIDATION_MESSAGES.get(item["type"], item["msg"])
        errors.append({"field": field, "message": message})
    return _invalid(request, errors)


async def _framework(request: Request, error: Exception) -> JSONResponse:
    """404 of an unknown path, 405 of a wrong method — in the same format."""
    assert isinstance(error, StarletteHTTPException)
    if error.status_code == 400:  # the body could not be read as JSON: the contract says 422
        return _invalid(request, [{"field": "body", "message": "Тело не разобрано как JSON"}])
    titles = {404: "Не найдено", 405: "Метод не поддерживается"}
    return problem(
        request,
        error.status_code,
        "not-found" if error.status_code == 404 else f"http-{error.status_code}",
        titles.get(error.status_code, "Ошибка запроса"),
        headers=getattr(error, "headers", None),
    )


async def _too_many(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, TooManyRequests)
    return problem(
        request,
        429,
        "too-many-requests",
        "Слишком много попыток",
        headers={"Retry-After": str(error.retry_after)},
    )


async def _unexpected(request: Request, error: Exception) -> JSONResponse:
    """Details go to the log, not to the client: no stack, no SQL, no table names."""
    structlog.get_logger().error(
        "unhandled_error", path=request.url.path, exc_info=(type(error), error, None)
    )
    request_id = getattr(request.state, "request_id", "")
    return problem(
        request,
        500,
        "internal-error",
        "Внутренняя ошибка",
        detail="Обратитесь в поддержку, указав request_id",
        # The server answers 500 outside the request middleware: the header is set here
        headers={"X-Request-Id": request_id} if request_id else None,
    )


async def _unavailable(request: Request, error: Exception) -> JSONResponse:
    structlog.get_logger().warning("database_unavailable")
    return problem(
        request,
        503,
        "database-unavailable",
        "База временно недоступна",
        headers={"Retry-After": "3"},
    )


def register_problem_handlers(app: FastAPI) -> None:
    app.add_exception_handler(StorageUnavailable, _unavailable)
    app.add_exception_handler(DomainError, _domain)
    app.add_exception_handler(RequestValidationError, _validation)
    app.add_exception_handler(StarletteHTTPException, _framework)
    app.add_exception_handler(TooManyRequests, _too_many)
    app.add_exception_handler(Exception, _unexpected)
