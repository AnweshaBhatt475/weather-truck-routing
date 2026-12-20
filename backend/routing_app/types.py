from dataclasses import dataclass, field
from datetime import datetime
from enum import IntEnum


class RiskLevel(IntEnum):
    """Ordered so max() and comparisons work: higher = worse."""
    LOW = 0
    MODERATE = 1
    HIGH = 2
    SEVERE = 3
    NO_TRAVEL = 4

    @property
    def label(self) -> str:
        return self.name.replace("_", " ").title()


@dataclass
class WeatherSample:
    wind_mph: float
    rain_in_hr: float
    snow_in_hr: float
    forecast_unavailable: bool = False


@dataclass
class Checkpoint:
    index: int
    mile: float            # distance from the start along the route
    lat: float
    lng: float
    eta: datetime          # timezone-aware UTC
    segment_miles: float   # miles from this checkpoint to the next one (0 for the last)
    weather: WeatherSample | None = None
    risk: RiskLevel | None = None
    reasons: list[str] = field(default_factory=list)


@dataclass
class RouteSummary:
    route_id: str
    distance_miles: float
    duration_seconds: float
    arrival: datetime                      # timezone-aware UTC
    miles_by_level: dict[RiskLevel, float] # every RiskLevel present as a key, default 0.0
    unknown_miles: float                   # miles whose forecast is unavailable
    avg_risk: float                        # distance-weighted, 0-4, known miles only
    blocked: bool                          # True if any NO_TRAVEL miles
