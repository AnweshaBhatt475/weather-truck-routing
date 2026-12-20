"""Tests for route risk scoring, ranking, explanation, and serialization."""

from datetime import datetime, timedelta, timezone
import json

import pytest

from routing_app.services.scoring import (
    apply_risk,
    build_explanation,
    checkpoint_to_dict,
    rank_routes,
    ranking_key,
    summarize_route,
    summary_to_dict,
)
from routing_app.types import Checkpoint, RiskLevel, RouteSummary, WeatherSample

DEPARTURE = datetime(2026, 6, 1, 8, 0, tzinfo=timezone.utc)


def _make_cp(
    index: int,
    mile: float,
    segment_miles: float,
    eta_minutes: int = 0,
    weather: WeatherSample | None = None,
    risk: RiskLevel | None = None,
    reasons: list[str] | None = None,
) -> Checkpoint:
    return Checkpoint(
        index=index,
        mile=mile,
        lat=40.0 + index * 0.1,
        lng=-90.0,
        eta=DEPARTURE + timedelta(minutes=eta_minutes),
        segment_miles=segment_miles,
        weather=weather,
        risk=risk,
        reasons=reasons if reasons is not None else [],
    )


def _make_summary(
    route_id: str,
    *,
    low: float = 0.0,
    moderate: float = 0.0,
    high: float = 0.0,
    severe: float = 0.0,
    no_travel: float = 0.0,
    unknown_miles: float = 0.0,
    avg_risk: float = 0.0,
    duration_seconds: float = 3600.0,
    distance_miles: float = 100.0,
    blocked: bool | None = None,
) -> RouteSummary:
    miles_by_level = {
        RiskLevel.LOW: low,
        RiskLevel.MODERATE: moderate,
        RiskLevel.HIGH: high,
        RiskLevel.SEVERE: severe,
        RiskLevel.NO_TRAVEL: no_travel,
    }
    return RouteSummary(
        route_id=route_id,
        distance_miles=distance_miles,
        duration_seconds=duration_seconds,
        arrival=DEPARTURE + timedelta(seconds=duration_seconds),
        miles_by_level=miles_by_level,
        unknown_miles=unknown_miles,
        avg_risk=avg_risk,
        blocked=blocked if blocked is not None else no_travel > 0,
    )


def test_apply_risk_handles_normal_unavailable_none_and_load() -> None:
    cp_ok = _make_cp(0, 0.0, 10.0, weather=WeatherSample(10.0, 0.0, 0.0))
    cp_unavail = _make_cp(
        1, 10.0, 10.0, weather=WeatherSample(50.0, 0.0, 0.0, forecast_unavailable=True)
    )
    cp_none = _make_cp(2, 20.0, 10.0, weather=None)
    cp_windy = _make_cp(3, 30.0, 0.0, weather=WeatherSample(40.0, 0.0, 0.0))

    light_cps = [cp_ok, cp_unavail, cp_none, cp_windy]
    apply_risk(light_cps, load_lbs=10_000.0)

    assert cp_ok.risk == RiskLevel.LOW
    assert cp_ok.reasons == ["Conditions within normal limits"]
    assert cp_unavail.risk is None
    assert cp_unavail.reasons == ["Forecast unavailable at ETA"]
    assert cp_none.risk is None
    assert cp_none.reasons == ["Forecast unavailable at ETA"]
    assert cp_windy.risk == RiskLevel.HIGH

    cp_heavy = _make_cp(0, 0.0, 10.0, weather=WeatherSample(40.0, 0.0, 0.0))
    apply_risk([cp_heavy], load_lbs=45_000.0)
    assert cp_heavy.risk == RiskLevel.SEVERE


def test_summarize_route_weights_unknowns_fallback_and_blocked() -> None:
    cps = [
        _make_cp(0, 0.0, 10.0, eta_minutes=0, risk=RiskLevel.LOW),
        _make_cp(1, 10.0, 30.0, eta_minutes=30, risk=RiskLevel.HIGH),
        _make_cp(2, 40.0, 15.0, eta_minutes=60, risk=None),
        _make_cp(3, 55.0, 0.0, eta_minutes=90, risk=RiskLevel.LOW),
    ]
    route = {"distance_miles": 55.0}
    summary = summarize_route("A", route, cps, DEPARTURE)

    total_known = sum(summary.miles_by_level.values())
    assert total_known + summary.unknown_miles == pytest.approx(sum(c.segment_miles for c in cps))
    assert summary.unknown_miles == pytest.approx(15.0)
    assert summary.avg_risk == pytest.approx((10 * 0 + 30 * 2) / 40)
    assert summary.blocked is False
    assert summary.arrival == DEPARTURE + timedelta(minutes=90)
    assert summary.duration_seconds == pytest.approx(5400.0)

    # Known segment miles sum to 0 -> plain mean of known risks.
    zero_seg_cps = [
        _make_cp(0, 0.0, 10.0, eta_minutes=0, risk=None),
        _make_cp(1, 10.0, 0.0, eta_minutes=10, risk=RiskLevel.SEVERE),
    ]
    zero_seg_summary = summarize_route("B", {"distance_miles": 10.0}, zero_seg_cps, DEPARTURE)
    assert zero_seg_summary.avg_risk == pytest.approx(float(RiskLevel.SEVERE))

    # Final checkpoint with segment_miles 0 and NO_TRAVEL still marks route blocked.
    blocked_cps = [
        _make_cp(0, 0.0, 20.0, eta_minutes=0, risk=RiskLevel.LOW),
        _make_cp(1, 20.0, 0.0, eta_minutes=20, risk=RiskLevel.NO_TRAVEL),
    ]
    blocked_summary = summarize_route("C", {"distance_miles": 20.0}, blocked_cps, DEPARTURE)
    assert blocked_summary.blocked is True


def test_ranking_key_and_rank_routes() -> None:
    # Fewest No Travel beats fewer Severe miles.
    no_travel_loser = _make_summary("A", no_travel=10.0, severe=0.0, duration_seconds=1000.0)
    severe_winner = _make_summary("B", no_travel=0.0, severe=40.0, duration_seconds=2000.0)
    assert rank_routes([no_travel_loser, severe_winner])[0].route_id == "B"

    # Hierarchy: Severe -> High -> avg_risk -> duration.
    s_high = _make_summary("A", high=10.0, avg_risk=1.0, duration_seconds=1000.0)
    s_low_high = _make_summary("B", high=0.0, avg_risk=2.0, duration_seconds=5000.0)
    assert rank_routes([s_high, s_low_high])[0].route_id == "B"

    # 2 severe miles rounds to 0 (5-mile rounding), so faster route wins.
    s_2mi = _make_summary("A", severe=2.0, duration_seconds=1000.0)
    s_0mi_slower = _make_summary("B", severe=0.0, duration_seconds=1500.0)
    assert rank_routes([s_0mi_slower, s_2mi])[0].route_id == "A"

    # Round-half-up at 2.5 miles -> bucket 1, losing to 0 miles (bucket 0).
    s_2_5mi = _make_summary("A", severe=2.5, duration_seconds=1000.0)
    s_0mi = _make_summary("B", severe=0.0, duration_seconds=1500.0)
    assert ranking_key(s_2_5mi)[1] == 1
    assert rank_routes([s_2_5mi, s_0mi])[0].route_id == "B"

    # Avg risk 1.00 vs 1.04 ties (both bucket 10), so faster wins; 1.00 vs 1.20 does not tie.
    s_100_slow = _make_summary("A", avg_risk=1.00, duration_seconds=2000.0)
    s_104_fast = _make_summary("B", avg_risk=1.04, duration_seconds=1500.0)
    assert rank_routes([s_100_slow, s_104_fast])[0].route_id == "B"

    s_120_fast = _make_summary("C", avg_risk=1.20, duration_seconds=500.0)
    assert rank_routes([s_120_fast, s_100_slow])[0].route_id == "A"

    # Exact tie broken by route_id.
    tie_b = _make_summary("B", low=50.0, duration_seconds=1800.0)
    tie_a = _make_summary("A", low=50.0, duration_seconds=1800.0)
    assert [s.route_id for s in rank_routes([tie_b, tie_a])] == ["A", "B"]

    # Single route returns itself.
    assert rank_routes([tie_b]) == [tie_b]


def test_build_explanation_variants() -> None:
    blocked_all = [
        _make_summary("A", no_travel=10.0),
        _make_summary("B", no_travel=20.0),
    ]
    exp_blocked = build_explanation(blocked_all)
    assert "no travel" in exp_blocked.lower()
    assert "delay" in exp_blocked.lower()

    winner = _make_summary("B", severe=0.0, duration_seconds=5320.0, unknown_miles=12.0)
    runner_up = _make_summary("A", severe=34.0, duration_seconds=4000.0)
    exp_slower = build_explanation([winner, runner_up])
    assert "Route B" in exp_slower
    assert "0" in exp_slower and "34" in exp_slower
    assert "22 min slower" in exp_slower
    assert "12 miles" in exp_slower and "no forecast yet" in exp_slower

    safe_fast = _make_summary("A", low=100.0, duration_seconds=3600.0)
    safe_slow = _make_summary("B", low=100.0, duration_seconds=4200.0)
    exp_fastest = build_explanation([safe_fast, safe_slow])
    assert "fastest" in exp_fastest.lower()

    exp_only = build_explanation([_make_summary("A", low=50.0)])
    assert "only route" in exp_only.lower()


def test_serialization_helpers_are_json_safe() -> None:
    summary = _make_summary("A", low=20.0, high=10.0, avg_risk=0.6667)
    s_dict = summary_to_dict(summary)
    assert set(s_dict["miles_by_level"].keys()) == {
        "low",
        "moderate",
        "high",
        "severe",
        "no_travel",
    }
    assert s_dict["avg_risk"] == 0.67
    assert s_dict["arrival"] == summary.arrival.isoformat()

    cp_none = _make_cp(0, 0.0, 10.0, weather=None, risk=None, reasons=["Forecast unavailable at ETA"])
    cp_ok = _make_cp(
        1,
        10.1234,
        0.0,
        weather=WeatherSample(26.0, 0.0, 0.0),
        risk=RiskLevel.MODERATE,
        reasons=["Wind 26 mph -> Moderate"],
    )
    c0 = checkpoint_to_dict(cp_none)
    c1 = checkpoint_to_dict(cp_ok)

    assert c0["wind_mph"] is None
    assert c0["forecast_unavailable"] is True
    assert c0["risk"] is None
    assert c0["risk_value"] is None
    assert c1["risk"] == "moderate"
    assert c1["risk_value"] == 1
    assert c1["forecast_unavailable"] is False

    json.dumps([s_dict, c0, c1])
