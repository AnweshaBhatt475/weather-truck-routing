"""Tests for corridor geometry helpers and 48-hour weather risk heatmap."""

from datetime import datetime, timedelta, timezone
import json
from typing import Any

import polyline
import pytest

from routing_app.clients.http import ExternalAPIError
from routing_app.services import heatmap
from routing_app.services.geometry import (
    bearing_degrees,
    cumulative_miles,
    destination_point,
    haversine_miles,
    sample_points_along,
)
from routing_app.services.heatmap import (
    DEFAULT_SPACING_MILES,
    HOURS,
    MAX_POINTS,
    UNAVAILABLE,
    build_heatmap,
    hourly_risk,
    sample_corridor_points,
)


def _make_fake_series(
    start_hour: datetime,
    *,
    hours: int = 72,
    wind: float = 10.0,
    rain: float = 0.0,
    snow: float = 0.0,
) -> dict[str, list[Any]]:
    return {
        "times": [start_hour + timedelta(hours=i) for i in range(hours)],
        "wind": [wind] * hours,
        "rain": [rain] * hours,
        "snow": [snow] * hours,
    }


def _north_100mi_polyline() -> str:
    return polyline.encode([(40.0, -90.0), (41.447, -90.0)])


def test_bearing_degrees_cardinal_directions() -> None:
    assert bearing_degrees((40.0, -90.0), (41.0, -90.0)) == pytest.approx(0.0, abs=0.1)
    assert bearing_degrees((0.0, 0.0), (0.0, 1.0)) == pytest.approx(90.0, abs=0.1)


def test_destination_point_north_10_miles() -> None:
    origin = (40.0, -90.0)
    dest = destination_point(origin, 0.0, 10.0)

    assert dest[0] - origin[0] == pytest.approx(0.145, abs=0.002)
    assert dest[1] == pytest.approx(origin[1], abs=1e-6)
    assert haversine_miles(origin, dest) == pytest.approx(10.0, abs=0.01)


def test_sample_points_along_100_miles_spacing_25() -> None:
    points = [(40.0, -90.0), (41.447, -90.0)]
    cum = cumulative_miles(points)
    samples = sample_points_along(points, cum, 25)

    assert len(samples) == 5
    assert (samples[0][0], samples[0][1]) == pytest.approx(points[0])
    assert (samples[-1][0], samples[-1][1]) == pytest.approx(points[-1])


def test_sample_corridor_points_lateral_dedup_and_cap() -> None:
    encoded = _north_100mi_polyline()

    center_only = sample_corridor_points([encoded], 25, include_lateral=False)
    with_lateral = sample_corridor_points([encoded], 25, include_lateral=True)

    assert len(center_only) == 5
    assert len(with_lateral) == 15

    # First centerline sample is at index 0; its two lateral points are indices 1 and 2.
    assert haversine_miles(with_lateral[0], with_lateral[1]) == pytest.approx(10.0, abs=0.1)
    assert haversine_miles(with_lateral[0], with_lateral[2]) == pytest.approx(10.0, abs=0.1)

    # Duplicate geometries deduplicate to the same count as one.
    deduped = sample_corridor_points([encoded, encoded], 25, include_lateral=True)
    assert len(deduped) == len(with_lateral)

    # ~3000-mile equatorial line at default spacing 50 stays within MAX_POINTS (120).
    long_line = polyline.encode([(0.0, -120.0), (0.0, -76.5)])
    capped = sample_corridor_points([long_line], DEFAULT_SPACING_MILES, include_lateral=True)
    assert len(capped) <= MAX_POINTS
    assert MAX_POINTS == 120


def test_hourly_risk_levels_and_missing_hours() -> None:
    start = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)

    calm = hourly_risk(_make_fake_series(start, wind=10.0), start, 20_000.0)
    assert len(calm) == HOURS
    assert calm == [0] * HOURS

    wind_40 = _make_fake_series(start, wind=40.0)
    assert hourly_risk(wind_40, start, 50_000.0) == [3] * HOURS
    assert hourly_risk(wind_40, start, 10_000.0) == [2] * HOURS

    partial = _make_fake_series(start, hours=20, wind=10.0)
    partial_risks = hourly_risk(partial, start, 20_000.0)
    assert partial_risks[:20] == [0] * 20
    assert partial_risks[20:] == [UNAVAILABLE] * (HOURS - 20)

    shifted = _make_fake_series(start + timedelta(hours=1), hours=72, wind=10.0)
    shifted_risks = hourly_risk(shifted, start, 20_000.0)
    assert shifted_risks[0] == UNAVAILABLE
    assert shifted_risks[1:] == [0] * (HOURS - 1)


def test_build_heatmap_output_meta_and_validation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    start = datetime(2026, 6, 1, 14, 37, tzinfo=timezone.utc)
    floored = datetime(2026, 6, 1, 14, 0, tzinfo=timezone.utc)
    calls: list[int] = []

    def fake_fetch(
        coords: list[tuple[float, float]],
        **kwargs: Any,
    ) -> list[dict[str, list[Any]]]:
        calls.append(len(coords))
        return [_make_fake_series(floored, wind=10.0) for _ in coords]

    monkeypatch.setattr(heatmap, "fetch_hourly_series", fake_fetch)

    result = build_heatmap(
        [_north_100mi_polyline()],
        load_lbs=25_000.0,
        start_utc=start,
    )

    assert len(calls) == 1
    assert result["type"] == "FeatureCollection"
    assert len(result["features"]) == 9

    expected_keys = {f"h{i}" for i in range(HOURS)}
    for feature in result["features"]:
        assert feature["type"] == "Feature"
        assert feature["geometry"]["type"] == "Point"
        lng, lat = feature["geometry"]["coordinates"]
        assert lng < 0 and lat > 0
        assert set(feature["properties"].keys()) == expected_keys

    assert result["meta"] == {
        "start_hour_utc": floored.isoformat(),
        "hours": HOURS,
        "point_count": 9,
        "spacing_miles": DEFAULT_SPACING_MILES,
        "unavailable_value": UNAVAILABLE,
        "load_lbs": 25_000.0,
    }
    json.dumps(result)

    with pytest.raises(ValueError):
        build_heatmap([_north_100mi_polyline()], 25_000.0, datetime(2026, 6, 1, 14, 0))
    with pytest.raises(ValueError):
        build_heatmap([_north_100mi_polyline()], 0.0, start)
    with pytest.raises(ValueError):
        build_heatmap([], 25_000.0, start)
    with pytest.raises(ValueError):
        build_heatmap([_north_100mi_polyline()], 25_000.0, start, spacing_miles=15)

    def failing_fetch(
        coords: list[tuple[float, float]],
        **kwargs: Any,
    ) -> list[dict[str, list[Any]]]:
        raise ExternalAPIError("Weather API down")

    monkeypatch.setattr(heatmap, "fetch_hourly_series", failing_fetch)
    with pytest.raises(ExternalAPIError):
        build_heatmap([_north_100mi_polyline()], 25_000.0, start)
