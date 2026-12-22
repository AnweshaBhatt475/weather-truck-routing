"""Open-Meteo forecast client with batching, caching, hourly interpolation, and NWS fallback.

Weather variable notes:
- Sustained wind (`wind_speed_10m`) is used, not wind gusts.
- With `precipitation_unit=inch`, both `rain` and `snowfall` are inches accumulated
  over the preceding hour, which equals inches per hour (in/hr).
- `snowfall` is snow depth in inches, not liquid water equivalent.
- If Open-Meteo returns HTTP 429 (common on shared cloud-host IPs), this module
  automatically falls back to the US National Weather Service (`api.weather.gov`)
  `forecastGridData` endpoint, which is free and requires no API key.
"""

from bisect import bisect_right
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
import logging
import math
import re
from typing import Any

from django.core.cache import cache
import requests

from routing_app.clients.http import ExternalAPIError, get_json
from routing_app.types import WeatherSample

logger = logging.getLogger(__name__)

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
NWS_POINTS_URL = "https://api.weather.gov/points/{lat:.4f},{lng:.4f}"
NWS_USER_AGENT = "WeatherTruckRouting/1.0 (https://weather-truck-routing-nu.vercel.app)"
NWS_TIMEOUT_SECONDS = 5
NWS_MAX_WORKERS = 16
# Round NWS fallback lookups to 0.5 deg (~34 mi) so long routes stay well under Gunicorn's 30s timeout.
NWS_GRID_ROUND_DEG = 0.5
OPEN_METEO_COOLDOWN_KEY = "wx:open_meteo_rate_limited"
OPEN_METEO_COOLDOWN_SECONDS = 300
CHUNK_SIZE = 50
CACHE_TIMEOUT_SECONDS = 3600

_ISO_DURATION_RE = re.compile(r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$")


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


def _parse_iso_duration_hours(duration: str) -> float:
    match = _ISO_DURATION_RE.match(duration)
    if not match:
        return 1.0
    days = int(match.group(1) or 0)
    hours = int(match.group(2) or 0)
    minutes = int(match.group(3) or 0)
    seconds = int(match.group(4) or 0)
    total_hours = days * 24 + hours + minutes / 60.0 + seconds / 3600.0
    return max(total_hours, 1.0)


def _convert_nws_wind_to_mph(value: float, uom: str) -> float:
    u = uom.lower()
    if "km_h" in u or "km/h" in u:
        return value * 0.621371
    if "m_s" in u or "m/s" in u:
        return value * 2.23694
    if "kn" in u or "kt" in u:
        return value * 1.15078
    return value


def _convert_nws_precip_to_inches(value: float, uom: str) -> float:
    u = uom.lower()
    if "mm" in u:
        return value / 25.4
    if "cm" in u:
        return value / 2.54
    if u.endswith(":m"):
        return value * 39.3701
    return value


def _expand_nws_layer(
    layer: dict[str, Any] | None,
    *,
    is_rate: bool,
    converter: Any,
) -> dict[datetime, float]:
    """Expand NWS grid `values` validTime intervals into hourly UTC buckets."""
    if not layer:
        return {}
    uom = str(layer.get("uom", ""))
    hourly: dict[datetime, float] = {}
    for entry in layer.get("values") or []:
        raw_val = entry.get("value")
        valid_time = entry.get("validTime")
        if raw_val is None or not valid_time or "/" not in valid_time:
            continue
        start_str, dur_str = valid_time.split("/", 1)
        try:
            start_dt = _parse_utc_time(start_str).replace(minute=0, second=0, microsecond=0)
            dur_hours = _parse_iso_duration_hours(dur_str)
            converted = converter(float(raw_val), uom)
        except (TypeError, ValueError):
            continue
        per_hour = converted / dur_hours if is_rate else converted
        steps = max(1, int(round(dur_hours)))
        for h in range(steps):
            hourly[start_dt + timedelta(hours=h)] = max(0.0, per_hour)
    return hourly


def _parse_nws_grid_series(payload: dict[str, Any]) -> dict[str, list[Any]]:
    props = payload.get("properties") or {}
    wind_map = _expand_nws_layer(
        props.get("windSpeed"), is_rate=False, converter=_convert_nws_wind_to_mph
    )
    qpf_map = _expand_nws_layer(
        props.get("quantitativePrecipitation"),
        is_rate=True,
        converter=_convert_nws_precip_to_inches,
    )
    snow_map = _expand_nws_layer(
        props.get("snowfallAmount"),
        is_rate=True,
        converter=_convert_nws_precip_to_inches,
    )

    all_times = sorted(set(wind_map.keys()) | set(qpf_map.keys()) | set(snow_map.keys()))
    if not all_times:
        return {"times": [], "wind": [], "rain": [], "snow": []}

    wind: list[float] = []
    rain: list[float] = []
    snow: list[float] = []
    for t in all_times:
        w = wind_map.get(t, 0.0)
        s = snow_map.get(t, 0.0)
        q = qpf_map.get(t, 0.0)
        # Avoid double-counting liquid equivalent as rain when snowfall is reported.
        r = 0.0 if s > 0.0 else q
        wind.append(w)
        rain.append(r)
        snow.append(s)

    return {"times": all_times, "wind": wind, "rain": rain, "snow": snow}


def _fetch_single_nws_point(
    session: requests.Session,
    lat: float,
    lng: float,
) -> dict[str, list[Any]]:
    empty: dict[str, list[Any]] = {"times": [], "wind": [], "rain": [], "snow": []}

    try:
        points_resp = session.get(
            NWS_POINTS_URL.format(lat=lat, lng=lng),
            timeout=NWS_TIMEOUT_SECONDS,
        )
        if not points_resp.ok:
            return empty
        props = (points_resp.json() or {}).get("properties") or {}
        grid_url = props.get("forecastGridData")
        if not grid_url:
            return empty

        grid_cache_key = f"nws_grid:{grid_url}"
        cached_grid = cache.get(grid_cache_key)
        if cached_grid is not None:
            return cached_grid

        grid_resp = session.get(grid_url, timeout=NWS_TIMEOUT_SECONDS)
        if not grid_resp.ok:
            return empty
        series = _parse_nws_grid_series(grid_resp.json() or {})
        if series["times"]:
            cache.set(grid_cache_key, series, timeout=CACHE_TIMEOUT_SECONDS)
        return series
    except requests.RequestException:
        return empty
    except ValueError:
        return empty


def _nws_bucket_key(lat: float, lng: float) -> tuple[float, float]:
    step = NWS_GRID_ROUND_DEG
    return (round(lat / step) * step, round(lng / step) * step)


def _fetch_nws_batch(
    items: list[tuple[str, tuple[float, float, list[int]]]],
) -> list[dict[str, list[Any]]]:
    """Fetch hourly series from api.weather.gov in parallel using coarse grid dedup."""
    empty: dict[str, list[Any]] = {"times": [], "wind": [], "rain": [], "snow": []}
    unique_buckets: dict[tuple[float, float], tuple[float, float]] = {}
    key_to_bucket: dict[str, tuple[float, float]] = {}
    bucket_results: dict[tuple[float, float], dict[str, list[Any]]] = {}

    for key, (lat, lng, _) in items:
        bucket = _nws_bucket_key(lat, lng)
        key_to_bucket[key] = bucket
        if bucket not in unique_buckets:
            cached = cache.get(f"nws_b:{bucket[0]:.1f}:{bucket[1]:.1f}")
            if cached is not None:
                bucket_results[bucket] = cached
            else:
                unique_buckets[bucket] = bucket

    if unique_buckets:
        with requests.Session() as session:
            session.headers.update(
                {"User-Agent": NWS_USER_AGENT, "Accept": "application/geo+json"}
            )
            with ThreadPoolExecutor(max_workers=NWS_MAX_WORKERS) as executor:
                future_to_bucket = {
                    executor.submit(_fetch_single_nws_point, session, blat, blng): bucket
                    for bucket, (blat, blng) in unique_buckets.items()
                }
                for future in as_completed(future_to_bucket):
                    bucket = future_to_bucket[future]
                    try:
                        series = future.result()
                    except Exception:
                        series = empty
                    bucket_results[bucket] = series
                    if series["times"]:
                        cache.set(
                            f"nws_b:{bucket[0]:.1f}:{bucket[1]:.1f}",
                            series,
                            timeout=CACHE_TIMEOUT_SECONDS,
                        )

    return [bucket_results.get(key_to_bucket[key], empty) for key, _ in items]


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

    use_nws = bool(cache.get(OPEN_METEO_COOLDOWN_KEY))
    missing_items = list(missing_by_key.items())
    for start in range(0, len(missing_items), CHUNK_SIZE):
        chunk = missing_items[start : start + CHUNK_SIZE]

        if use_nws:
            remaining = missing_items[start:]
            items = _fetch_nws_batch(remaining)
            if not any(series["times"] for series in items):
                raise ExternalAPIError(
                    "Weather forecast unavailable from both Open-Meteo and NWS"
                )
            for (key, (_, _, indices)), series in zip(remaining, items):
                if series["times"]:
                    cache.set(key, series, timeout=CACHE_TIMEOUT_SECONDS)
                for idx in indices:
                    results[idx] = series
            break

        try:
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
                timeout=6,
                retries=1,
                retry_on_429=False,
            )
            raw_items = raw if isinstance(raw, list) else [raw]
            if len(raw_items) != len(chunk):
                raise ExternalAPIError("Unexpected response length from weather API")
            items = [_parse_series(item) for item in raw_items]
        except ExternalAPIError as exc:
            err_msg = str(exc)
            if "HTTP 429" in err_msg or "HTTP 5" in err_msg:
                logger.warning(
                    "Open-Meteo unavailable (%s); falling back to api.weather.gov",
                    err_msg,
                )
                cache.set(OPEN_METEO_COOLDOWN_KEY, True, timeout=OPEN_METEO_COOLDOWN_SECONDS)
                use_nws = True
                remaining = missing_items[start:]
                items = _fetch_nws_batch(remaining)
                if not any(series["times"] for series in items):
                    raise ExternalAPIError(
                        "Weather forecast unavailable from both Open-Meteo and NWS"
                    )
                for (key, (_, _, indices)), series in zip(remaining, items):
                    if series["times"]:
                        cache.set(key, series, timeout=CACHE_TIMEOUT_SECONDS)
                    for idx in indices:
                        results[idx] = series
                break
            raise

        for (key, (_, _, indices)), series in zip(chunk, items):
            if series["times"]:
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
