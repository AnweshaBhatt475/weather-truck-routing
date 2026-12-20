"""DRF API views for health checks, geocoding autocomplete, and trip analysis."""

import logging

from django.conf import settings
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from routing_app.api.serializers import AnalyzeRequestSerializer
from routing_app.clients.geocoding import autocomplete
from routing_app.clients.http import ExternalAPIError
from routing_app.services.analyze import analyze_trip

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
