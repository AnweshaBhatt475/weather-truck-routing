"""Tests for Mapbox Directions routing client."""

from typing import Any

from django.test import override_settings
import polyline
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
    calls: list[dict[str, Any]] = []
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

    def fake_get_json(url: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        calls.append({"url": url, "params": params})
        return payload

    monkeypatch.setattr(routing, "get_json", fake_get_json)

    with override_settings(ROUTING_API_KEY="test-key"):
        routes = fetch_routes((40.0, -90.0), (41.0, -89.0))

    assert len(calls) == 1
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
    encoded = polyline.encode([(40.0, -90.0), (41.447, -90.0)])
    payload = {
        "routes": [
            _make_mapbox_route(
                encoded,
                100.0 * METERS_PER_MILE,
                3600.0,
                [[(100.0 * METERS_PER_MILE, 3600.0)]],
            )
        ]
    }
    call_count = 0

    def fake_get_json(url: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return payload
        raise ExternalAPIError("Via route failed")

    monkeypatch.setattr(routing, "get_json", fake_get_json)

    with override_settings(ROUTING_API_KEY="test-key"):
        routes = fetch_routes((40.0, -90.0), (41.447, -90.0))

    assert len(routes) == 1
    assert routes[0]["id"] == "A"
    assert routes[0]["distance_miles"] == pytest.approx(100.0)


def test_fetch_routes_invalid_geometry_skips_via_requests(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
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

    def fake_get_json(url: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        calls.append(url)
        return payload

    monkeypatch.setattr(routing, "get_json", fake_get_json)

    with override_settings(ROUTING_API_KEY="test-key"):
        routes = fetch_routes((40.0, -90.0), (40.1, -90.0))

    assert len(calls) == 1
    assert len(routes) == 1
    assert routes[0]["id"] == "A"


def test_fetch_routes_empty_raises_external_api_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(routing, "get_json", lambda url, params=None: {"routes": []})

    with override_settings(ROUTING_API_KEY="test-key"):
        with pytest.raises(ExternalAPIError):
            fetch_routes((40.0, -90.0), (41.0, -89.0))


def test_via_waypoints_add_distinct_routes_when_one_returned(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    primary_poly = polyline.encode([(40.0, -90.0), (42.0, -90.0)])
    east_poly = polyline.encode([(40.0, -90.0), (41.0, -89.4), (42.0, -90.0)])
    west_poly = polyline.encode([(40.0, -90.0), (41.0, -90.6), (42.0, -90.0)])

    responses = [
        {"routes": [_make_mapbox_route(primary_poly, 140 * METERS_PER_MILE, 7200.0, [[(140 * METERS_PER_MILE, 7200.0)]])]},
        {"routes": [_make_mapbox_route(east_poly, 160 * METERS_PER_MILE, 8000.0, [[(80 * METERS_PER_MILE, 4000.0)], [(80 * METERS_PER_MILE, 4000.0)]])]},
        {"routes": [_make_mapbox_route(west_poly, 165 * METERS_PER_MILE, 8200.0, [[(82.5 * METERS_PER_MILE, 4100.0)], [(82.5 * METERS_PER_MILE, 4100.0)]])]},
    ]
    calls: list[dict[str, Any]] = []

    def fake_get_json(url: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        calls.append({"url": url, "params": params})
        return responses[len(calls) - 1]

    monkeypatch.setattr(routing, "get_json", fake_get_json)

    with override_settings(ROUTING_API_KEY="test-key"):
        routes = fetch_routes((40.0, -90.0), (42.0, -90.0))

    assert len(calls) == 3
    assert calls[0]["params"]["alternatives"] == "true"
    assert calls[1]["params"]["alternatives"] == "false"
    assert calls[2]["params"]["alternatives"] == "false"
    assert [r["id"] for r in routes] == ["A", "B", "C"]
    assert [r["geometry"] for r in routes] == [primary_poly, east_poly, west_poly]
    assert len(routes[1]["steps"]) == 2


def test_via_waypoints_discard_near_duplicate_candidate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    primary_poly = polyline.encode([(40.0, -90.0), (42.0, -90.0)])
    # Same centerline with an added midpoint vertex (within 2 miles of primary everywhere).
    dup_poly = polyline.encode([(40.0, -90.0), (41.0, -90.0), (42.0, -90.0)])
    west_poly = polyline.encode([(40.0, -90.0), (41.0, -90.6), (42.0, -90.0)])

    responses = [
        {"routes": [_make_mapbox_route(primary_poly, 140 * METERS_PER_MILE, 7200.0, [[(140 * METERS_PER_MILE, 7200.0)]])]},
        {"routes": [_make_mapbox_route(dup_poly, 140 * METERS_PER_MILE, 7300.0, [[(140 * METERS_PER_MILE, 7300.0)]])]},
        {"routes": [_make_mapbox_route(west_poly, 160 * METERS_PER_MILE, 8100.0, [[(160 * METERS_PER_MILE, 8100.0)]])]},
    ]
    idx = 0

    def fake_get_json(url: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        nonlocal idx
        res = responses[idx]
        idx += 1
        return res

    monkeypatch.setattr(routing, "get_json", fake_get_json)

    with override_settings(ROUTING_API_KEY="test-key"):
        routes = fetch_routes((40.0, -90.0), (42.0, -90.0))

    assert [r["id"] for r in routes] == ["A", "B"]
    assert [r["geometry"] for r in routes] == [primary_poly, west_poly]


def test_via_waypoints_ignore_failing_via_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    primary_poly = polyline.encode([(40.0, -90.0), (42.0, -90.0)])
    west_poly = polyline.encode([(40.0, -90.0), (41.0, -90.6), (42.0, -90.0)])
    call_num = 0

    def fake_get_json(url: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        nonlocal call_num
        call_num += 1
        if call_num == 1:
            return {"routes": [_make_mapbox_route(primary_poly, 140 * METERS_PER_MILE, 7200.0, [[(140 * METERS_PER_MILE, 7200.0)]])]}
        if call_num == 2:
            raise ExternalAPIError("Via request timed out")
        return {"routes": [_make_mapbox_route(west_poly, 160 * METERS_PER_MILE, 8100.0, [[(160 * METERS_PER_MILE, 8100.0)]])]}

    monkeypatch.setattr(routing, "get_json", fake_get_json)

    with override_settings(ROUTING_API_KEY="test-key"):
        routes = fetch_routes((40.0, -90.0), (42.0, -90.0))

    assert [r["id"] for r in routes] == ["A", "B"]
    assert [r["geometry"] for r in routes] == [primary_poly, west_poly]


def test_via_waypoints_discard_excessive_detour(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    primary_poly = polyline.encode([(40.0, -90.0), (42.0, -90.0)])
    long_poly = polyline.encode([(40.0, -90.0), (41.0, -87.0), (42.0, -90.0)])
    west_poly = polyline.encode([(40.0, -90.0), (41.0, -90.6), (42.0, -90.0)])

    responses = [
        {"routes": [_make_mapbox_route(primary_poly, 100 * METERS_PER_MILE, 5000.0, [[(100 * METERS_PER_MILE, 5000.0)]])]},
        {"routes": [_make_mapbox_route(long_poly, 165 * METERS_PER_MILE, 9000.0, [[(165 * METERS_PER_MILE, 9000.0)]])]},
        {"routes": [_make_mapbox_route(west_poly, 120 * METERS_PER_MILE, 6000.0, [[(120 * METERS_PER_MILE, 6000.0)]])]},
    ]
    idx = 0

    def fake_get_json(url: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        nonlocal idx
        res = responses[idx]
        idx += 1
        return res

    monkeypatch.setattr(routing, "get_json", fake_get_json)

    with override_settings(ROUTING_API_KEY="test-key"):
        routes = fetch_routes((40.0, -90.0), (42.0, -90.0))

    assert [r["id"] for r in routes] == ["A", "B"]
    assert [r["geometry"] for r in routes] == [primary_poly, west_poly]
