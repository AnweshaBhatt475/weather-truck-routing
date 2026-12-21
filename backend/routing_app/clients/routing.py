"""Mapbox Directions v5 client with via-waypoint fallback for alternative routes."""

import logging
import math
from typing import Any

from django.conf import settings

from routing_app.clients.http import ExternalAPIError, get_json
from routing_app.services.geometry import (
    bearing_degrees,
    cumulative_miles,
    decode_polyline,
    destination_point,
    haversine_miles,
    interpolate_at_mile,
)

logger = logging.getLogger(__name__)

MAPBOX_DIRECTIONS_URL = (
    "https://api.mapbox.com/directions/v5/mapbox/driving/{coordinates}"
)
METERS_PER_MILE = 1609.344
ROUTE_IDS = ("A", "B", "C")

# Reject via-waypoint detours that exceed 1.6x the primary route distance.
MAX_DETOUR_RATIO = 1.6

DUPLICATE_SAMPLE_COUNT = 20
DUPLICATE_THRESHOLD_MILES = 2.0
DUPLICATE_MIN_MATCH_RATIO = 0.9


def _parse_mapbox_route(raw_route: dict[str, Any]) -> dict[str, Any]:
    steps: list[dict[str, float]] = []
    for leg in raw_route.get("legs", []):
        for step in leg.get("steps", []):
            steps.append(
                {
                    "distance_miles": float(step["distance"]) / METERS_PER_MILE,
                    "duration_seconds": float(step["duration"]),
                }
            )
    return {
        "geometry": str(raw_route["geometry"]),
        "distance_miles": float(raw_route["distance"]) / METERS_PER_MILE,
        "duration_seconds": float(raw_route["duration"]),
        "steps": steps,
    }


def _midpoint_and_bearing(
    points: list[tuple[float, float]],
    cum: list[float],
    origin: tuple[float, float],
    destination: tuple[float, float],
) -> tuple[tuple[float, float], float]:
    total = cum[-1]
    half = total / 2.0
    midpoint = interpolate_at_mile(points, cum, half)
    delta = min(1.0, total * 0.05)
    p_before = interpolate_at_mile(points, cum, max(0.0, half - delta))
    p_after = interpolate_at_mile(points, cum, min(total, half + delta))
    if p_before != p_after:
        return midpoint, bearing_degrees(p_before, p_after)
    return midpoint, bearing_degrees(origin, destination)


def _sample_route_points(geometry: str, count: int) -> list[tuple[float, float]]:
    points = decode_polyline(geometry)
    if not points:
        return []
    if len(points) == 1 or count <= 1:
        return [points[0]]
    cum = cumulative_miles(points)
    total = cum[-1]
    if total <= 0:
        return [points[0]]
    return [
        interpolate_at_mile(points, cum, total * i / (count - 1))
        for i in range(count)
    ]


def _min_distance_to_polyline(
    point: tuple[float, float],
    polyline_points: list[tuple[float, float]],
) -> float:
    if len(polyline_points) == 1:
        return haversine_miles(point, polyline_points[0])

    plat, plng = point
    cos_lat = math.cos(math.radians(plat)) or 1.0
    best = float("inf")

    for i in range(len(polyline_points) - 1):
        a = polyline_points[i]
        b = polyline_points[i + 1]
        ax, ay = a[1] * cos_lat, a[0]
        bx, by = b[1] * cos_lat, b[0]
        px, py = plng * cos_lat, plat
        dx, dy = bx - ax, by - ay
        denom = dx * dx + dy * dy
        if denom <= 0:
            closest = a
        else:
            t = min(1.0, max(0.0, ((px - ax) * dx + (py - ay) * dy) / denom))
            closest = (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
        dist = haversine_miles(point, closest)
        if dist < best:
            best = dist

    return best


def _is_near_duplicate(
    candidate_geometry: str,
    existing_routes: list[dict[str, Any]],
) -> bool:
    for existing in existing_routes:
        if candidate_geometry == existing["geometry"]:
            return True

    samples = _sample_route_points(candidate_geometry, DUPLICATE_SAMPLE_COUNT)
    if not samples:
        return False

    for existing in existing_routes:
        existing_points = decode_polyline(existing["geometry"])
        if not existing_points:
            continue
        close_count = sum(
            1
            for pt in samples
            if _min_distance_to_polyline(pt, existing_points) <= DUPLICATE_THRESHOLD_MILES
        )
        if close_count / len(samples) >= DUPLICATE_MIN_MATCH_RATIO:
            return True

    return False


def _request_directions(
    waypoints: list[tuple[float, float]],
    *,
    alternatives: bool,
) -> list[dict[str, Any]]:
    coords_str = ";".join(f"{lng},{lat}" for lat, lng in waypoints)
    url = MAPBOX_DIRECTIONS_URL.format(coordinates=coords_str)
    data = get_json(
        url,
        params={
            "alternatives": "true" if alternatives else "false",
            "geometries": "polyline",
            "overview": "full",
            "steps": "true",
            "access_token": settings.ROUTING_API_KEY,
        },
    )
    return data.get("routes") or []


def _add_via_routes(
    routes: list[dict[str, Any]],
    origin: tuple[float, float],
    destination: tuple[float, float],
) -> None:
    primary = routes[0]
    primary_points = decode_polyline(primary["geometry"])
    if len(primary_points) < 2:
        return
    primary_cum = cumulative_miles(primary_points)
    if primary_cum[-1] <= 0:
        return

    midpoint, local_bearing = _midpoint_and_bearing(
        primary_points, primary_cum, origin, destination
    )
    offset_miles = min(80.0, max(15.0, 0.10 * primary["distance_miles"]))
    via_waypoints = [
        destination_point(midpoint, (local_bearing + 90.0) % 360.0, offset_miles),
        destination_point(midpoint, (local_bearing - 90.0) % 360.0, offset_miles),
    ]

    for waypoint in via_waypoints:
        if len(routes) >= 3:
            break
        try:
            via_raw = _request_directions(
                [origin, waypoint, destination],
                alternatives=False,
            )
            if not via_raw:
                continue

            candidate = _parse_mapbox_route(via_raw[0])
            if candidate["distance_miles"] > MAX_DETOUR_RATIO * primary["distance_miles"]:
                continue
            if _is_near_duplicate(candidate["geometry"], routes):
                continue
            routes.append(candidate)
        except (ExternalAPIError, ValueError, IndexError, KeyError, TypeError) as exc:
            logger.warning("Via-waypoint request skipped (%s)", type(exc).__name__)


def fetch_routes(
    origin: tuple[float, float],
    destination: tuple[float, float],
) -> list[dict[str, Any]]:
    """Fetch up to 3 driving routes between (lat, lng) origin and destination."""
    raw_routes = _request_directions([origin, destination], alternatives=True)
    if not raw_routes:
        raise ExternalAPIError("No routes returned by routing API")

    routes: list[dict[str, Any]] = [
        _parse_mapbox_route(raw_route) for raw_route in raw_routes[:3]
    ]

    if len(routes) < 3:
        try:
            _add_via_routes(routes, origin, destination)
        except (ExternalAPIError, ValueError, IndexError, KeyError, TypeError) as exc:
            logger.warning("Via-waypoint fallback skipped (%s)", type(exc).__name__)

    for route_id, route in zip(ROUTE_IDS, routes):
        route["id"] = route_id

    return routes
