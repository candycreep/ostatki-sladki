"""The buyer's bookings (FR-03, FR-06). The buyer is the owner of the token."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Response, status

from ostatki.adapters.http.dependencies import (
    ScenarioRepositories,
    get_booking_service,
    get_booking_views,
    get_cancellation,
)
from ostatki.adapters.http.protection import Authenticated
from ostatki.adapters.http.schemas import BookingOut, BookingPageOut, NewBookingBody
from ostatki.adapters.system import SystemClock
from ostatki.domain.booking.ids import BookingId, OfferId
from ostatki.services.access import require_buyer
from ostatki.services.booking_service import BookingRequest, BookingService
from ostatki.services.cancellation import BuyerCancellation
from ostatki.services.catalog import BookingViews
from ostatki.services.idempotency import once

router = APIRouter(prefix="/v1", tags=["bookings"])
Views = Annotated[BookingViews, Depends(get_booking_views)]


@router.post("/bookings", status_code=status.HTTP_201_CREATED, response_model=BookingOut)
async def create_booking(
    body: NewBookingBody,
    response: Response,
    requester: Authenticated,
    repositories: ScenarioRepositories,
    service: Annotated[BookingService, Depends(get_booking_service)],
    views: Views,
    idempotency_key: Annotated[UUID | None, Header(alias="Idempotency-Key")] = None,
) -> BookingOut:
    buyer = require_buyer(requester)  # staff do not book: 403
    request = BookingRequest(
        offer_id=OfferId(str(body.offer_id)), buyer_id=buyer, bundle_count=body.bundle_count
    )
    now = SystemClock().now()
    booking, created = await once(
        repositories.keys,
        owner=buyer,
        operation="create_booking",
        key=str(idempotency_key) if idempotency_key else None,
        request=body.model_dump(mode="json"),
        now=now,
        perform=lambda: service.create(request),
        load=lambda booking_id: views.one(requester, BookingId(booking_id)),
        identify=lambda b: b.id,
    )
    if created:
        response.headers["Location"] = f"/v1/bookings/{booking.id}"
    else:
        response.status_code = status.HTTP_200_OK  # AC-03.7: the first result, again
    offers = await views.offers_for([booking])
    return BookingOut.of(booking, now, offers[booking.offer_id])


@router.get("/bookings", response_model=BookingPageOut)
async def list_my_bookings(
    requester: Authenticated,
    views: Views,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Annotated[str | None, Query(max_length=200)] = None,
) -> BookingPageOut:
    page, next_cursor = await views.mine(requester, limit, cursor)
    now = SystemClock().now()
    offers = await views.offers_for(page)
    return BookingPageOut(
        items=[BookingOut.of(b, now, offers[b.offer_id]) for b in page], next_cursor=next_cursor
    )


@router.get("/bookings/{booking_id}", response_model=BookingOut)
async def get_booking(booking_id: UUID, requester: Authenticated, views: Views) -> BookingOut:
    """The target of Location. Ownership is checked in the scenario, not here."""
    booking = await views.one(requester, BookingId(str(booking_id)))
    offers = await views.offers_for([booking])
    return BookingOut.of(booking, SystemClock().now(), offers[booking.offer_id])


@router.post(
    "/bookings/{booking_id}/cancellation",
    status_code=status.HTTP_201_CREATED,
    response_model=BookingOut,
)
async def cancel_booking(
    booking_id: UUID,
    response: Response,
    requester: Authenticated,
    views: Views,
    cancellation: Annotated[BuyerCancellation, Depends(get_cancellation)],
) -> BookingOut:
    buyer = require_buyer(requester)
    result = await cancellation.cancel(BookingId(str(booking_id)), buyer)
    if result.repeated:
        response.status_code = status.HTTP_200_OK  # AC-06.4
    offers = await views.offers_for([result.booking])
    return BookingOut.of(result.booking, SystemClock().now(), offers[result.booking.offer_id])
