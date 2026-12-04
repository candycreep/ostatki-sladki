"""Intentional violation: the boundaries and language CI jobs must fail on it. Reverted next."""

from pydantic import BaseModel


class BookingData(BaseModel):
    offer_id: str
