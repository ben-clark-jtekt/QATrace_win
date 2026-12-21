"""Project-level views: the landing page and the health/readiness probes."""

from django.db import DatabaseError, connection
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import render


def home(request: HttpRequest) -> HttpResponse:
    """Render the application landing page."""
    return render(request, "home.html")


def health(request: HttpRequest) -> JsonResponse:
    """Liveness probe: HTTP 200 while the application process is running.

    Deliberately reports nothing beyond a status string — no environment,
    configuration, or infrastructure details. Database readiness checks are
    out of scope for this endpoint: /health/ must stay independent of
    PostgreSQL so a liveness failure means the process itself is broken.
    """
    return JsonResponse({"status": "ok"})


def ready(request: HttpRequest) -> JsonResponse:
    """Readiness probe: HTTP 200 only while the database is reachable.

    A single SELECT 1 is the whole check — migrations are not verified and
    nothing is counted or scanned. Failure returns 503 with no connection
    details, credentials, or exception text in the response.
    """
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except DatabaseError:
        return JsonResponse({"status": "not_ready"}, status=503)
    return JsonResponse({"status": "ready"})
