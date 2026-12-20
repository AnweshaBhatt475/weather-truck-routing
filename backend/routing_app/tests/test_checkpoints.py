"""Tests for route checkpoint generation and step-based ETA interpolation."""

from datetime import datetime, timedelta, timezone

import polyline
import pytest

from routing_app.services.checkpoints import (
    TRUCK_DURATION_MULTIPLIER,
    build_checkpoints,
)


def _make_route() -> dict:
    # ~100-mile straight northbound segment along longitude -90.0 from 40.0N to 41.447N.
    encoded = polyline.encode([(40.0, -90.0), (41.447, -90.0)])
    return {
        "geometry": encoded,
        "distance_miles": 100.0,
        "duration_seconds": 9000.0,
        "steps": [
            {"distance_miles": 25.0, "duration_seconds": 1500.0},  # 60 mph (miles 0-25)
            {"distance_miles": 25.0, "duration_seconds": 4500.0},  # 20 mph slow step (miles 25-50)
            {"distance_miles": 25.0, "duration_seconds": 1800.0},  # 50 mph (miles 50-75)
            {"distance_miles": 25.0, "duration_seconds": 1200.0},  # 75 mph (miles 75-100)
        ],
    }


@pytest.mark.parametrize(
    ("interval_miles", "expected_count"),
    [
        (10, 11),
        (25, 5),
        (50, 3),
    ],
)
def test_checkpoint_counts(interval_miles: int, expected_count: int) -> None:
    route = _make_route()
    departure = datetime(2026, 6, 1, 8, 0, tzinfo=timezone.utc)
    checkpoints = build_checkpoints(route, departure, interval_miles)
    assert len(checkpoints) == expected_count


def test_first_and_last_checkpoint() -> None:
    route = _make_route()
    departure = datetime(2026, 6, 1, 8, 0, tzinfo=timezone.utc)
    checkpoints = build_checkpoints(route, departure, 25)

    assert checkpoints[0].mile == 0.0
    assert checkpoints[0].eta == departure
    assert checkpoints[-1].mile == route["distance_miles"]
    assert checkpoints[-1].segment_miles == 0.0


def test_etas_strictly_increase() -> None:
    route = _make_route()
    departure = datetime(2026, 6, 1, 8, 0, tzinfo=timezone.utc)
    checkpoints = build_checkpoints(route, departure, 10)

    for prev, curr in zip(checkpoints, checkpoints[1:]):
        assert curr.eta > prev.eta


def test_eta_inside_slow_step_uses_step_speed() -> None:
    route = _make_route()
    departure = datetime(2026, 6, 1, 8, 0, tzinfo=timezone.utc)
    checkpoints = build_checkpoints(route, departure, 10)

    # Mile 30 is 5 miles into the 25-mile, 4500-second slow step (180 s/mi):
    # cumulative duration = 1500 + 5 * 180 = 2400 s (vs 2700 s under 40 mph average).
    cp_30 = next(cp for cp in checkpoints if cp.mile == 30.0)
    expected_seconds = 2400.0 * TRUCK_DURATION_MULTIPLIER
    average_speed_seconds = 2700.0 * TRUCK_DURATION_MULTIPLIER

    assert cp_30.eta == departure + timedelta(seconds=expected_seconds)
    assert cp_30.eta != departure + timedelta(seconds=average_speed_seconds)


def test_segment_miles_sum_to_total_distance() -> None:
    route = _make_route()
    departure = datetime(2026, 6, 1, 8, 0, tzinfo=timezone.utc)
    checkpoints = build_checkpoints(route, departure, 10)

    assert sum(cp.segment_miles for cp in checkpoints) == pytest.approx(route["distance_miles"])


def test_naive_departure_raises_value_error() -> None:
    route = _make_route()
    naive_departure = datetime(2026, 6, 1, 8, 0)

    with pytest.raises(ValueError):
        build_checkpoints(route, naive_departure, 25)
