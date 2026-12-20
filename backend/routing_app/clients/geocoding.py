"""Mapbox Geocoding v5 client."""

from typing import Any
from urllib.parse import quote

from django.conf import settings

from routing_app.clients.http import ExternalAPIError, get_json

MAPBOX_GEOCODING_URL = "https://api.mapbox.com/geocoding/v5/mapbox.places/{query}.json"


def autocomplete(query: str, limit: int = 5) -> list[dict[str, Any]]:
    """Return US place autocomplete suggestions as [{label, lat, lng}]."""
    stripped = query.strip()
    if len(stripped) < 3:
        return []

    encoded_query = quote(stripped, safe="")
    url = MAPBOX_GEOCODING_URL.format(query=encoded_query)
    data = get_json(
        url,
        params={
            "autocomplete": "true",
            "country": "us",
            "limit": limit,
            "access_token": settings.GEOCODE_KEY,
        },
    )

    results: list[dict[str, Any]] = []
    for feature in data.get("features", []):
        center = feature.get("center")
        if not center or len(center) < 2:
            continue
        lng, lat = center[0], center[1]
        results.append(
            {
                "label": str(feature.get("place_name", "")),
                "lat": float(lat),
                "lng": float(lng),
            }
        )
    return results


def geocode_one(query: str) -> tuple[float, float]:
    """Resolve a query string to the top (lat, lng) coordinate pair."""
    results = autocomplete(query, limit=1)
    if not results:
        raise ExternalAPIError("No geocoding results found")
    first = results[0]
    return (float(first["lat"]), float(first["lng"]))
