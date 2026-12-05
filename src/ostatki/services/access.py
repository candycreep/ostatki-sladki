"""Who may do what. Rules of the domain, checked in scenarios, not in handlers.

A staff member of another bakery gets the same answer as for a bakery that does
not exist (NFR-02): 404, not 403 — 403 would confirm the bakery's data is there.
403 is for a known requester whose role is not enough: a seller publishing,
a buyer opening the bakery's cabinet, staff booking bundles.
"""

from ostatki.domain.access.errors import RoleNotAllowed
from ostatki.domain.access.model import Requester, Role
from ostatki.domain.booking.errors import BakeryNotFound
from ostatki.domain.booking.ids import BakeryId, BuyerId, StaffId


def require_staff_of(requester: Requester, bakery_id: BakeryId, *, admin: bool = False) -> StaffId:
    if not requester.is_staff:
        raise RoleNotAllowed("the operation is for the staff of a bakery")
    if requester.bakery_id != bakery_id:
        raise BakeryNotFound(f"bakery {bakery_id}")
    if admin and requester.role is not Role.ADMIN:
        raise RoleNotAllowed("the operation is for the administrator of the bakery")
    return StaffId(requester.account_id)


def require_buyer(requester: Requester) -> BuyerId:
    if requester.role is not Role.BUYER:
        raise RoleNotAllowed("the operation is for buyers")
    return BuyerId(requester.account_id)
