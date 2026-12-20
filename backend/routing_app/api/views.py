"""DRF API views for health checks, geocoding autocomplete, and trip analysis."""

from datetime import timezone
import hashlib
import json
import logging

from django.conf import settings
from django.core.cache import cache
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from routing_app.api.serializers import AnalyzeRequestSerializer, HeatmapRequestSerializer
from routing_app.clients.geocoding import autocomplete
from routing_app.clients.http import ExternalAPIError
from routing_app.services.analyze import analyze_trip
from routing_app.services.heatmap import build_heatmap

logger = logging.getLogger(__name__)


def _scrub_secrets(message: str) -> str:
    """Remove configured API keys if they ever appear in an error message."""
    cleaned = message
    for secret in (
        getattr(settings, "ROUTING_API_KEY", ""),
        getattr(settings, "GEOCODE_KEY", ""),
    ):
        if secret:
            cleaned = cleaned.replace(secret, "[REDACTED]")
    return cleaned


class HealthView(APIView):
    """Simple liveness check endpoint."""

    authentication_classes = []
    permission_classes = []

    def get(self, request: Request) -> Response:
        return Response({"status": "ok"}, status=status.HTTP_200_OK)


class GeocodeView(APIView):
    """Place autocomplete endpoint backed by Mapbox Geocoding."""

    authentication_classes = []
    permission_classes = []

    def get(self, request: Request) -> Response:
        query = request.query_params.get("q", "")
        if len(query.strip()) < 3:
            return Response({"results": []}, status=status.HTTP_200_OK)

        try:
            results = autocomplete(query)
        except ExternalAPIError as exc:
            return Response(
                {"error": _scrub_secrets(str(exc))},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        return Response({"results": results}, status=status.HTTP_200_OK)


class AnalyzeView(APIView):
    """Analyze weather risk across candidate truck routes."""

    authentication_classes = []
    permission_classes = []

    def post(self, request: Request) -> Response:
        serializer = AnalyzeRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {"error": "Invalid request", "details": serializer.errors},
                status=status.HTTP_400_BAD_REQUEST,
            )

        validated = serializer.validated_data
        try:
            result = analyze_trip(
                validated["origin"],
                validated["destination"],
                validated["departure_utc"],
                validated["load_lbs"],
                validated["interval_miles"],
            )
        except ValueError as exc:
            return Response(
                {"error": _scrub_secrets(str(exc))},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except ExternalAPIError as exc:
            return Response(
                {
                    "error": f"A routing or weather service failed: {_scrub_secrets(str(exc))}",
                    "retryable": True,
                },
                status=status.HTTP_502_BAD_GATEWAY,
            )
        except Exception:
            logger.exception("Unexpected error while analyzing trip")
            return Response(
                {"error": "Unexpected server error"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        return Response(result, status=status.HTTP_200_OK)


class HeatmapView(APIView):
    """Build a 48-hour corridor weather risk heatmap."""

    authentication_classes = []
    permission_classes = []

    def post(self, request: Request) -> Response:
        serializer = HeatmapRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {"error": "Invalid request", "details": serializer.errors},
                status=status.HTTP_400_BAD_REQUEST,
            )

        validated = serializer.validated_data
        start_hour_iso = (
            validated["start_utc"]
            .astimezone(timezone.utc)
            .replace(minute=0, second=0, microsecond=0)
            .isoformat()
        )
        cache_payload = json.dumps(
            {
                "geometries": validated["geometries"],
                "load_lbs": validated["load_lbs"],
                "start_hour_utc": start_hour_iso,
                "spacing_miles": validated["spacing_miles"],
                "include_lateral": validated["include_lateral"],
            },
            sort_keys=True,
        )
        cache_key = "heatmap:" + hashlib.sha256(cache_payload.encode("utf-8")).hexdigest()
        cached = cache.get(cache_key)
        if cached is not None:
            return Response(cached, status=status.HTTP_200_OK)

        try:
            result = build_heatmap(
                validated["geometries"],
                validated["load_lbs"],
                validated["start_utc"],
                validated["spacing_miles"],
                validated["include_lateral"],
            )
        except ValueError as exc:
            return Response(
                {"error": _scrub_secrets(str(exc))},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except ExternalAPIError as exc:
            return Response(
                {
                    "error": f"The weather service failed: {_scrub_secrets(str(exc))}",
                    "retryable": True,
                },
                status=status.HTTP_502_BAD_GATEWAY,
            )
        except Exception:
            logger.exception("Unexpected error while building heatmap")
            return Response(
                {"error": "Unexpected server error"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        cache.set(cache_key, result, timeout=600)
        return Response(result, status=status.HTTP_200_OK)
