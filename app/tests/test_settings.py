"""Smoke tests for the Django project configuration."""

from django.conf import settings
from django.core.management import call_command


def test_settings_use_postgres() -> None:
    assert settings.DATABASES["default"]["ENGINE"] == "django.db.backends.postgresql"


def test_system_check_passes() -> None:
    call_command("check")
