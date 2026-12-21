"""Smoke tests validating the locked environment until app code exists."""

import django
import psycopg


def test_django_is_52_lts() -> None:
    assert django.VERSION[:2] == (5, 2)


def test_psycopg_importable() -> None:
    assert psycopg.__version__
