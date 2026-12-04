"""Offers and bookings. Written the straightforward way, to be refactored in module 08."""

import secrets
import uuid
from datetime import UTC, datetime

import structlog
from fastapi import APIRouter, HTTPException

router = APIRouter(tags=["bookings"])

# Хранилище: словари на уровне модуля
_OFFERS: dict[str, dict] = {}
_BOOKINGS: dict[str, dict] = {}

CODE_CHARS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


@router.post("/bakeries/{bakery_id}/offers", status_code=201)
async def publish_offer(bakery_id: str, payload: dict) -> dict:
    for name in ("title", "contents"):
        if not isinstance(payload.get(name), str) or not payload[name].strip():
            raise HTTPException(422, {"field": name, "message": "Поле не заполнено"})
    for name in ("regular_price_kopecks", "reduced_price_kopecks", "bundle_count"):
        value = payload.get(name)
        if not isinstance(value, int) or isinstance(value, bool):
            raise HTTPException(422, {"field": name, "message": "Нужно целое число"})
    if payload["reduced_price_kopecks"] <= 0:
        raise HTTPException(422, {"field": "reduced_price_kopecks", "message": "Цена больше нуля"})
    if payload["reduced_price_kopecks"] >= payload["regular_price_kopecks"]:
        raise HTTPException(
            422, {"field": "reduced_price_kopecks", "message": "Сниженная цена меньше обычной"}
        )
    if payload["bundle_count"] < 1 or payload["bundle_count"] > 50:
        raise HTTPException(422, {"field": "bundle_count", "message": "От 1 до 50 наборов"})
    try:
        starts = datetime.fromisoformat(str(payload["pickup_starts_at"]))
        ends = datetime.fromisoformat(str(payload["pickup_ends_at"]))
    except (KeyError, ValueError):
        raise HTTPException(
            422, {"field": "pickup_window", "message": "Время в формате ISO 8601"}
        ) from None
    if starts.tzinfo is None or ends.tzinfo is None:
        raise HTTPException(422, {"field": "pickup_window", "message": "Нужен часовой пояс"})
    if (ends - starts).total_seconds() < 900 or (ends - starts).total_seconds() > 14400:
        raise HTTPException(
            422, {"field": "pickup_window", "message": "Окно выдачи от 15 минут до 4 часов"}
        )
    if ends.astimezone(starts.tzinfo).date() != starts.date():
        raise HTTPException(
            422, {"field": "pickup_window", "message": "Окно выдачи в пределах одних суток"}
        )
    if ends <= datetime.now(UTC):
        raise HTTPException(422, {"field": "pickup_window", "message": "Окно уже закончилось"})

    offer_id = str(uuid.uuid4())
    _OFFERS[offer_id] = {
        "id": offer_id,
        "bakery_id": bakery_id,
        "title": payload["title"].strip(),
        "contents": payload["contents"].strip(),
        "regular_price_kopecks": payload["regular_price_kopecks"],
        "reduced_price_kopecks": payload["reduced_price_kopecks"],
        "bundle_count": payload["bundle_count"],
        "remaining": payload["bundle_count"],
        "pickup_starts_at": starts.isoformat(),
        "pickup_ends_at": ends.isoformat(),
        "status": "active",
    }
    structlog.get_logger().info("offer_published", offer_id=offer_id, bakery_id=bakery_id)
    return _OFFERS[offer_id]


@router.get("/offers/{offer_id}")
async def get_offer(offer_id: str) -> dict:
    if offer_id not in _OFFERS:
        raise HTTPException(404, {"message": "Предложение не найдено"})
    return _OFFERS[offer_id]


@router.post("/bookings", status_code=201)
async def create_booking(payload: dict) -> dict:
    # --- разбор входных данных ---
    buyer_id = payload.get("buyer_id")
    if not isinstance(buyer_id, str) or not buyer_id:
        raise HTTPException(422, {"field": "buyer_id", "message": "Поле не заполнено"})
    offer_id = payload.get("offer_id")
    if not isinstance(offer_id, str) or not offer_id:
        raise HTTPException(422, {"field": "offer_id", "message": "Поле не заполнено"})
    count = payload.get("bundle_count")
    if not isinstance(count, int) or isinstance(count, bool) or count < 1:
        raise HTTPException(
            422, {"field": "bundle_count", "message": "Количество наборов — целое от 1 до 3"}
        )

    # --- правила ---
    if count > 3:
        raise HTTPException(
            422, {"field": "bundle_count", "message": "Не больше 3 наборов в одной брони"}
        )
    if offer_id not in _OFFERS:
        raise HTTPException(404, {"message": "Предложение не найдено"})
    offer = _OFFERS[offer_id]

    for existing in _BOOKINGS.values():
        if (
            existing["buyer_id"] == buyer_id
            and existing["offer_id"] == offer_id
            and existing["status"] == "created"
        ):
            raise HTTPException(
                409,
                {
                    "message": "У вас уже есть бронь на это предложение",
                    "booking_id": existing["id"],
                },
            )

    ends = datetime.fromisoformat(offer["pickup_ends_at"])
    if (ends - datetime.now(UTC)).total_seconds() <= 900:
        raise HTTPException(
            409, {"message": "Приём броней закрыт: до конца выдачи меньше 15 минут"}
        )
    if offer["remaining"] == 0:
        raise HTTPException(409, {"message": "Наборы закончились", "available": 0})
    if count > offer["remaining"]:
        raise HTTPException(
            409,
            {
                "message": f"Доступно наборов: {offer['remaining']}",
                "available": offer["remaining"],
            },
        )

    # --- код выдачи: уникален среди активных броней пекарни ---
    while True:
        code = "".join(secrets.choice(CODE_CHARS) for _ in range(6))
        taken = False
        for existing in _BOOKINGS.values():
            if (
                existing["bakery_id"] == offer["bakery_id"]
                and existing["status"] == "created"
                and existing["pickup_code"] == code
            ):
                taken = True
        if not taken:
            break

    # --- сохранение ---
    booking_id = str(uuid.uuid4())
    offer["remaining"] -= count
    _BOOKINGS[booking_id] = {
        "id": booking_id,
        "offer_id": offer_id,
        "bakery_id": offer["bakery_id"],
        "buyer_id": buyer_id,
        "bundle_count": count,
        "pickup_code": code,
        "status": "created",
        "pickup_starts_at": offer["pickup_starts_at"],
        "pickup_ends_at": offer["pickup_ends_at"],
        "created_at": datetime.now(UTC).isoformat(),
    }

    # --- событие BookingCreated: до брокера (lab 6A) пишется в журнал ---
    structlog.get_logger().info(
        "booking_created",
        booking_id=booking_id,
        offer_id=offer_id,
        bakery_id=offer["bakery_id"],
        buyer_id=buyer_id,
        bundle_count=count,
        pickup_ends_at=offer["pickup_ends_at"],
    )

    # --- ответ ---
    return {k: v for k, v in _BOOKINGS[booking_id].items() if k != "created_at"}
