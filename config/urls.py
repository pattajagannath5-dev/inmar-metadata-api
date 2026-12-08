"""Root URL configuration for the Inmar Retail Metadata & SKU REST API."""

import logging

from django.contrib import admin
from django.db import DatabaseError, connection
from django.http import HttpRequest, JsonResponse
from django.urls import include, path
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularRedocView,
    SpectacularSwaggerView,
)

from catalog.views import home_view

logger = logging.getLogger("catalog.health")


def health_check(_request: HttpRequest) -> JsonResponse:
    """Verify PostgreSQL connectivity and return service health status."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        return JsonResponse({"status": "ok", "database": "connected"}, status=200)
    except DatabaseError as exc:
        logger.error("Database health check failed: %s", exc)
        return JsonResponse({"status": "error", "database": "unavailable"}, status=503)


urlpatterns = [
    path("", home_view, name="home"),
    path("health/", health_check, name="health-check"),
    path("admin/", admin.site.urls),
    path("api/v1/", include("catalog.urls")),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    path("api/redoc/", SpectacularRedocView.as_view(url_name="schema"), name="redoc"),
]
