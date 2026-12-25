"""Offers for everyone: nearby, the card, address search (FR-02). Open by design."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request

from ostatki.adapters.http.dependencies import get_offer_browsing, get_place_search
from ostatki.adapters.http.nearby import nearby_list
from ostatki.adapters.http.schemas import NearbyOfferOut, OfferListOut, OfferOut, PlaceOut
from ostatki.adapters.storage import Storage
from ostatki.domain.booking.ids import OfferId
from ostatki.services.catalog import OfferBrowsing, PlaceSearch

router = APIRouter(prefix="/v1", tags=["offers"])
Browsing = Annotated[OfferBrowsing, Depends(get_offer_browsing)]


@router.get("/places", response_model=PlaceOut)
async def find_place(
    query: Annotated[str, Query(min_length=1, max_length=200)],
    search: Annotated[PlaceSearch, Depends(get_place_search)],
) -> PlaceOut:
    place = await search.find(query)
    return PlaceOut(address=place.address, latitude=place.latitude, longitude=place.longitude)


@router.get("/offers", response_model=OfferListOut)
async def list_offers_nearby(
    request: Request,
    lat: Annotated[float, Query(ge=-90, le=90)],
    lon: Annotated[float, Query(ge=-180, le=180)],
    radius_m: Annotated[int | None, Query(ge=100, le=50_000)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> OfferListOut:
    async def load() -> OfferListOut:
        storage: Storage = request.app.state.storage
        async with storage.session() as repositories:
            browsing = get_offer_browsing(repositories)
            listings = await browsing.nearby(lat, lon, radius_m, limit)
            return OfferListOut(
                items=[
                    NearbyOfferOut(offer=OfferOut.of(item), distance_m=item.distance_m or 0)
                    for item in listings
                ]
            )

    return await nearby_list(
        request.app.state.catalog_cache,
        (lat, lon, radius_m, limit),
        request.app.state.cache_ttl,
        load,
    )


@router.get("/offers/{offer_id}", response_model=OfferOut)
async def get_offer(offer_id: UUID, browsing: Browsing) -> OfferOut:
    return OfferOut.of(await browsing.card(OfferId(str(offer_id))))
