"""Publication of an offer (FR-01)."""

from dataclasses import dataclass
from datetime import datetime

import structlog

from ostatki.domain.booking import rules
from ostatki.domain.booking.errors import UnknownBakery
from ostatki.domain.booking.ids import BakeryId, OfferId
from ostatki.domain.booking.model import (
    BundleDescription,
    Offer,
    PickupWindow,
    Price,
    require_bundles_per_offer,
)
from ostatki.ports.clock import Clock, IdGenerator
from ostatki.ports.pickup_points import PickupPoints
from ostatki.ports.repositories import OfferRepository


@dataclass(frozen=True, slots=True)
class PublishOffer:
    bakery_id: BakeryId
    title: str
    contents: str
    regular_price_kopecks: int
    reduced_price_kopecks: int
    bundle_count: int
    pickup_starts_at: datetime
    pickup_ends_at: datetime


class OfferService:
    def __init__(
        self, offers: OfferRepository, points: PickupPoints, clock: Clock, ids: IdGenerator
    ) -> None:
        self._offers = offers
        self._points = points
        self._clock = clock
        self._ids = ids

    async def publish(self, request: PublishOffer) -> Offer:
        description = BundleDescription(request.title, request.contents)
        price = Price(request.regular_price_kopecks, request.reduced_price_kopecks)
        require_bundles_per_offer(request.bundle_count)
        zone = await self._points.time_zone_of(request.bakery_id)
        if zone is None:  # unknown bakery, or no located pickup point (И-13)
            raise UnknownBakery(request.bakery_id)
        # AC-01.4: «the same day» is the local day of the pickup point, whatever
        # offset the client sent the moments in
        window = PickupWindow.at_point(request.pickup_starts_at, request.pickup_ends_at, zone)
        rules.require_window_not_ended(window, self._clock.now())

        offer = Offer.publish(
            id=OfferId(self._ids.next_id()),
            bakery_id=request.bakery_id,
            description=description,
            price=price,
            window=window,
            bundle_count=request.bundle_count,
        )
        await self._offers.save(offer)
        structlog.get_logger().info("offer_published", offer_id=offer.id, bakery_id=offer.bakery_id)
        return offer

    async def get(self, offer_id: OfferId) -> Offer | None:
        return await self._offers.get(offer_id)
