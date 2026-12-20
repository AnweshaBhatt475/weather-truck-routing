"""Tests for geometry helpers."""

import pytest

from routing_app.services.geometry import (
    cumulative_miles,
    haversine_miles,
    interpolate_at_mile,
)


def test_haversine_known_distances() -> None:
    assert haversine_miles((40.0, -90.0), (40.0, -90.0)) == 0.0
    # 1 degree of longitude along the equator is ~69.09 miles.
    assert haversine_miles((0.0, 0.0), (0.0, 1.0)) == pytest.approx(69.09, abs=0.05)
    # New York City to Los Angeles great-circle distance is ~2445 miles.
    nyc = (40.7128, -74.0060)
    la = (34.0522, -118.2437)
    assert haversine_miles(nyc, la) == pytest.approx(2445.0, abs=10.0)


def test_interpolate_midpoint() -> None:
    points = [(0.0, 0.0), (0.0, 2.0)]
    cum = cumulative_miles(points)
    lat, lng = interpolate_at_mile(points, cum, cum[-1] / 2.0)

    assert lat == pytest.approx(0.0)
    assert lng == pytest.approx(1.0)


def test_interpolate_clamping() -> None:
    points = [(10.0, 20.0), (11.0, 22.0), (12.0, 24.0)]
    cum = cumulative_miles(points)

    assert interpolate_at_mile(points, cum, -5.0) == points[0]
    assert interpolate_at_mile(points, cum, cum[-1] + 50.0) == points[-1]
