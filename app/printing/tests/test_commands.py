"""Tests for print-worker token provisioning."""

from io import StringIO

import pytest
from django.core.management import call_command

from printing.models import PrintWorker


@pytest.mark.django_db
def test_create_print_worker_displays_token_once_and_stores_hash() -> None:
    output = StringIO()
    call_command("createprintworker", "print-station-01", stdout=output)

    worker = PrintWorker.objects.get(name="print-station-01")
    displayed = output.getvalue()
    token = displayed.rsplit("Worker token (shown once): ", 1)[1].strip()
    assert token
    assert worker.token_hash != token
    assert worker.check_token(token)


@pytest.mark.django_db
def test_rotate_print_worker_replaces_token() -> None:
    output = StringIO()
    call_command("createprintworker", "print-station-01", stdout=StringIO())
    call_command("createprintworker", "print-station-01", "--rotate", stdout=output)

    worker = PrintWorker.objects.get(name="print-station-01")
    rotated_token = output.getvalue().rsplit("Worker token (shown once): ", 1)[1].strip()
    assert worker.check_token(rotated_token)
