"""
Weather risk engine. Pure functions, no I/O.

Boundary rule (documented decision):
  Each band includes its lower bound. The top "No Travel" band uses a
  strict ">" for rain and snow, exactly as the spec writes it, and ">="
  for wind. So rain of exactly 0.25 in/hr is High, rain of exactly 1.00
  is Severe, and rain of 1.01 is No Travel.
"""
from routing_app.types import RiskLevel

# Load rule thresholds (lb)
HEAVY_LOAD_NO_TRAVEL_LBS = 30_000   # with wind 45-54 mph
HEAVY_LOAD_SEVERE_LBS = 40_000      # with wind 35-44 mph


def classify_wind(mph: float) -> RiskLevel:
    if mph >= 55:
        return RiskLevel.NO_TRAVEL
    if mph >= 45:
        return RiskLevel.SEVERE
    if mph >= 35:
        return RiskLevel.HIGH
    if mph >= 25:
        return RiskLevel.MODERATE
    return RiskLevel.LOW


def classify_rain(in_per_hr: float) -> RiskLevel:
    if in_per_hr > 1.00:
        return RiskLevel.NO_TRAVEL
    if in_per_hr >= 0.50:
        return RiskLevel.SEVERE
    if in_per_hr >= 0.25:
        return RiskLevel.HIGH
    if in_per_hr >= 0.10:
        return RiskLevel.MODERATE
    return RiskLevel.LOW


def classify_snow(in_per_hr: float) -> RiskLevel:
    if in_per_hr > 3.0:
        return RiskLevel.NO_TRAVEL
    if in_per_hr >= 2.0:
        return RiskLevel.SEVERE
    if in_per_hr >= 1.0:
        return RiskLevel.HIGH
    if in_per_hr >= 0.5:
        return RiskLevel.MODERATE
    return RiskLevel.LOW


def assess(wind_mph: float, rain_in_hr: float, snow_in_hr: float,
           load_lbs: float) -> tuple[RiskLevel, list[str]]:
    """
    Return (risk level, human-readable reasons).

    1. Classify wind, rain and snow separately.
    2. Take the worst of the three.
    3. Apply the load rules as escalations (take the max again).
    """
    wind_level = classify_wind(wind_mph)
    rain_level = classify_rain(rain_in_hr)
    snow_level = classify_snow(snow_in_hr)
    level = max(wind_level, rain_level, snow_level)

    reasons: list[str] = []
    if wind_level > RiskLevel.LOW:
        reasons.append(f"Wind {wind_mph:g} mph -> {wind_level.label}")
    if rain_level > RiskLevel.LOW:
        reasons.append(f"Rain {rain_in_hr:g} in/hr -> {rain_level.label}")
    if snow_level > RiskLevel.LOW:
        reasons.append(f"Snow {snow_in_hr:g} in/hr -> {snow_level.label}")

    # Load rules (wind >= 55 is already No Travel for any load above)
    if 45 <= wind_mph < 55 and load_lbs > HEAVY_LOAD_NO_TRAVEL_LBS:
        level = max(level, RiskLevel.NO_TRAVEL)
        reasons.append(
            f"Wind {wind_mph:g} mph with {load_lbs:,.0f} lb load "
            f"(over {HEAVY_LOAD_NO_TRAVEL_LBS:,} lb) -> No Travel"
        )
    elif 35 <= wind_mph < 45 and load_lbs > HEAVY_LOAD_SEVERE_LBS:
        level = max(level, RiskLevel.SEVERE)
        reasons.append(
            f"Wind {wind_mph:g} mph with {load_lbs:,.0f} lb load "
            f"(over {HEAVY_LOAD_SEVERE_LBS:,} lb) -> Severe"
        )

    if not reasons:
        reasons.append("Conditions within normal limits")
    return level, reasons