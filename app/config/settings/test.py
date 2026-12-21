"""Test settings — selected by pytest-django via pyproject.toml.

Inherits the shared base configuration rather than development settings so
tests run with production semantics (DEBUG=False, ALLOWED_HOSTS enforced —
pytest-django adds "testserver") and are hermetic: nothing here depends on
developer environment variables or local .env values.

PostgreSQL is unchanged. Tests that use the database (pytest.mark.django_db)
run against a throwaway "test_<name>" database that Django creates and
destroys — the development database is never touched.
"""

from .base import *  # noqa: F403

# Fixed insecure key: tests must not depend on SECRET_KEY.
SECRET_KEY = "django-insecure-test-suite-not-a-real-secret"

# Tests never run collectstatic — use the plain backend so {% static %}
# resolves to the unhashed path without a manifest.json, and point
# STATIC_ROOT nowhere so WhiteNoise doesn't warn about a missing directory.
STATIC_ROOT = None
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
