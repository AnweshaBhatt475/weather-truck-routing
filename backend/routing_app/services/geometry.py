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
