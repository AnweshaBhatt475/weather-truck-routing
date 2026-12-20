"""DRF serializers for trip routing API requests."""

from datetime import datetime, timedelta, timezone
import math
from typing import Any

from django.utils.dateparse import parse_datetime
from rest_framework import serializers


class LocationField(serializers.Field):
    """Accept either a non-empty place query (<=200 chars) or a {lat, lng} dict."""

    def to_internal_value(self, data: Any) -> str | dict[str, Any]:
        if isinstance(data, str):
            if not data.strip():
                raise serializers.ValidationError("Location string must not be empty.")
            if len(data) > 200:
                raise serializers.ValidationError("Location string must be at most 200 characters.")
            return data

        if isinstance(data, dict):
            if "lat" not in data or "lng" not in data:
                raise serializers.ValidationError("Location object must include 'lat' and 'lng'.")
            raw_lat = data["lat"]
            raw_lng = data["lng"]
            if isinstance(raw_lat, bool) or isinstance(raw_lng, bool):
                raise serializers.ValidationError("'lat' and 'lng' must be numbers.")
            try:
                lat = float(raw_lat)
                lng = float(raw_lng)
            except (TypeError, ValueError):
                raise serializers.ValidationError("'lat' and 'lng' must be numbers.") from None
            if not (math.isfinite(lat) and math.isfinite(lng)):
                raise serializers.ValidationError("'lat' and 'lng' must be finite numbers.")
            if not (-90.0 <= lat <= 90.0):
                raise serializers.ValidationError("'lat' must be between -90 and 90.")
            if not (-180.0 <= lng <= 180.0):
                raise serializers.ValidationError("'lng' must be between -180 and 180.")
            return data

        raise serializers.ValidationError(
            "Location must be a non-empty string or an object with 'lat' and 'lng'."
        )

    def to_representation(self, value: Any) -> Any:
        return value


class AnalyzeRequestSerializer(serializers.Serializer):
    """Validate inputs for POST /api/analyze/."""

    origin = LocationField()
    destination = LocationField()
    departure_time = serializers.CharField()
    load_lbs = serializers.FloatField()
    interval_miles = serializers.IntegerField(default=25)

    def validate_departure_time(self, value: str) -> datetime:
        dt = parse_datetime(value)
        if dt is None:
            raise serializers.ValidationError("departure_time must be a valid ISO 8601 datetime.")
        if dt.tzinfo is None or dt.utcoffset() is None:
            raise serializers.ValidationError(
                "departure_time must include a timezone offset, e.g. 2026-12-21T08:00:00Z"
            )
        return dt.astimezone(timezone.utc)

    def validate_load_lbs(self, value: float) -> float:
        if not math.isfinite(value) or value <= 0 or value > 150_000:
            raise serializers.ValidationError(
                "load_lbs must be greater than 0 and at most 150000."
            )
        return value

    def validate_interval_miles(self, value: int) -> int:
        if value not in (10, 25, 50):
            raise serializers.ValidationError("interval_miles must be one of 10, 25, or 50.")
        return value

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        departure_utc: datetime = attrs.pop("departure_time")
        now = datetime.now(timezone.utc)
        if departure_utc < now - timedelta(hours=1):
            raise serializers.ValidationError(
                {"departure_time": "departure_time cannot be more than 1 hour in the past."}
            )
        if departure_utc > now + timedelta(days=15):
            raise serializers.ValidationError(
                {
                    "departure_time": (
                        "departure_time cannot be more than 15 days in the future "
                        "(the forecast window is 16 days)."
                    )
                }
            )
        attrs["departure_utc"] = departure_utc
        return attrs
