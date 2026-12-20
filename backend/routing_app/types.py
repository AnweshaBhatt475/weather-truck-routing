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
