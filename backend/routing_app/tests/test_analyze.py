"""Tests for end-to-end trip analysis orchestration."""

from datetime import datetime, timezone
import json
from typing import Any

import polyline
import pytest

from routing_app.clients.http import ExternalAPIError
from routing_app.services import analyze
from routing_app.types import WeatherSample

DEPARTURE = datetime(2026, 6, 1, 8, 0, tzinfo=timezone.utc)


def _fake_routes(count: int = 3) -> list[dict[str, Any]]:
    encoded = polyline.encode([(40.0, -90.0), (41.447, -90.0)])
    durations = [3600.0, 4200.0, 4800.0]
    ids = ["A", "B", "C"]
    routes = []
    for route_id, dur in zip(ids[:count], durations[:count]):
        routes.append(
            {
                "id": route_id,
                "geometry": encoded,
                "distance_miles": 100.0,
                "duration_seconds": dur,
                "steps": [{"distance_miles": 100.0, "duration_seconds": dur}],
            }
        )
    return routes


def test_analyze_ranks_routes_and_calls_weather_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    routes = _fake_routes(3)
    weather_calls: list[int] = []

    def fake_weather(points: list[tuple[float, float, datetime]]) -> list[WeatherSample]:
        weather_calls.append(len(points))
        # Interval 50 over 100 miles -> 3 checkpoints per route (9 total).
        # Route A index 1 (middle checkpoint) gets severe 46 mph wind; B and C are calm.
        samples = [WeatherSample(10.0, 0.0, 0.0) for _ in points]
        samples[1] = WeatherSample(46.0, 0.0, 0.0)
        return samples

    monkeypatch.setattr(analyze, "fetch_routes", lambda o, d: routes)
    monkeypatch.setattr(analyze, "get_weather_samples", fake_weather)

    result = analyze.analyze_trip(
        {"lat": 40.0, "lng": -90.0},
        {"lat": 41.447, "lng": -90.0},
        DEPARTURE,
        load_lbs=20_000.0,
        interval_miles=50,
    )

    assert weather_calls == [9]
    assert result["recommended_route_id"] == "B"
    assert [r["id"] for r in result["routes"]] == ["B", "C", "A"]
    assert [r["rank"] for r in result["routes"]] == [1, 2, 3]
    json.dumps(result)


def test_geocoding_called_only_for_string_locations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    geocoded: list[str] = []

    def fake_geocode(query: str) -> tuple[float, float]:
        geocoded.append(query)
        return (40.0, -90.0)

    monkeypatch.setattr(analyze, "geocode_one", fake_geocode)
    monkeypatch.setattr(analyze, "fetch_routes", lambda o, d: _fake_routes(1))
    monkeypatch.setattr(
        analyze,
        "get_weather_samples",
        lambda pts: [WeatherSample(5.0, 0.0, 0.0) for _ in pts],
    )

    analyze.analyze_trip(
        "Chicago, IL",
        {"lat": 41.447, "lng": -90.0},
        DEPARTURE,
        load_lbs=20_000.0,
        interval_miles=50,
    )

    assert geocoded == ["Chicago, IL"]


@pytest.mark.parametrize(
    ("departure", "load_lbs", "interval_miles"),
    [
        (datetime(2026, 6, 1, 8, 0), 20_000.0, 25),
        (DEPARTURE, 0.0, 25),
        (DEPARTURE, 20_000.0, 7),
    ],
)
def test_invalid_inputs_raise_value_error(
    departure: datetime,
    load_lbs: float,
    interval_miles: int,
) -> None:
    with pytest.raises(ValueError):
        analyze.analyze_trip(
            {"lat": 40.0, "lng": -90.0},
            {"lat": 41.0, "lng": -90.0},
            departure,
            load_lbs=load_lbs,
            interval_miles=interval_miles,
        )


def test_fewer_than_three_routes_and_unavailable_forecast_warnings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(analyze, "fetch_routes", lambda o, d: _fake_routes(2))

    def fake_weather(points: list[tuple[float, float, datetime]]) -> list[WeatherSample]:
        samples = [WeatherSample(10.0, 0.0, 0.0) for _ in points]
        samples[0] = WeatherSample(0.0, 0.0, 0.0, forecast_unavailable=True)
        return samples

    monkeypatch.setattr(analyze, "get_weather_samples", fake_weather)

    result = analyze.analyze_trip(
        {"lat": 40.0, "lng": -90.0},
        {"lat": 41.447, "lng": -90.0},
        DEPARTURE,
        load_lbs=20_000.0,
        interval_miles=50,
    )

    assert "Only 2 route(s) available" in result["warnings"]
    assert "Forecast unavailable for part of Route A" in result["warnings"]
    route_a = next(r for r in result["routes"] if r["id"] == "A")
    assert route_a["checkpoints"][0]["risk"] is None
    assert route_a["checkpoints"][0]["forecast_unavailable"] is True


def test_heavy_load_changes_outcome(monkeypatch: pytest.MonkeyPatch) -> None:
    # Route A is faster (3600s) with 40 mph wind at checkpoint 1;
    # Route B is slower (4200s) with 0.30 in/hr rain at checkpoint 1 (High, unaffected by load).
    routes = _fake_routes(2)

    def fake_weather(points: list[tuple[float, float, datetime]]) -> list[WeatherSample]:
        samples = [WeatherSample(10.0, 0.0, 0.0) for _ in points]
        samples[1] = WeatherSample(40.0, 0.0, 0.0)  # Route A middle checkpoint
        samples[4] = WeatherSample(10.0, 0.30, 0.0)  # Route B middle checkpoint
        return samples

    monkeypatch.setattr(analyze, "fetch_routes", lambda o, d: routes)
    monkeypatch.setattr(analyze, "get_weather_samples", fake_weather)

    light_result = analyze.analyze_trip(
        {"lat": 40.0, "lng": -90.0},
        {"lat": 41.447, "lng": -90.0},
        DEPARTURE,
        load_lbs=10_000.0,
        interval_miles=50,
    )
    heavy_result = analyze.analyze_trip(
        {"lat": 40.0, "lng": -90.0},
        {"lat": 41.447, "lng": -90.0},
        DEPARTURE,
        load_lbs=45_000.0,
        interval_miles=50,
    )

    assert light_result["recommended_route_id"] == "A"
    assert heavy_result["recommended_route_id"] == "B"
    route_a_light = next(r for r in light_result["routes"] if r["id"] == "A")
    route_a_heavy = next(r for r in heavy_result["routes"] if r["id"] == "A")
    assert route_a_light["summary"]["miles_by_level"]["severe"] == 0.0
    assert route_a_heavy["summary"]["miles_by_level"]["severe"] > 0.0


def test_all_routes_blocked_warning_and_explanation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(analyze, "fetch_routes", lambda o, d: _fake_routes(2))
    monkeypatch.setattr(
        analyze,
        "get_weather_samples",
        lambda pts: [WeatherSample(60.0, 0.0, 0.0) for _ in pts],
    )

    result = analyze.analyze_trip(
        {"lat": 40.0, "lng": -90.0},
        {"lat": 41.447, "lng": -90.0},
        DEPARTURE,
        load_lbs=20_000.0,
        interval_miles=50,
    )

    assert "All routes blocked by weather" in result["warnings"]
    assert "delay" in result["explanation"].lower()


def test_external_api_error_propagates(monkeypatch: pytest.MonkeyPatch) -> None:
    def failing_fetch(*args: Any, **kwargs: Any) -> list[dict[str, Any]]:
        raise ExternalAPIError("Routing failed")

    monkeypatch.setattr(analyze, "fetch_routes", failing_fetch)

    with pytest.raises(ExternalAPIError):
        analyze.analyze_trip(
            {"lat": 40.0, "lng": -90.0},
            {"lat": 41.447, "lng": -90.0},
            DEPARTURE,
            load_lbs=20_000.0,
            interval_miles=50,
        )
