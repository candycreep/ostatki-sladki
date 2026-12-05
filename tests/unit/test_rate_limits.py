"""NFR-03: admission depends on the key and the preceding sixty seconds."""

import pytest

from ostatki.adapters.http.problems import TooManyRequests
from ostatki.adapters.http.protection import SlidingWindow


def test_sliding_window_frees_a_place_after_the_window() -> None:
    limiter = SlidingWindow(limit=10, window_seconds=60)
    for _ in range(10):
        limiter.hit("seller-a", now=10)
    with pytest.raises(TooManyRequests):
        limiter.hit("seller-a", now=69.9)
    limiter.hit("seller-b", now=69.9)
    limiter.hit("seller-a", now=70)
