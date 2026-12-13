"""App configuration for reports."""

from django.apps import AppConfig


class ReportsConfig(AppConfig):
    """Configuration for the bug reports application."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "reports"
