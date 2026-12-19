"""The bakery's cabinet: publication, the day, issue by code (FR-01, FR-04, FR-05)."""

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status

from ostatki.adapters.http.dependencies import (
    ScenarioRepositories,
    get_booking_views,
    get_issue_by_code,
    get_offer_browsing,
    get_offer_service,
    get_withdrawal,
)
from ostatki.adapters.http.protection import Authenticated
from ostatki.adapters.http.schemas import (
    BakeryDayOut,
    BakeryOffersOut,
    DayBookingOut,
    NewOfferBody,
    OfferOut,
    PickupBody,
    PickupOut,
    WithdrawalBody,
    WithdrawalOut,
)
from ostatki.adapters.system import SystemClock
from ostatki.domain.booking.ids import BakeryId, BookingId, OfferId
from ostatki.services.cancellation import BakeryWithdrawal
from ostatki.services.catalog import BookingViews, OfferBrowsing
from ostatki.services.idempotency import once
from ostatki.services.offer_service import OfferService, PublishOffer
from ostatki.services.pickup import IssueByCode

router = APIRouter(prefix="/v1/bakeries/{bakery_id}", tags=["bakery"])
Browsing = Annotated[OfferBrowsing, Depends(get_offer_browsing)]


@router.post("/offers", status_code=status.HTTP_201_CREATED, response_model=OfferOut)
async def publish_offer(
    bakery_id: UUID,
    body: NewOfferBody,
    response: Response,
    requester: Authenticated,
    repositories: ScenarioRepositories,
    service: Annotated[OfferService, Depends(get_offer_service)],
    browsing: Browsing,
    idempotency_key: Annotated[UUID | None, Header(alias="Idempotency-Key")] = None,
) -> OfferOut:
    request = PublishOffer(bakery_id=BakeryId(str(bakery_id)), **body.model_dump())

    async def perform() -> OfferId:
        return (await service.publish(request, requester)).id

    async def load(offer_id: str) -> OfferId | None:
        return OfferId(offer_id)

    offer_id, created = await once(
        repositories.keys,
        owner=requester.account_id,
        operation="publish_offer",
        key=str(idempotency_key) if idempotency_key else None,
        request={"bakery_id": str(bakery_id), **body.model_dump(mode="json")},
        now=SystemClock().now(),
        perform=perform,
        load=load,
        identify=lambda found: found,
    )
    if created:
        response.headers["Location"] = f"/v1/offers/{offer_id}"
    else:
        response.status_code = status.HTTP_200_OK  # AC-01.2
    return OfferOut.of(await browsing.card(offer_id))


@router.get("/offers", response_model=BakeryOffersOut)
async def list_bakery_offers(
    bakery_id: UUID,
    requester: Authenticated,
    browsing: Browsing,
    day: Annotated[date | None, Query(alias="date")] = None,
) -> BakeryOffersOut:
    found_day, listings = await browsing.of_bakery(requester, BakeryId(str(bakery_id)), day)
    return BakeryOffersOut(date=found_day, items=[OfferOut.of(item) for item in listings])


@router.get("/bookings", response_model=BakeryDayOut)
async def list_bakery_bookings(
    bakery_id: UUID,
    requester: Authenticated,
    views: Annotated[BookingViews, Depends(get_booking_views)],
    day: Annotated[date | None, Query(alias="date")] = None,
) -> BakeryDayOut:
    result = await views.bakery_day(requester, BakeryId(str(bakery_id)), day)
    return BakeryDayOut(
        date=result.day,
        to_collect=result.to_collect,
        offers=[OfferOut.of(item) for item in result.offers],
        bookings=[DayBookingOut.of(b, result.now) for b in result.bookings],
    )


@router.post("/pickups", status_code=status.HTTP_201_CREATED, response_model=PickupOut)
async def issue_by_code(
    bakery_id: UUID,
    body: PickupBody,
    request: Request,
    requester: Authenticated,
    issue: Annotated[IssueByCode, Depends(get_issue_by_code)],
) -> PickupOut:
    # NFR-03: at most 10 codes a minute per staff member — guessing at the counter is slow
    request.app.state.limiters["pickup_code"].hit(requester.account_id)
    booking = await issue.issue(BakeryId(str(bakery_id)), body.pickup_code, requester)
    assert booking.issued is not None and booking.issued.by is not None
    return PickupOut(
        booking_id=booking.id,
        bundle_count=booking.bundle_count,
        issued_at=booking.issued.at.astimezone(booking.window.starts_at.tzinfo),
        issued_by=booking.issued.by,
    )


@router.post("/bookings/{booking_id}/cancellation", status_code=201)
async def withdraw_booking(
    bakery_id: UUID,
    booking_id: UUID,
    body: WithdrawalBody,
    requester: Authenticated,
    service: Annotated[BakeryWithdrawal, Depends(get_withdrawal)],
) -> WithdrawalOut:
    booking = await service.withdraw(
        requester, BakeryId(str(bakery_id)), BookingId(str(booking_id)), body.reason
    )
    assert booking.cancellation and booking.cancellation.reason
    return WithdrawalOut(
        booking_id=booking.id,
        reason=booking.cancellation.reason,
        cancelled_at=booking.cancellation.at,
    )
