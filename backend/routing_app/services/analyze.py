"""End-to-end trip weather risk analysis orchestration."""

from datetime import datetime, timezone
from typing import Any

from routing_app.clients.geocoding import geocode_one
from routing_app.clients.routing import fetch_routes
from routing_app.clients.weather import get_weather_samples
from routing_app.services.checkpoints import build_checkpoints
from routing_app.services.scoring import (
    apply_risk,
    build_explanation,
    checkpoint_to_dict,
    rank_routes,
    summarize_route,
    summary_to_dict,
)
from routing_app.types import Checkpoint, RouteSummary

VALID_INTERVAL_MILES = (10, 25, 50)


def _resolve_location(location: str | dict[str, Any]) -> tuple[float, float]:
    if isinstance(location, str):
        return geocode_one(location)
    if isinstance(location, dict) and "lat" in location and "lng" in location:
        return (float(location["lat"]), float(location["lng"]))
    raise ValueError("Location must be a string or a {'lat', 'lng'} dict")


def analyze_trip(
    origin: str | dict[str, Any],
    destination: str | dict[str, Any],
    departure_utc: datetime,
    load_lbs: float,
    interval_miles: int,
) -> dict[str, Any]:
    """Fetch candidate routes, evaluate weather risk at checkpoints, and rank routes."""
    if departure_utc.tzinfo is None or departure_utc.utcoffset() is None:
        raise ValueError("departure_utc must be timezone-aware")
    if load_lbs <= 0:
        raise ValueError("load_lbs must be positive")
    if interval_miles not in VALID_INTERVAL_MILES:
        raise ValueError(f"interval_miles must be one of {VALID_INTERVAL_MILES}")

    departure = departure_utc.astimezone(timezone.utc)
    origin_coords = _resolve_location(origin)
    dest_coords = _resolve_location(destination)

    routes = fetch_routes(origin_coords, dest_coords)
    route_checkpoints: list[list[Checkpoint]] = [
        build_checkpoints(route, departure, interval_miles)
        for route in routes
    ]

    all_points = [
        (cp.lat, cp.lng, cp.eta)
        for cps in route_checkpoints
        for cp in cps
    ]
    samples = get_weather_samples(all_points)

    offset = 0
    for cps in route_checkpoints:
        for cp in cps:
            cp.weather = samples[offset]
            offset += 1

    records: dict[str, tuple[dict[str, Any], list[Checkpoint], RouteSummary]] = {}
    summaries: list[RouteSummary] = []
    for route, cps in zip(routes, route_checkpoints):
        apply_risk(cps, load_lbs)
        summary = summarize_route(route["id"], route, cps, departure)
        records[route["id"]] = (route, cps, summary)
        summaries.append(summary)

    ranked = rank_routes(summaries)
    explanation = build_explanation(ranked)

    warnings: list[str] = []
    if len(routes) < 3:
        warnings.append(f"Only {len(routes)} route(s) available")
    for s in ranked:
        if s.unknown_miles > 0:
            warnings.append(f"Forecast unavailable for part of Route {s.route_id}")
    if ranked and all(s.blocked for s in ranked):
        warnings.append("All routes blocked by weather")

    ranked_routes: list[dict[str, Any]] = []
    for rank_idx, summary in enumerate(ranked, start=1):
        route, cps, _ = records[summary.route_id]
        ranked_routes.append(
            {
                "id": route["id"],
                "geometry": route["geometry"],
                "distance_miles": float(route["distance_miles"]),
                "duration_seconds": float(route["duration_seconds"]),
                "summary": summary_to_dict(summary),
                "checkpoints": [checkpoint_to_dict(cp) for cp in cps],
                "rank": rank_idx,
            }
        )

    return {
        "routes": ranked_routes,
        "recommended_route_id": ranked[0].route_id,
        "explanation": explanation,
        "warnings": warnings,
    }
