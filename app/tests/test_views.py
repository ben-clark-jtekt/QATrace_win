"""Tests for the application entry points: homepage, health, readiness, admin."""

from unittest.mock import patch

from django.db import DatabaseError
from django.test import Client


def test_homepage_returns_200(client: Client) -> None:
    assert client.get("/").status_code == 200


def test_homepage_renders_application_title(client: Client) -> None:
    response = client.get("/")
    assert b"QATrace" in response.content


def test_homepage_links_to_label_entry(client: Client) -> None:
    response = client.get("/")
    assert b'href="/labels/new/"' in response.content


def test_homepage_links_to_admin(client: Client) -> None:
    response = client.get("/")
    assert b'href="/admin/"' in response.content


def test_homepage_links_project_stylesheet(client: Client) -> None:
    response = client.get("/")
    assert b'href="/static/css/site.css"' in response.content


def test_health_returns_200_with_status_json(client: Client) -> None:
    response = client.get("/health/")
    assert response.status_code == 200
    assert response.headers["Content-Type"] == "application/json"
    assert response.json() == {"status": "ok"}


def test_health_is_independent_of_database(client: Client) -> None:
    with patch("config.views.connection") as conn:
        conn.cursor.side_effect = DatabaseError("simulated outage")
        response = client.get("/health/")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready_returns_200_when_database_reachable(client: Client) -> None:
    with patch("config.views.connection"):
        response = client.get("/ready/")
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_ready_returns_503_without_details_when_database_down(client: Client) -> None:
    with patch("config.views.connection") as conn:
        conn.cursor.side_effect = DatabaseError("simulated outage")
        response = client.get("/ready/")
    assert response.status_code == 503
    assert response.json() == {"status": "not_ready"}
    assert b"simulated outage" not in response.content


def test_admin_redirects_unauthenticated_to_login(client: Client) -> None:
    response = client.get("/admin/")
    assert response.status_code == 302
    assert response.headers["Location"].startswith("/admin/login/")
