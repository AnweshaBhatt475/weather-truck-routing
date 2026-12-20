"""Route risk scoring, ranking, explanation, and serialization helpers."""

from datetime import datetime
import math
from typing import Any

from routing_app.services.risk import assess
from routing_app.types import Checkpoint, RiskLevel, RouteSummary

# Miles are rounded to the nearest 5 for ranking so tiny differences do not dominate.
MILES_ROUNDING = 5
# Avg risk values within about 0.05 are treated as ties; bucket with floor(avg / width + 0.5).
AVG_RISK_TIE_WIDTH = 0.1


def _round_half_up(value: float) -> int:
    return math.floor(value + 0.5)


def apply_risk(checkpoints: list[Checkpoint], load_lbs: float) -> None:
    """Assess weather risk on each checkpoint in-place."""
    for cp in checkpoints:
        if cp.weather is None or cp.weather.forecast_unavailable:
            cp.risk = None
            cp.reasons = ["Forecast unavailable at ETA"]
        else:
            risk, reasons = assess(
                cp.weather.wind_mph,
                cp.weather.rain_in_hr,
                cp.weather.snow_in_hr,
                load_lbs,
            )
            cp.risk = risk
            cp.reasons = reasons


def summarize_route(
    route_id: str,
    route: dict[str, Any],
    checkpoints: list[Checkpoint],
    departure_utc: datetime,
) -> RouteSummary:
    """Aggregate checkpoint risk and timing metrics into a RouteSummary."""
    miles_by_level: dict[RiskLevel, float] = {level: 0.0 for level in RiskLevel}
    unknown_miles = 0.0
    known_weighted_sum = 0.0
    known_miles_sum = 0.0
    known_risks: list[int] = []
    has_no_travel_checkpoint = False

    for cp in checkpoints:
        if cp.risk is None:
            unknown_miles += cp.segment_miles
        else:
            miles_by_level[cp.risk] += cp.segment_miles
            known_weighted_sum += int(cp.risk) * cp.segment_miles
            known_miles_sum += cp.segment_miles
            known_risks.append(int(cp.risk))
            if cp.risk == RiskLevel.NO_TRAVEL:
                has_no_travel_checkpoint = True

    if known_miles_sum > 0:
        avg_risk = known_weighted_sum / known_miles_sum
    elif known_risks:
        avg_risk = sum(known_risks) / len(known_risks)
    else:
        avg_risk = 0.0

    blocked = miles_by_level[RiskLevel.NO_TRAVEL] > 0 or has_no_travel_checkpoint
    arrival = checkpoints[-1].eta if checkpoints else departure_utc
    duration_seconds = (arrival - departure_utc).total_seconds()

    return RouteSummary(
        route_id=route_id,
        distance_miles=float(route["distance_miles"]),
        duration_seconds=duration_seconds,
        arrival=arrival,
        miles_by_level=miles_by_level,
        unknown_miles=unknown_miles,
        avg_risk=avg_risk,
        blocked=blocked,
    )


def ranking_key(s: RouteSummary) -> tuple[int, int, int, int, float]:
    """Return comparison key: No Travel -> Severe -> High -> avg_risk -> duration."""
    return (
        _round_half_up(s.miles_by_level[RiskLevel.NO_TRAVEL] / MILES_ROUNDING),
        _round_half_up(s.miles_by_level[RiskLevel.SEVERE] / MILES_ROUNDING),
        _round_half_up(s.miles_by_level[RiskLevel.HIGH] / MILES_ROUNDING),
        math.floor(s.avg_risk / AVG_RISK_TIE_WIDTH + 0.5),
        s.duration_seconds,
    )


def rank_routes(summaries: list[RouteSummary]) -> list[RouteSummary]:
    """Sort route summaries by safety/time ranking key, breaking ties by route_id."""
    return sorted(summaries, key=lambda s: (*ranking_key(s), s.route_id))


def _format_miles(miles: float) -> str:
    return f"{round(miles, 1):g}"


def _time_comparison_phrase(winner: RouteSummary, runner_up: RouteSummary) -> str:
    diff_sec = winner.duration_seconds - runner_up.duration_seconds
    diff_min = round(abs(diff_sec) / 60)
    if diff_sec > 0:
        return f"and is {diff_min} min slower"
    if diff_sec < 0:
        return f"and is {diff_min} min faster"
    return "with the same travel time"


def build_explanation(ranked: list[RouteSummary]) -> str:
    """Build a plain-English explanation comparing the winning route to alternatives."""
    if not ranked:
        return ""

    winner = ranked[0]
    if all(s.blocked for s in ranked):
        text = (
            "All routes have No Travel conditions; "
            "consider delaying departure or choosing a different time."
        )
    elif len(ranked) == 1:
        text = f"Route {winner.route_id} is the only route available."
    else:
        runner_up = ranked[1]
        key_w = ranking_key(winner)
        key_r = ranking_key(runner_up)
        time_phrase = _time_comparison_phrase(winner, runner_up)

        if key_w[0] < key_r[0]:
            w_mi = _format_miles(winner.miles_by_level[RiskLevel.NO_TRAVEL])
            r_mi = _format_miles(runner_up.miles_by_level[RiskLevel.NO_TRAVEL])
            text = (
                f"Route {winner.route_id} has {w_mi} No Travel miles vs {r_mi} "
                f"on Route {runner_up.route_id} {time_phrase}."
            )
        elif key_w[1] < key_r[1]:
            w_mi = _format_miles(winner.miles_by_level[RiskLevel.SEVERE])
            r_mi = _format_miles(runner_up.miles_by_level[RiskLevel.SEVERE])
            text = (
                f"Route {winner.route_id} has {w_mi} severe miles vs {r_mi} "
                f"on Route {runner_up.route_id} {time_phrase}."
            )
        elif key_w[2] < key_r[2]:
            w_mi = _format_miles(winner.miles_by_level[RiskLevel.HIGH])
            r_mi = _format_miles(runner_up.miles_by_level[RiskLevel.HIGH])
            text = (
                f"Route {winner.route_id} has {w_mi} high-risk miles vs {r_mi} "
                f"on Route {runner_up.route_id} {time_phrase}."
            )
        elif key_w[3] < key_r[3]:
            text = (
                f"Route {winner.route_id} has lower average risk ({winner.avg_risk:.2f} "
                f"vs {runner_up.avg_risk:.2f} on Route {runner_up.route_id}) {time_phrase}."
            )
        else:
            text = f"Route {winner.route_id} is the fastest among equally safe routes."

    if winner.unknown_miles > 0:
        unknown_str = _format_miles(winner.unknown_miles)
        text = f"{text} {unknown_str} miles on Route {winner.route_id} have no forecast yet."

    return text


def summary_to_dict(s: RouteSummary) -> dict[str, Any]:
    """Convert a RouteSummary into a JSON-serializable dict."""
    return {
        "route_id": s.route_id,
        "distance_miles": s.distance_miles,
        "duration_seconds": s.duration_seconds,
        "arrival": s.arrival.isoformat(),
        "miles_by_level": {
            level.name.lower(): s.miles_by_level.get(level, 0.0)
            for level in RiskLevel
        },
        "unknown_miles": s.unknown_miles,
        "avg_risk": round(s.avg_risk, 2),
        "blocked": s.blocked,
    }


def checkpoint_to_dict(c: Checkpoint) -> dict[str, Any]:
    """Convert a Checkpoint into a JSON-serializable dict."""
    return {
        "index": c.index,
        "mile": round(c.mile, 2),
        "lat": round(c.lat, 5),
        "lng": round(c.lng, 5),
        "eta": c.eta.isoformat(),
        "segment_miles": round(c.segment_miles, 2),
        "wind_mph": c.weather.wind_mph if c.weather is not None else None,
        "rain_in_hr": c.weather.rain_in_hr if c.weather is not None else None,
        "snow_in_hr": c.weather.snow_in_hr if c.weather is not None else None,
        "forecast_unavailable": True if c.weather is None else bool(c.weather.forecast_unavailable),
        "risk": c.risk.name.lower() if c.risk is not None else None,
        "risk_value": int(c.risk) if c.risk is not None else None,
        "reasons": list(c.reasons),
    }
