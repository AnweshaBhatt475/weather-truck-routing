"""Tests for Mapbox Directions routing client."""

from typing import Any

from django.test import override_settings
import pytest

from routing_app.clients import routing
from routing_app.clients.http import ExternalAPIError
from routing_app.clients.routing import METERS_PER_MILE, fetch_routes


def _make_mapbox_route(
    geometry: str,
    distance_m: float,
    duration_s: float,
    leg_steps: list[list[tuple[float, float]]],
) -> dict[str, Any]:
    return {
        "geometry": geometry,
        "distance": distance_m,
        "duration": duration_s,
        "duration_typical": duration_s + 999.0,
        "legs": [
            {
                "steps": [
                    {"distance": dist, "duration": dur}
                    for dist, dur in steps
                ]
            }
            for steps in leg_steps
        ],
    }


def test_fetch_routes_three_routes_and_flattened_steps(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = {
        "routes": [
            _make_mapbox_route(
                "poly_a",
                16093.44,
                600.0,
                [[(8046.72, 300.0)], [(4023.36, 150.0), (4023.36, 150.0)]],
            ),
            _make_mapbox_route(
                "poly_b",
                32186.88,
                1200.0,
                [[(16093.44, 600.0)], [(16093.44, 600.0)]],
            ),
            _make_mapbox_route(
                "poly_c",
                48280.32,
                1800.0,
                [[(24140.16, 900.0)], [(24140.16, 900.0)]],
            ),
        ]
    }
    monkeypatch.setattr(routing, "get_json", lambda url, params=None: payload)

    with override_settings(ROUTING_API_KEY="test-key"):
        routes = fetch_routes((40.0, -90.0), (41.0, -89.0))

    assert [r["id"] for r in routes] == ["A", "B", "C"]
    assert routes[0]["geometry"] == "poly_a"
    assert routes[0]["distance_miles"] == pytest.approx(10.0)
    assert routes[0]["duration_seconds"] == pytest.approx(600.0)
    assert len(routes[0]["steps"]) == 3
    assert routes[0]["steps"][0]["distance_miles"] == pytest.approx(8046.72 / METERS_PER_MILE)
    assert routes[0]["steps"][2]["duration_seconds"] == pytest.approx(150.0)
    assert routes[1]["distance_miles"] == pytest.approx(20.0)
    assert len(routes[1]["steps"]) == 2
    assert routes[2]["distance_miles"] == pytest.approx(30.0)
    assert len(routes[2]["steps"]) == 2


def test_fetch_routes_single_route(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = {
        "routes": [
            _make_mapbox_route(
                "poly_only",
                1609.344,
                120.0,
                [[(1609.344, 120.0)]],
            )
        ]
    }
    monkeypatch.setattr(routing, "get_json", lambda url, params=None: payload)

    with override_settings(ROUTING_API_KEY="test-key"):
        routes = fetch_routes((40.0, -90.0), (40.1, -90.0))

    assert len(routes) == 1
    assert routes[0]["id"] == "A"
    assert routes[0]["distance_miles"] == pytest.approx(1.0)


def test_fetch_routes_empty_raises_external_api_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(routing, "get_json", lambda url, params=None: {"routes": []})

    with override_settings(ROUTING_API_KEY="test-key"):
        with pytest.raises(ExternalAPIError):
            fetch_routes((40.0, -90.0), (41.0, -89.0))
