"""Tests for Open-Meteo weather client, batching, caching, and interpolation."""

from datetime import datetime, timezone
from typing import Any

from django.core.cache import cache
from django.test import override_settings
import pytest

from routing_app.clients import weather


@pytest.fixture(autouse=True)
def _clear_locmem_cache():
    with override_settings(
        CACHES={
            "default": {
                "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
                "LOCATION": "test-weather-cache",
            }
        }
    ):
        cache.clear()
        yield
        cache.clear()


def _make_series() -> dict[str, list[Any]]:
    return {
        "times": [
            datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc),
            datetime(2026, 12, 20, 13, 0, tzinfo=timezone.utc),
            datetime(2026, 12, 20, 14, 0, tzinfo=timezone.utc),
        ],
        "wind": [10.0, 20.0, 30.0],
        "rain": [0.0, 0.4, 0.8],
        "snow": [0.0, 1.0, 2.0],
    }


def _make_open_meteo_payload(
    wind: list[float | None] | None = None,
    rain: list[float | None] | None = None,
    snow: list[float | None] | None = None,
) -> dict[str, Any]:
    return {
        "hourly": {
            "time": ["2026-12-20T12:00", "2026-12-20T13:00"],
            "wind_speed_10m": wind if wind is not None else [15.0, 25.0],
            "rain": rain if rain is not None else [0.1, 0.2],
            "snowfall": snow if snow is not None else [0.0, 0.5],
        }
    }


def test_interpolate_sample_exact_halfway_and_out_of_range() -> None:
    series = _make_series()

    exact = weather.interpolate_sample(
        series, datetime(2026, 12, 20, 13, 0, tzinfo=timezone.utc)
    )
    assert exact.forecast_unavailable is False
    assert exact.wind_mph == pytest.approx(20.0)
    assert exact.rain_in_hr == pytest.approx(0.4)
    assert exact.snow_in_hr == pytest.approx(1.0)

    halfway = weather.interpolate_sample(
        series, datetime(2026, 12, 20, 12, 30, tzinfo=timezone.utc)
    )
    assert halfway.forecast_unavailable is False
    assert halfway.wind_mph == pytest.approx(15.0)
    assert halfway.rain_in_hr == pytest.approx(0.2)
    assert halfway.snow_in_hr == pytest.approx(0.5)

    before = weather.interpolate_sample(
        series, datetime(2026, 12, 20, 11, 59, tzinfo=timezone.utc)
    )
    assert before.forecast_unavailable is True
    assert (before.wind_mph, before.rain_in_hr, before.snow_in_hr) == (0.0, 0.0, 0.0)

    after = weather.interpolate_sample(
        series, datetime(2026, 12, 20, 14, 1, tzinfo=timezone.utc)
    )
    assert after.forecast_unavailable is True
    assert (after.wind_mph, after.rain_in_hr, after.snow_in_hr) == (0.0, 0.0, 0.0)


def test_single_vs_list_normalization_and_none_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    single_payload = _make_open_meteo_payload(
        wind=[None, 12.0],
        rain=[0.2, None],
        snow=[None, None],
    )
    monkeypatch.setattr(
        weather, "get_json", lambda url, params=None, **kwargs: single_payload
    )

    single_result = weather.fetch_hourly_series([(40.0, -90.0)])
    assert len(single_result) == 1
    assert single_result[0]["times"] == [
        datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc),
        datetime(2026, 12, 20, 13, 0, tzinfo=timezone.utc),
    ]
    assert single_result[0]["wind"] == [0.0, 12.0]
    assert single_result[0]["rain"] == [0.2, 0.0]
    assert single_result[0]["snow"] == [0.0, 0.0]

    list_payload = [
        _make_open_meteo_payload(wind=[5.0, 10.0]),
        _make_open_meteo_payload(wind=[20.0, 30.0]),
    ]
    monkeypatch.setattr(
        weather, "get_json", lambda url, params=None, **kwargs: list_payload
    )

    multi_result = weather.fetch_hourly_series([(41.0, -91.0), (42.0, -92.0)])
    assert len(multi_result) == 2
    assert multi_result[0]["wind"] == [5.0, 10.0]
    assert multi_result[1]["wind"] == [20.0, 30.0]


def test_batching_120_coords_makes_3_requests_of_at_most_50(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    batch_sizes: list[int] = []

    def fake_get_json(
        url: str, params: dict[str, Any] | None = None, **kwargs: Any
    ) -> list[dict[str, Any]]:
        assert params is not None
        lats = params["latitude"].split(",")
        batch_sizes.append(len(lats))
        return [_make_open_meteo_payload() for _ in lats]

    monkeypatch.setattr(weather, "get_json", fake_get_json)

    coords = [(35.0 + i * 0.1, -90.0) for i in range(120)]
    results = weather.fetch_hourly_series(coords)

    assert len(results) == 120
    assert batch_sizes == [50, 50, 20]
    assert all(size <= 50 for size in batch_sizes)


def test_caching_avoids_duplicate_requests(monkeypatch: pytest.MonkeyPatch) -> None:
    call_count = 0

    def fake_get_json(
        url: str, params: dict[str, Any] | None = None, **kwargs: Any
    ) -> list[dict[str, Any]]:
        nonlocal call_count
        call_count += 1
        assert params is not None
        lats = params["latitude"].split(",")
        return [_make_open_meteo_payload() for _ in lats]

    monkeypatch.setattr(weather, "get_json", fake_get_json)

    coords = [(40.12, -88.34), (41.56, -87.78)]
    first = weather.fetch_hourly_series(coords)
    second = weather.fetch_hourly_series(coords)

    assert call_count == 1
    assert second == first
