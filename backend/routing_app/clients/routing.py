"""Mapbox Directions v5 client."""

from typing import Any

from django.conf import settings

from routing_app.clients.http import ExternalAPIError, get_json

MAPBOX_DIRECTIONS_URL = (
    "https://api.mapbox.com/directions/v5/mapbox/driving/"
    "{orig_lng},{orig_lat};{dest_lng},{dest_lat}"
)
METERS_PER_MILE = 1609.344
ROUTE_IDS = ("A", "B", "C")


def fetch_routes(
    origin: tuple[float, float],
    destination: tuple[float, float],
) -> list[dict[str, Any]]:
    """Fetch up to 3 driving routes between (lat, lng) origin and destination."""
    orig_lat, orig_lng = origin
    dest_lat, dest_lng = destination
    url = MAPBOX_DIRECTIONS_URL.format(
        orig_lng=orig_lng,
        orig_lat=orig_lat,
        dest_lng=dest_lng,
        dest_lat=dest_lat,
    )
    data = get_json(
        url,
        params={
            "alternatives": "true",
            "geometries": "polyline",
            "overview": "full",
            "steps": "true",
            "access_token": settings.ROUTING_API_KEY,
        },
    )

    raw_routes = data.get("routes") or []
    if not raw_routes:
        raise ExternalAPIError("No routes returned by routing API")

    routes: list[dict[str, Any]] = []
    for route_id, raw_route in zip(ROUTE_IDS, raw_routes):
        steps: list[dict[str, float]] = []
        for leg in raw_route.get("legs", []):
            for step in leg.get("steps", []):
                steps.append(
                    {
                        "distance_miles": float(step["distance"]) / METERS_PER_MILE,
                        "duration_seconds": float(step["duration"]),
                    }
                )
        routes.append(
            {
                "id": route_id,
                "geometry": str(raw_route["geometry"]),
                "distance_miles": float(raw_route["distance"]) / METERS_PER_MILE,
                "duration_seconds": float(raw_route["duration"]),
                "steps": steps,
            }
        )
    return routes
