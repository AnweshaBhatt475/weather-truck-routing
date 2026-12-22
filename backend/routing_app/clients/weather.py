"""Open-Meteo forecast client with batching, caching, and hourly interpolation.

Weather variable notes:
- Sustained wind (`wind_speed_10m`) is used, not wind gusts.
- With `precipitation_unit=inch`, both `rain` and `snowfall` are inches accumulated
  over the preceding hour, which equals inches per hour (in/hr).
- `snowfall` is snow depth in inches, not liquid water equivalent.
"""

from bisect import bisect_right
from datetime import datetime, timezone
import math
from typing import Any

from django.core.cache import cache

from routing_app.clients.http import ExternalAPIError, get_json
from routing_app.types import WeatherSample

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
CHUNK_SIZE = 50
CACHE_TIMEOUT_SECONDS = 3600


def _compute_forecast_window(
    start_utc: datetime | None,
    end_utc: datetime | None,
) -> tuple[int, int]:
    """Return minimal (past_days, forecast_days) covering [start_utc, end_utc]."""
    now_utc = datetime.now(timezone.utc)
    today_start = now_utc.replace(hour=0, minute=0, second=0, microsecond=0)

    if start_utc is None and end_utc is None:
        return (1, 16)

    past_days = 0
    if start_utc is not None:
        start_norm = (
            start_utc.astimezone(timezone.utc)
            if start_utc.tzinfo is not None
            else start_utc.replace(tzinfo=timezone.utc)
        )
        if start_norm < today_start:
            past_days = 1

    if end_utc is None:
        forecast_days = 16
    else:
        end_norm = (
            end_utc.astimezone(timezone.utc)
            if end_utc.tzinfo is not None
            else end_utc.replace(tzinfo=timezone.utc)
        )
        days_ahead = (end_norm - today_start).total_seconds() / 86400.0
        forecast_days = min(16, max(1, math.ceil(days_ahead) + 1))

    return (past_days, forecast_days)


def _series_covers_window(
    series: dict[str, list[Any]],
    start_utc: datetime | None,
    end_utc: datetime | None,
) -> bool:
    times: list[datetime] = series.get("times") or []
    if not times:
        return False
    if start_utc is not None:
        s = (
            start_utc.astimezone(timezone.utc)
            if start_utc.tzinfo is not None
            else start_utc.replace(tzinfo=timezone.utc)
        )
        if times[0] > s:
            return False
    if end_utc is not None:
        e = (
            end_utc.astimezone(timezone.utc)
            if end_utc.tzinfo is not None
            else end_utc.replace(tzinfo=timezone.utc)
        )
        if times[-1] < e:
            return False
    return True


def _parse_utc_time(value: str) -> datetime:
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None or dt.utcoffset() is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _parse_series(payload: dict[str, Any]) -> dict[str, list[Any]]:
    hourly = payload.get("hourly") or {}
    return {
        "times": [_parse_utc_time(t) for t in hourly.get("time", [])],
        "wind": [0.0 if v is None else float(v) for v in hourly.get("wind_speed_10m", [])],
        "rain": [0.0 if v is None else float(v) for v in hourly.get("rain", [])],
        "snow": [0.0 if v is None else float(v) for v in hourly.get("snowfall", [])],
    }


def fetch_hourly_series(
    coords: list[tuple[float, float]],
    start_utc: datetime | None = None,
    end_utc: datetime | None = None,
) -> list[dict[str, list[Any]]]:
    """Fetch (or read from cache) hourly wind/rain/snow series for each (lat, lng)."""
    if not coords:
        return []

    current_utc_hour_iso = (
        datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0).isoformat()
    )
    past_days, forecast_days = _compute_forecast_window(start_utc, end_utc)

    results: list[dict[str, list[Any]] | None] = [None] * len(coords)
    missing_by_key: dict[str, tuple[float, float, list[int]]] = {}

    for idx, (lat, lng) in enumerate(coords):
        # Round to 0.1 deg (~7 mi) to deduplicate nearby checkpoints and maximize cache hits.
        key = f"wx:{lat:.1f}:{lng:.1f}:{current_utc_hour_iso}"
        cached = cache.get(key)
        if cached is not None and (
            (start_utc is None and end_utc is None)
            or _series_covers_window(cached, start_utc, end_utc)
        ):
            results[idx] = cached
        elif key in missing_by_key:
            missing_by_key[key][2].append(idx)
        else:
            missing_by_key[key] = (lat, lng, [idx])

    missing_items = list(missing_by_key.items())
    for start in range(0, len(missing_items), CHUNK_SIZE):
        chunk = missing_items[start : start + CHUNK_SIZE]
        raw = get_json(
            OPEN_METEO_URL,
            params={
                "latitude": ",".join(f"{lat:.2f}" for _, (lat, _, _) in chunk),
                "longitude": ",".join(f"{lng:.2f}" for _, (_, lng, _) in chunk),
                "hourly": "wind_speed_10m,rain,snowfall",
                "wind_speed_unit": "mph",
                "precipitation_unit": "inch",
                "timezone": "UTC",
                "past_days": past_days,
                "forecast_days": forecast_days,
            },
        )
        items = raw if isinstance(raw, list) else [raw]
        if len(items) != len(chunk):
            raise ExternalAPIError("Unexpected response length from weather API")

        for (key, (_, _, indices)), item in zip(chunk, items):
            series = _parse_series(item)
            cache.set(key, series, timeout=CACHE_TIMEOUT_SECONDS)
            for idx in indices:
                results[idx] = series

    return [series for series in results if series is not None]


def interpolate_sample(series: dict[str, list[Any]], eta: datetime) -> WeatherSample:
    """Linearly interpolate wind, rain, and snow at `eta` from an hourly series."""
    times: list[datetime] = series.get("times", [])
    if not times:
        return WeatherSample(0.0, 0.0, 0.0, forecast_unavailable=True)

    eta_utc = eta.astimezone(timezone.utc) if eta.tzinfo is not None else eta.replace(tzinfo=timezone.utc)
    if eta_utc < times[0] or eta_utc > times[-1]:
        return WeatherSample(0.0, 0.0, 0.0, forecast_unavailable=True)

    wind: list[float] = series["wind"]
    rain: list[float] = series["rain"]
    snow: list[float] = series["snow"]

    if eta_utc == times[-1]:
        return WeatherSample(
            wind_mph=wind[-1],
            rain_in_hr=rain[-1],
            snow_in_hr=snow[-1],
        )

    idx = bisect_right(times, eta_utc)
    t0, t1 = times[idx - 1], times[idx]
    span = (t1 - t0).total_seconds()
    frac = (eta_utc - t0).total_seconds() / span if span > 0 else 0.0

    return WeatherSample(
        wind_mph=wind[idx - 1] + frac * (wind[idx] - wind[idx - 1]),
        rain_in_hr=rain[idx - 1] + frac * (rain[idx] - rain[idx - 1]),
        snow_in_hr=snow[idx - 1] + frac * (snow[idx] - snow[idx - 1]),
    )


def get_weather_samples(
    points: list[tuple[float, float, datetime]],
) -> list[WeatherSample]:
    """Fetch weather series for (lat, lng, eta) points and interpolate each sample."""
    if not points:
        return []
    etas = [eta for _, _, eta in points]
    series_list = fetch_hourly_series(
        [(lat, lng) for lat, lng, _ in points],
        start_utc=min(etas),
        end_utc=max(etas),
    )
    return [
        interpolate_sample(series, eta)
        for series, (_, _, eta) in zip(series_list, points)
    ]
