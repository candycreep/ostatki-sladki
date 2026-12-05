"""The address service (FR-02): OpenStreetMap Nominatim, or nothing.

The address search is its own operation, so its time does not count in the time of
the nearby list (NFR-01). Without GEOCODER_URL the operation answers 503.
"""

import httpx

from ostatki.domain.booking.errors import PlacesUnavailable
from ostatki.ports.places import Place

TIMEOUT_SECONDS = 2.0


class NominatimPlaces:
    def __init__(self, base_url: str) -> None:
        self._base_url = base_url.rstrip("/")

    async def find(self, query: str) -> Place | None:
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
                response = await client.get(
                    f"{self._base_url}/search",
                    params={"q": query, "format": "jsonv2", "limit": 1},
                    # The service asks automated clients to name themselves
                    headers={"User-Agent": "ostatki-sladki-student-project"},
                )
                response.raise_for_status()
                found = response.json()
        except (httpx.HTTPError, ValueError) as error:
            raise PlacesUnavailable("the address service does not answer") from error
        if not found:
            return None
        first = found[0]
        return Place(first["display_name"], float(first["lat"]), float(first["lon"]))


class UnconfiguredPlaces:
    async def find(self, query: str) -> Place | None:
        raise PlacesUnavailable("no address service is configured")
