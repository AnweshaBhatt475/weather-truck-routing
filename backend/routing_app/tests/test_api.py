"""API endpoint tests for health, geocoding, and route analysis."""

from datetime import datetime, timedelta, timezone
from typing import Any

from django.core.cache import cache
import pytest
from rest_framework.test import APIClient

from routing_app.api import views
from routing_app.clients.http import ExternalAPIError


@pytest.fixture(autouse=True)
def _clear_cache(settings: Any) -> Any:
    settings.CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "test-api-cache",
        }
    }
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def client() -> APIClient:
    return APIClient()


def _valid_payload(hours_ahead: float = 2.0) -> dict[str, Any]:
    dep = (datetime.now(timezone.utc) + timedelta(hours=hours_ahead)).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    return {
        "origin": "Chicago, IL",
        "destination": "Indianapolis, IN",
        "departure_time": dep,
        "load_lbs": 40000,
        "interval_miles": 25,
    }


def test_health_endpoint(client: APIClient) -> None:
    response = client.get("/api/health/")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_geocode_endpoint(
    client: APIClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    expected = [{"label": "Chicago, IL, United States", "lat": 41.8781, "lng": -87.6298}]
    calls: list[str] = []

    def fake_autocomplete(q: str) -> list[dict[str, Any]]:
        calls.append(q)
        return expected

    monkeypatch.setattr(views, "autocomplete", fake_autocomplete)

    res = client.get("/api/geocode/", {"q": "chi"})
    assert res.status_code == 200
    assert res.json() == {"results": expected}
    assert calls == ["chi"]

    calls.clear()
    short_res = client.get("/api/geocode/", {"q": "ch"})
    assert short_res.status_code == 200
    assert short_res.json() == {"results": []}
    assert calls == []

    def failing_autocomplete(q: str) -> list[dict[str, Any]]:
        raise ExternalAPIError("Geocode service unavailable")

    monkeypatch.setattr(views, "autocomplete", failing_autocomplete)
    err_res = client.get("/api/geocode/", {"q": "chicago"})
    assert err_res.status_code == 502
    assert "error" in err_res.json()


def test_analyze_valid_request_passes_expected_args(
    client: APIClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}
    fake_result = {
        "routes": [],
        "recommended_route_id": "A",
        "explanation": "Route A is the only route available.",
        "warnings": [],
    }

    def fake_analyze_trip(
        origin: Any,
        destination: Any,
        departure_utc: datetime,
        load_lbs: float,
        interval_miles: int,
    ) -> dict[str, Any]:
        captured["origin"] = origin
        captured["destination"] = destination
        captured["departure_utc"] = departure_utc
        captured["load_lbs"] = load_lbs
        captured["interval_miles"] = interval_miles
        return fake_result

    monkeypatch.setattr(views, "analyze_trip", fake_analyze_trip)

    payload = _valid_payload(hours_ahead=2.0)
    res = client.post("/api/analyze/", payload, format="json")

    assert res.status_code == 200
    assert res.json() == fake_result
    assert captured["origin"] == "Chicago, IL"
    assert captured["destination"] == "Indianapolis, IN"
    assert captured["departure_utc"].tzinfo == timezone.utc
    assert captured["load_lbs"] == 40000.0
    assert captured["interval_miles"] == 25


@pytest.mark.parametrize(
    "mutator",
    [
        lambda p: p.pop("origin"),
        lambda p: p.update({"load_lbs": 0}),
        lambda p: p.update({"load_lbs": -500}),
        lambda p: p.update({"load_lbs": 200000}),
        lambda p: p.update({"interval_miles": 7}),
        lambda p: p.update({"departure_time": "2026-12-21T08:00:00"}),
        lambda p: p.update({"departure_time": "not-a-timestamp"}),
        lambda p: p.update(
            {
                "departure_time": (
                    datetime.now(timezone.utc) - timedelta(hours=3)
                ).strftime("%Y-%m-%dT%H:%M:%SZ")
            }
        ),
        lambda p: p.update(
            {
                "departure_time": (
                    datetime.now(timezone.utc) + timedelta(days=20)
                ).strftime("%Y-%m-%dT%H:%M:%SZ")
            }
        ),
    ],
)
def test_analyze_invalid_requests_return_400_with_details(
    client: APIClient,
    mutator: Any,
) -> None:
    payload = _valid_payload()
    mutator(payload)
    res = client.post("/api/analyze/", payload, format="json")

    assert res.status_code == 400
    body = res.json()
    assert body["error"] == "Invalid request"
    assert "details" in body


def test_analyze_dict_origin_accepted_and_invalid_lat_rejected(
    client: APIClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    def fake_analyze_trip(
        origin: Any,
        destination: Any,
        departure_utc: datetime,
        load_lbs: float,
        interval_miles: int,
    ) -> dict[str, Any]:
        captured["origin"] = origin
        return {
            "routes": [],
            "recommended_route_id": "A",
            "explanation": "",
            "warnings": [],
        }

    monkeypatch.setattr(views, "analyze_trip", fake_analyze_trip)

    payload = _valid_payload()
    payload["origin"] = {"lat": 41.88, "lng": -87.63}
    res = client.post("/api/analyze/", payload, format="json")
    assert res.status_code == 200
    assert captured["origin"] == {"lat": 41.88, "lng": -87.63}

    bad_payload = _valid_payload()
    bad_payload["origin"] = {"lat": 123, "lng": -87.63}
    bad_res = client.post("/api/analyze/", bad_payload, format="json")
    assert bad_res.status_code == 400
    assert "details" in bad_res.json()


def test_analyze_error_mapping_and_secret_redaction(
    client: APIClient,
    monkeypatch: pytest.MonkeyPatch,
    settings: Any,
) -> None:
    settings.ROUTING_API_KEY = "SECRET123"
    settings.GEOCODE_KEY = "SECRET123"
    payload = _valid_payload()

    def raise_value_error(*args: Any) -> dict[str, Any]:
        raise ValueError("Bad coordinate value")

    monkeypatch.setattr(views, "analyze_trip", raise_value_error)
    res_400 = client.post("/api/analyze/", payload, format="json")
    assert res_400.status_code == 400
    assert res_400.json() == {"error": "Bad coordinate value"}

    def raise_external_error(*args: Any) -> dict[str, Any]:
        raise ExternalAPIError("Upstream failed with SECRET123")

    monkeypatch.setattr(views, "analyze_trip", raise_external_error)
    res_502 = client.post("/api/analyze/", payload, format="json")
    assert res_502.status_code == 502
    assert res_502.json()["retryable"] is True
    assert "SECRET123" not in res_502.content.decode("utf-8")

    def raise_runtime_error(*args: Any) -> dict[str, Any]:
        raise RuntimeError("sensitive internal stack SECRET123")

    monkeypatch.setattr(views, "analyze_trip", raise_runtime_error)
    res_500 = client.post("/api/analyze/", payload, format="json")
    assert res_500.status_code == 500
    assert res_500.json() == {"error": "Unexpected server error"}
    body_text = res_500.content.decode("utf-8")
    assert "sensitive internal stack" not in body_text
    assert "SECRET123" not in body_text


def _valid_heatmap_payload(hours_ahead: float = 2.0) -> dict[str, Any]:
    start = (datetime.now(timezone.utc) + timedelta(hours=hours_ahead)).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    return {
        "geometries": ["_p~iF~ps|U_ulLnnqC_mqNvxq`@"],
        "load_lbs": 40000,
        "start_time": start,
        "spacing_miles": 25,
        "include_lateral": True,
    }


def test_heatmap_valid_request_and_caching(
    client: APIClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []
    fake_collection = {
        "type": "FeatureCollection",
        "features": [],
        "meta": {"hours": 48, "point_count": 0},
    }

    def fake_build_heatmap(
        geometries: list[str],
        load_lbs: float,
        start_utc: datetime,
        spacing_miles: int,
        include_lateral: bool,
    ) -> dict[str, Any]:
        calls.append(
            {
                "geometries": geometries,
                "load_lbs": load_lbs,
                "start_utc": start_utc,
                "spacing_miles": spacing_miles,
                "include_lateral": include_lateral,
            }
        )
        return fake_collection

    monkeypatch.setattr(views, "build_heatmap", fake_build_heatmap)

    payload = _valid_heatmap_payload()
    first = client.post("/api/heatmap/", payload, format="json")
    second = client.post("/api/heatmap/", payload, format="json")

    assert first.status_code == 200
    assert first.json() == fake_collection
    assert second.status_code == 200
    assert second.json() == fake_collection
    assert len(calls) == 1
    assert calls[0]["geometries"] == payload["geometries"]
    assert calls[0]["load_lbs"] == 40000.0
    assert calls[0]["start_utc"].tzinfo == timezone.utc
    assert calls[0]["spacing_miles"] == 25
    assert calls[0]["include_lateral"] is True


@pytest.mark.parametrize(
    "mutator",
    [
        lambda p: p.update({"geometries": []}),
        lambda p: p.update({"geometries": ["a", "b", "c", "d"]}),
        lambda p: p.update({"load_lbs": 0}),
        lambda p: p.update({"start_time": "2026-12-21T08:00:00"}),
        lambda p: p.update(
            {
                "start_time": (
                    datetime.now(timezone.utc) - timedelta(hours=3)
                ).strftime("%Y-%m-%dT%H:%M:%SZ")
            }
        ),
        lambda p: p.update(
            {
                "start_time": (
                    datetime.now(timezone.utc) + timedelta(days=20)
                ).strftime("%Y-%m-%dT%H:%M:%SZ")
            }
        ),
        lambda p: p.update({"spacing_miles": 15}),
    ],
)
def test_heatmap_invalid_requests_return_400(
    client: APIClient,
    mutator: Any,
) -> None:
    payload = _valid_heatmap_payload()
    mutator(payload)
    res = client.post("/api/heatmap/", payload, format="json")

    assert res.status_code == 400
    body = res.json()
    assert body["error"] == "Invalid request"
    assert "details" in body


def test_heatmap_error_mapping(
    client: APIClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = _valid_heatmap_payload()

    def raise_value_error(*args: Any) -> dict[str, Any]:
        raise ValueError("Invalid polyline")

    monkeypatch.setattr(views, "build_heatmap", raise_value_error)
    res_400 = client.post("/api/heatmap/", payload, format="json")
    assert res_400.status_code == 400
    assert res_400.json() == {"error": "Invalid polyline"}

    def raise_external_error(*args: Any) -> dict[str, Any]:
        raise ExternalAPIError("Open-Meteo timeout")

    monkeypatch.setattr(views, "build_heatmap", raise_external_error)
    res_502 = client.post("/api/heatmap/", payload, format="json")
    assert res_502.status_code == 502
    assert res_502.json()["retryable"] is True

    def raise_runtime_error(*args: Any) -> dict[str, Any]:
        raise RuntimeError("secret internal failure")

    monkeypatch.setattr(views, "build_heatmap", raise_runtime_error)
    res_500 = client.post("/api/heatmap/", payload, format="json")
    assert res_500.status_code == 500
    assert res_500.json() == {"error": "Unexpected server error"}
    assert "secret internal failure" not in res_500.content.decode("utf-8")
