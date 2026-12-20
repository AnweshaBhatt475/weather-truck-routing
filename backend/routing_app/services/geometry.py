"""Polyline decoding, haversine distance, and route-line interpolation helpers."""

from bisect import bisect_right
from collections.abc import Sequence
import math

import polyline

EARTH_RADIUS_MILES = 3958.8


def decode_polyline(encoded: str, precision: int = 5) -> list[tuple[float, float]]:
    """Decode an encoded polyline string into (lat, lng) coordinate pairs."""
    return polyline.decode(encoded, precision)


def haversine_miles(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Return great-circle distance in miles between two (lat, lng) points."""
    lat1, lng1 = map(math.radians, a)
    lat2, lng2 = map(math.radians, b)
    dlat = lat2 - lat1
    dlng = lng2 - lng1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlng / 2) ** 2
    h = min(1.0, max(0.0, h))
    return 2.0 * EARTH_RADIUS_MILES * math.asin(math.sqrt(h))


def cumulative_miles(points: Sequence[tuple[float, float]]) -> list[float]:
    """Return cumulative distance in miles along a sequence of (lat, lng) points."""
    if not points:
        return []
    totals = [0.0]
    for i in range(1, len(points)):
        totals.append(totals[-1] + haversine_miles(points[i - 1], points[i]))
    return totals


def interpolate_at_mile(
    points: Sequence[tuple[float, float]],
    cumulative: Sequence[float],
    mile: float,
) -> tuple[float, float]:
    """Linearly interpolate a (lat, lng) point at a given mile, clamped to the line ends."""
    if not points or len(points) != len(cumulative):
        raise ValueError("points and cumulative must be non-empty and have the same length")
    if len(points) == 1 or mile <= cumulative[0]:
        return (points[0][0], points[0][1])
    if mile >= cumulative[-1]:
        return (points[-1][0], points[-1][1])

    idx = bisect_right(cumulative, mile)
    c0, c1 = cumulative[idx - 1], cumulative[idx]
    p0, p1 = points[idx - 1], points[idx]
    span = c1 - c0
    if span <= 0:
        return (p1[0], p1[1])

    t = (mile - c0) / span
    return (
        p0[0] + t * (p1[0] - p0[0]),
        p0[1] + t * (p1[1] - p0[1]),
    )


def bearing_degrees(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Return initial compass bearing in degrees [0, 360) from point `a` to `b`."""
    lat1, lng1 = map(math.radians, a)
    lat2, lng2 = map(math.radians, b)
    dlng = lng2 - lng1
    x = math.sin(dlng) * math.cos(lat2)
    y = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(dlng)
    return (math.degrees(math.atan2(x, y)) + 360.0) % 360.0


def destination_point(
    origin: tuple[float, float],
    bearing_deg: float,
    miles: float,
) -> tuple[float, float]:
    """Return great-circle destination (lat, lng) from `origin` along `bearing_deg`."""
    lat1, lng1 = map(math.radians, origin)
    bearing = math.radians(bearing_deg)
    angular_dist = miles / EARTH_RADIUS_MILES

    sin_lat1 = math.sin(lat1)
    cos_lat1 = math.cos(lat1)
    sin_ad = math.sin(angular_dist)
    cos_ad = math.cos(angular_dist)

    lat2 = math.asin(
        min(1.0, max(-1.0, sin_lat1 * cos_ad + cos_lat1 * sin_ad * math.cos(bearing)))
    )
    lng2 = lng1 + math.atan2(
        math.sin(bearing) * sin_ad * cos_lat1,
        cos_ad - sin_lat1 * math.sin(lat2),
    )
    lng2 = ((lng2 + math.pi) % (2.0 * math.pi)) - math.pi
    return (math.degrees(lat2), math.degrees(lng2))


def sample_points_along(
    points: Sequence[tuple[float, float]],
    cumulative: Sequence[float],
    spacing_miles: float,
) -> list[tuple[float, float, float]]:
    """Sample (lat, lng, bearing_deg) at 0, spacing, ... and always the final point."""
    if not points or len(points) != len(cumulative):
        raise ValueError("points and cumulative must be non-empty and have the same length")
    if spacing_miles <= 0:
        raise ValueError("spacing_miles must be positive")

    total_miles = cumulative[-1]
    miles: list[float] = []
    current = 0.0
    while current < total_miles - 1e-6:
        miles.append(current)
        current += spacing_miles
    miles.append(total_miles)

    coords = [interpolate_at_mile(points, cumulative, m) for m in miles]
    if len(coords) == 1:
        return [(coords[0][0], coords[0][1], 0.0)]

    bearings = [bearing_degrees(coords[i], coords[i + 1]) for i in range(len(coords) - 1)]
    bearings.append(bearings[-1])

    return [
        (lat, lng, bearing)
        for (lat, lng), bearing in zip(coords, bearings)
    ]
