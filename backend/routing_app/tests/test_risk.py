"""Tests for the weather risk engine."""

import pytest

from routing_app.services.risk import assess, classify_rain, classify_snow, classify_wind
from routing_app.types import RiskLevel


@pytest.mark.parametrize(
    ("wind_mph", "expected"),
    [
        (24.9, RiskLevel.LOW),
        (25.0, RiskLevel.MODERATE),
        (25.1, RiskLevel.MODERATE),
        (34.9, RiskLevel.MODERATE),
        (35.0, RiskLevel.HIGH),
        (35.1, RiskLevel.HIGH),
        (44.9, RiskLevel.HIGH),
        (45.0, RiskLevel.SEVERE),
        (45.1, RiskLevel.SEVERE),
        (54.9, RiskLevel.SEVERE),
        (55.0, RiskLevel.NO_TRAVEL),
        (55.1, RiskLevel.NO_TRAVEL),
    ],
)
def test_classify_wind_boundaries(wind_mph: float, expected: RiskLevel) -> None:
    assert classify_wind(wind_mph) == expected


@pytest.mark.parametrize(
    ("rain_in_hr", "expected"),
    [
        (0.09, RiskLevel.LOW),
        (0.10, RiskLevel.MODERATE),
        (0.11, RiskLevel.MODERATE),
        (0.24, RiskLevel.MODERATE),
        (0.25, RiskLevel.HIGH),
        (0.26, RiskLevel.HIGH),
        (0.49, RiskLevel.HIGH),
        (0.50, RiskLevel.SEVERE),
        (0.51, RiskLevel.SEVERE),
        (1.00, RiskLevel.SEVERE),
        (1.01, RiskLevel.NO_TRAVEL),
    ],
)
def test_classify_rain_boundaries(rain_in_hr: float, expected: RiskLevel) -> None:
    assert classify_rain(rain_in_hr) == expected


@pytest.mark.parametrize(
    ("snow_in_hr", "expected"),
    [
        (0.49, RiskLevel.LOW),
        (0.50, RiskLevel.MODERATE),
        (0.51, RiskLevel.MODERATE),
        (0.99, RiskLevel.MODERATE),
        (1.00, RiskLevel.HIGH),
        (1.01, RiskLevel.HIGH),
        (1.99, RiskLevel.HIGH),
        (2.00, RiskLevel.SEVERE),
        (2.01, RiskLevel.SEVERE),
        (3.00, RiskLevel.SEVERE),
        (3.01, RiskLevel.NO_TRAVEL),
    ],
)
def test_classify_snow_boundaries(snow_in_hr: float, expected: RiskLevel) -> None:
    assert classify_snow(snow_in_hr) == expected


@pytest.mark.parametrize(
    ("wind_mph", "load_lbs", "expected"),
    [
        (55.0, 0.0, RiskLevel.NO_TRAVEL),
        (55.0, 10_000.0, RiskLevel.NO_TRAVEL),
        (55.0, 80_000.0, RiskLevel.NO_TRAVEL),
        (45.0, 30_000.0, RiskLevel.SEVERE),
        (45.0, 30_001.0, RiskLevel.NO_TRAVEL),
        (54.0, 30_000.0, RiskLevel.SEVERE),
        (54.0, 30_001.0, RiskLevel.NO_TRAVEL),
        (35.0, 40_000.0, RiskLevel.HIGH),
        (35.0, 40_001.0, RiskLevel.SEVERE),
        (44.0, 40_000.0, RiskLevel.HIGH),
        (44.0, 40_001.0, RiskLevel.SEVERE),
        (34.9, 80_000.0, RiskLevel.MODERATE),
        (20.0, 80_000.0, RiskLevel.LOW),
    ],
)
def test_assess_load_rules(wind_mph: float, load_lbs: float, expected: RiskLevel) -> None:
    level, _ = assess(wind_mph, 0.0, 0.0, load_lbs)
    assert level == expected


def test_worst_metric_wins_and_load_never_lowers() -> None:
    level, _ = assess(10.0, 0.6, 1.2, 10_000.0)
    assert level == RiskLevel.SEVERE

    # Load rule at wind 40 + >40,000 lb suggests Severe, but rain > 1.00 is already No Travel.
    level_high_rain, reasons = assess(40.0, 1.01, 0.0, 45_000.0)
    assert level_high_rain == RiskLevel.NO_TRAVEL
    assert any("load" in r.lower() for r in reasons)


def test_reasons_mention_load_rule_and_calm_default() -> None:
    _, heavy_reasons = assess(46.0, 0.0, 0.0, 35_000.0)
    assert any("35,000 lb load" in r for r in heavy_reasons)

    level, calm_reasons = assess(5.0, 0.0, 0.0, 40_000.0)
    assert level == RiskLevel.LOW
    assert calm_reasons == ["Conditions within normal limits"]
