"""Time and identifiers: the two sources of values a test cannot predict."""

from datetime import datetime
from typing import Protocol


class Clock(Protocol):
    def now(self) -> datetime: ...


class IdGenerator(Protocol):
    def next_id(self) -> str: ...
