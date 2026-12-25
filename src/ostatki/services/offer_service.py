"""Publication of an offer (FR-01)."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

import structlog

from ostatki.domain.access.model import Requester
from ostatki.domain.booking import rules
from ostatki.domain.booking.errors import InvalidOffer, InvalidOfferFields, UnknownBakery
from ostatki.domain.booking.ids import BakeryId, OfferId
from ostatki.domain.booking.model import (
    BundleDescription,
    Offer,
    PickupWindow,
    Price,
    require_bundles_per_offer,
)
from ostatki.domain.events import PUBLISHED, Event
from ostatki.ports.clock import Clock, IdGenerator
from ostatki.ports.pickup_points import PickupPoints
from ostatki.ports.repositories import OfferRepository
from ostatki.services.access import require_staff_of
from ostatki.services.after_commit import AfterCommit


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
        self,
        offers: OfferRepository,
        points: PickupPoints,
        clock: Clock,
        ids: IdGenerator,
        events: AfterCommit | None = None,
    ) -> None:
        self._offers = offers
        self._points = points
        self._clock = clock
        self._ids = ids
        self._events = events

    async def publish(self, request: PublishOffer, requester: Requester) -> Offer:
        # NFR-02: the administrator of this bakery only; another bakery looks absent
        require_staff_of(requester, request.bakery_id, admin=True)
        zone = await self._points.time_zone_of(request.bakery_id)
        if zone is None:  # unknown bakery, or no located pickup point (И-13)
            raise UnknownBakery(request.bakery_id)

        # AC-01.5: every broken field is named, not only the first one
        problems: list[InvalidOffer] = []

        def checked[T](make: Callable[[], T]) -> T | None:
            try:
                return make()
            except InvalidOffer as problem:
                problems.append(problem)
                return None

        checked(lambda: BundleDescription(request.title, "-"))
        checked(lambda: BundleDescription("-", request.contents))
        price = checked(lambda: Price(request.regular_price_kopecks, request.reduced_price_kopecks))
        checked(lambda: require_bundles_per_offer(request.bundle_count))
        # AC-01.4: «the same day» is the local day of the pickup point, whatever
        # offset the client sent the moments in
        window = checked(
            lambda: PickupWindow.at_point(request.pickup_starts_at, request.pickup_ends_at, zone)
        )
        if window is not None:
            checked(lambda: rules.require_window_not_ended(window, self._clock.now()))
        if problems:
            raise problems[0] if len(problems) == 1 else InvalidOfferFields(tuple(problems))
        assert price is not None and window is not None

        offer = Offer.publish(
            id=OfferId(self._ids.next_id()),
            bakery_id=request.bakery_id,
            description=BundleDescription(request.title, request.contents),
            price=price,
            window=window,
            bundle_count=request.bundle_count,
        )
        await self._offers.save(offer)
        if self._events is not None:
            self._events.record(Event(PUBLISHED, offer.id))
        structlog.get_logger().info("offer_published", offer_id=offer.id, bakery_id=offer.bakery_id)
        return offer

    async def get(self, offer_id: OfferId) -> Offer | None:
        return await self._offers.get(offer_id)
