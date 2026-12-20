"""Checkpoint generation along a decoded route with step-level ETA interpolation."""

from bisect import bisect_right
from datetime import datetime, timedelta, timezone
from typing import Any

from routing_app.services.geometry import (
    cumulative_miles,
    decode_polyline,
    interpolate_at_mile,
)
from routing_app.types import Checkpoint

# Scales car-based routing durations for commercial trucks (1.0 = unscaled baseline).
TRUCK_DURATION_MULTIPLIER = 1.0


def _interpolate_step_duration(
    steps: list[dict[str, Any]] | None,
    total_miles: float,
    total_duration_seconds: float,
    mile: float,
) -> float:
    """Return cumulative duration in seconds at `mile` by interpolating over route steps."""
    if steps:
        cum_miles = [0.0]
        cum_secs = [0.0]
        for step in steps:
            cum_miles.append(cum_miles[-1] + float(step["distance_miles"]))
            cum_secs.append(cum_secs[-1] + float(step["duration_seconds"]))

        if cum_miles[-1] > 0:
            if mile <= 0.0:
                return 0.0
            if mile >= cum_miles[-1]:
                return cum_secs[-1]
            idx = bisect_right(cum_miles, mile)
            d0, d1 = cum_miles[idx - 1], cum_miles[idx]
            t0, t1 = cum_secs[idx - 1], cum_secs[idx]
            span = d1 - d0
            frac = (mile - d0) / span if span > 0 else 0.0
            return t0 + frac * (t1 - t0)

    # Fall back to linear interpolation of the route's total duration when steps are
    # missing, empty, or have zero cumulative distance.
    if total_miles <= 0:
        return 0.0
    frac = min(1.0, max(0.0, mile / total_miles))
    return frac * total_duration_seconds


def build_checkpoints(
    route: dict[str, Any],
    departure_utc: datetime,
    interval_miles: int,
) -> list[Checkpoint]:
    """Sample a route at fixed mile intervals plus its endpoint, with interpolated ETAs."""
    if departure_utc.tzinfo is None or departure_utc.utcoffset() is None:
        raise ValueError("departure_utc must be timezone-aware")
    if interval_miles <= 0:
        raise ValueError("interval_miles must be positive")

    departure = departure_utc.astimezone(timezone.utc)
    points = decode_polyline(route["geometry"])
    if not points:
        raise ValueError("Route geometry decoded to no points")

    poly_cum = cumulative_miles(points)
    poly_total = poly_cum[-1]
    total_miles = float(route["distance_miles"])
    total_duration = float(route["duration_seconds"])
    steps = route.get("steps")

    # Scale polyline cumulative miles to match route["distance_miles"].
    if poly_total > 0 and total_miles > 0:
        scale = total_miles / poly_total
        scaled_cum = [m * scale for m in poly_cum]
    else:
        scaled_cum = poly_cum

    miles: list[float] = []
    current = 0.0
    while current < total_miles - 1e-6:
        miles.append(current)
        current += interval_miles
    miles.append(total_miles)

    checkpoints: list[Checkpoint] = []
    for index, mile in enumerate(miles):
        lat, lng = interpolate_at_mile(points, scaled_cum, mile)
        duration_sec = _interpolate_step_duration(steps, total_miles, total_duration, mile)
        eta = departure + timedelta(seconds=duration_sec * TRUCK_DURATION_MULTIPLIER)
        segment_miles = miles[index + 1] - mile if index < len(miles) - 1 else 0.0
        checkpoints.append(
            Checkpoint(
                index=index,
                mile=mile,
                lat=lat,
                lng=lng,
                eta=eta,
                segment_miles=segment_miles,
            )
        )

    return checkpoints
