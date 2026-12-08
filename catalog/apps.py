"""Django application configuration for the catalog app."""

from django.apps import AppConfig


class CatalogConfig(AppConfig):
    """Configuration metadata for the catalog application."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "catalog"
