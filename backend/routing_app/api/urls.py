"""URL routing for the routing_app API."""

from django.urls import path

from routing_app.api.views import AnalyzeView, GeocodeView, HealthView, HeatmapView

urlpatterns = [
    path("health/", HealthView.as_view(), name="health"),
    path("geocode/", GeocodeView.as_view(), name="geocode"),
    path("analyze/", AnalyzeView.as_view(), name="analyze"),
    path("heatmap/", HeatmapView.as_view(), name="heatmap"),
]
