"""Corridor weather risk heatmap generation as a 48-hour GeoJSON FeatureCollection."""

from datetime import datetime, timedelta, timezone
import math
from typing import Any

from routing_app.clients.weather import fetch_hourly_series
from routing_app.services.geometry import (
    cumulative_miles,
    decode_polyline,
    destination_point,
    sample_points_along,
)
from routing_app.services.risk import assess

HOURS = 48
# Cap so the response and the weather calls stay small and avoid upstream rate limits.
MAX_POINTS = 120
DEFAULT_SPACING_MILES = 50
LATERAL_OFFSET_MILES = 10
# Stored in h{n} when there is no forecast for that hour; the frontend treats it as no data.
UNAVAILABLE = -1

VALID_HEATMAP_SPACINGS = (10, 25, 50)


def _collect_corridor(
    geometries: list[str],
    spacing_miles: int,
    lateral_miles: float,
    include_lateral: bool,
) -> list[tuple[float, float]]:
    seen: set[tuple[float, float]] = set()
    unique_points: list[tuple[float, float]] = []

    for encoded in geometries:
        points = decode_polyline(encoded)
        if not points:
            continue
        cum = cumulative_miles(points)
        samples = sample_points_along(points, cum, spacing_miles)
        for lat, lng, bearing in samples:
            candidates = [(lat, lng)]
            if include_lateral:
                candidates.append(
                    destination_point((lat, lng), (bearing + 90.0) % 360.0, lateral_miles)
                )
                candidates.append(
                    destination_point((lat, lng), (bearing - 90.0) % 360.0, lateral_miles)
                )
            for plat, plng in candidates:
                key = (round(plat, 2), round(plng, 2))
                if key not in seen:
                    seen.add(key)
                    unique_points.append((plat, plng))

    return unique_points


def sample_corridor_points(
    geometries: list[str],
    spacing_miles: int,
    lateral_miles: float = LATERAL_OFFSET_MILES,
    include_lateral: bool = True,
) -> list[tuple[float, float]]:
    """Sample deduplicated corridor points (with optional lateral offsets) capped at MAX_POINTS."""
    current_spacing = spacing_miles
    corridor = _collect_corridor(geometries, current_spacing, lateral_miles, include_lateral)

    for _ in range(5):
        if len(corridor) <= MAX_POINTS:
            break
        current_spacing *= 2
        corridor = _collect_corridor(geometries, current_spacing, lateral_miles, include_lateral)

    if len(corridor) > MAX_POINTS:
        corridor = corridor[:MAX_POINTS]

    return corridor


def hourly_risk(
    series: dict[str, list[Any]],
    start_hour_utc: datetime,
    load_lbs: float,
) -> list[int]:
    """Compute 48 hourly integer risk levels starting at `start_hour_utc`."""
    start_utc = (
        start_hour_utc.astimezone(timezone.utc)
        if start_hour_utc.tzinfo is not None
        else start_hour_utc.replace(tzinfo=timezone.utc)
    )

    by_time = {
        t: (w, r, s)
        for t, w, r, s in zip(
            series.get("times", []),
            series.get("wind", []),
            series.get("rain", []),
            series.get("snow", []),
        )
    }

    levels: list[int] = []
    for hour_offset in range(HOURS):
        target = start_utc + timedelta(hours=hour_offset)
        entry = by_time.get(target)
        if entry is None:
            levels.append(UNAVAILABLE)
        else:
            risk, _ = assess(entry[0], entry[1], entry[2], load_lbs)
            levels.append(int(risk))

    return levels


def build_heatmap(
    geometries: list[str],
    load_lbs: float,
    start_utc: datetime,
    spacing_miles: int = DEFAULT_SPACING_MILES,
    include_lateral: bool = True,
) -> dict[str, Any]:
    """Build a 48-hour GeoJSON FeatureCollection heatmap along candidate route corridors."""
    if start_utc.tzinfo is None or start_utc.utcoffset() is None:
        raise ValueError("start_utc must be timezone-aware")
    if not math.isfinite(load_lbs) or load_lbs <= 0:
        raise ValueError("load_lbs must be positive")
    if not geometries:
        raise ValueError("geometries must not be empty")
    if spacing_miles not in VALID_HEATMAP_SPACINGS:
        raise ValueError(f"spacing_miles must be one of {VALID_HEATMAP_SPACINGS}")

    start_hour_utc = start_utc.astimezone(timezone.utc).replace(
        minute=0, second=0, microsecond=0
    )
    points = sample_corridor_points(
        geometries, spacing_miles, include_lateral=include_lateral
    )
    series_list = fetch_hourly_series(
        points,
        start_utc=start_hour_utc,
        end_utc=start_hour_utc + timedelta(hours=HOURS),
    )

    features: list[dict[str, Any]] = []
    for (lat, lng), series in zip(points, series_list):
        risks = hourly_risk(series, start_hour_utc, load_lbs)
        properties = {f"h{i}": risks[i] for i in range(HOURS)}
        features.append(
            {
                "type": "Feature",
                "geometry": {
                    "type": "Point",
                    "coordinates": [round(lng, 5), round(lat, 5)],
                },
                "properties": properties,
            }
        )

    return {
        "type": "FeatureCollection",
        "features": features,
        "meta": {
            "start_hour_utc": start_hour_utc.isoformat(),
            "hours": HOURS,
            "point_count": len(features),
            "spacing_miles": spacing_miles,
            "unavailable_value": UNAVAILABLE,
            "load_lbs": float(load_lbs),
        },
    }
