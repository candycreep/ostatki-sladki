"""The address service adapter (FR-02, AC-02.4) on stubbed answers, without the network.

Gap found by branch coverage: adapters/places.py was at 38 %, and its failure path —
the reason the operation answers 503 — ran in no test. The stub answers showed one
defect: an answer of another shape (no "lat") was a KeyError, that is a 500.
"""

import httpx
import pytest

from ostatki.adapters.places import NominatimPlaces, UnconfiguredPlaces
from ostatki.domain.booking.errors import PlacesUnavailable


def _service(status: int, body: object = None, content: bytes | None = None) -> NominatimPlaces:
    def answer(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/search"
        assert request.url.params["format"] == "jsonv2"
        if content is not None:
            return httpx.Response(status, content=content)
        return httpx.Response(status, json=body)

    return NominatimPlaces("https://geocoder.test/", transport=httpx.MockTransport(answer))


async def test_found_address_gives_its_coordinates() -> None:
    places = _service(
        200, [{"display_name": "Омск, ул. Ленина, 10", "lat": "54.98", "lon": "73.37"}]
    )

    place = await places.find("Ленина 10")

    assert place is not None
    assert (place.address, place.latitude, place.longitude) == (
        "Омск, ул. Ленина, 10",
        54.98,
        73.37,
    )


async def test_unknown_address_is_not_found_not_a_failure() -> None:
    """AC-02.4: «адрес не распознан» is an answer of the service, not its failure."""
    assert await _service(200, []).find("нет такого адреса") is None


@pytest.mark.parametrize(
    "service",
    [
        _service(500, {"error": "down"}),
        _service(429, {"error": "slow down"}),
        _service(200, content=b"<html>maintenance</html>"),
        _service(200, [{"display_name": "Омск"}]),
        _service(200, {"unexpected": "object"}),
    ],
    ids=["server-error", "rate-limited", "not-json", "no-coordinates", "not-a-list"],
)
async def test_failing_or_strange_service_is_unavailable(service: NominatimPlaces) -> None:
    """503 for the client, never a 500 with our stack trace."""
    with pytest.raises(PlacesUnavailable):
        await service.find("Ленина 10")


async def test_service_that_does_not_answer_is_unavailable() -> None:
    def no_answer(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("no answer", request=request)

    places = NominatimPlaces("https://geocoder.test", transport=httpx.MockTransport(no_answer))

    with pytest.raises(PlacesUnavailable):
        await places.find("Ленина 10")


async def test_without_a_configured_service_the_search_is_unavailable() -> None:
    with pytest.raises(PlacesUnavailable):
        await UnconfiguredPlaces().find("Ленина 10")
