"""Identifiers. Strings at run time, distinct types for mypy: they cannot be swapped."""

from typing import NewType

OfferId = NewType("OfferId", str)
BookingId = NewType("BookingId", str)
BakeryId = NewType("BakeryId", str)
BuyerId = NewType("BuyerId", str)
StaffId = NewType("StaffId", str)  # account of a bakery's staff member: who issued, who cancelled
