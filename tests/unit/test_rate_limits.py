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


@pytest.mark.parametrize(("elapsed", "seconds"), [(0, 60), (1, 59), (59, 1), (59.5, 1)])
def test_retry_after_is_the_remaining_window_rounded_up(elapsed: float, seconds: int) -> None:
    window = SlidingWindow(limit=1, window_seconds=60)
    window.hit("counter", now=0)
    with pytest.raises(TooManyRequests) as error:
        window.hit("counter", now=elapsed)
    assert error.value.retry_after == seconds
