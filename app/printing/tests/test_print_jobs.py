"""Tests for operator print-job request, monitoring, cancel, and reprint."""

from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from printing.models import Label, Printer, PrintEvent, PrintJob, PrintWorker

CREATE_URL = reverse("printing:print_job_create")
LIST_URL = reverse("printing:print_job_list")


@pytest.fixture
def operator():
    user = get_user_model().objects.create_user(username="operator")
    return user


@pytest.fixture
def label() -> Label:
    return Label.objects.create(
        serial_number="00123-ABC 45",
        metadata={
            "line": "JF1",
            "shift": "1st",
            "operator_name": "operator1",
            "timestamp": 1784116800,
        },
    )


@pytest.fixture
def printer() -> Printer:
    return Printer.objects.create(name="QA PDF Printer 01", host="unused")


def login(client: Client, user) -> None:
    client.force_login(user)


def get_submission_token(client: Client) -> str:
    response = client.get(CREATE_URL)
    assert response.status_code == 200
    return response.context["form"].initial["submission_token"]


def valid_print_payload(label: Label, printer: Printer, token: str) -> dict:
    return {
        "label": str(label.pk),
        "printer": str(printer.pk),
        "copies": "1",
        "submission_token": token,
    }


@pytest.mark.django_db
def test_operator_pages_require_authentication(
    client: Client, label: Label, printer: Printer
) -> None:
    job = PrintJob.objects.create(label=label, printer=printer)

    for url in (
        CREATE_URL,
        LIST_URL,
        reverse("printing:print_job_detail", args=[job.id]),
        reverse("printing:print_job_cancel", args=[job.id]),
        reverse("printing:print_job_reprint", args=[job.id]),
    ):
        response = client.get(url)
        assert response.status_code == 302
        assert "/admin/login/" not in response.url


@pytest.mark.django_db
def test_print_request_preview_shows_label_metadata_without_creating(
    client: Client, operator, label: Label, printer: Printer
) -> None:
    login(client, operator)
    token = get_submission_token(client)

    response = client.post(CREATE_URL, data=valid_print_payload(label, printer, token))

    assert response.status_code == 200
    assert not PrintJob.objects.exists()
    content = response.content.decode()
    assert label.serial_number in content
    assert "JF1" in content
    assert "operator1" in content
    assert printer.name in content


@pytest.mark.django_db
def test_confirmed_print_request_creates_queued_job_and_event(
    client: Client, operator, label: Label, printer: Printer
) -> None:
    login(client, operator)
    token = get_submission_token(client)
    payload = {**valid_print_payload(label, printer, token), "confirm": "1"}

    response = client.post(CREATE_URL, data=payload)

    assert response.status_code == 302
    job = PrintJob.objects.get()
    assert job.status == PrintJob.Status.QUEUED
    assert job.label == label
    assert job.printer == printer
    assert job.copies == 1
    assert job.requested_by == operator
    assert job.submission_id == token
    assert job.events.get().event_type == PrintEvent.EventType.JOB_QUEUED


@pytest.mark.django_db
def test_repeated_form_submission_cannot_create_duplicate_job(
    client: Client, operator, label: Label, printer: Printer
) -> None:
    login(client, operator)
    token = get_submission_token(client)
    payload = {**valid_print_payload(label, printer, token), "confirm": "1"}

    first = client.post(CREATE_URL, data=payload)
    second = client.post(CREATE_URL, data=payload)

    assert first.status_code == 302
    assert second.status_code == 200
    assert PrintJob.objects.count() == 1


@pytest.mark.django_db
def test_inactive_printer_and_invalid_copy_count_are_rejected(
    client: Client, operator, label: Label
) -> None:
    login(client, operator)
    token = get_submission_token(client)
    inactive = Printer.objects.create(name="Inactive Printer", host="unused", is_active=False)

    for printer, copies in ((inactive, "1"), (None, "0"), (None, "11")):
        payload = {
            "label": str(label.pk),
            "copies": copies,
            "submission_token": token,
        }
        if printer is not None:
            payload["printer"] = str(printer.pk)
        response = client.post(CREATE_URL, data=payload)
        assert response.status_code == 200
    assert not PrintJob.objects.exists()


@pytest.mark.django_db
def test_job_list_filters_and_detail_history(
    client: Client, operator, label: Label, printer: Printer
) -> None:
    login(client, operator)
    other_printer = Printer.objects.create(name="Other Printer", host="unused")
    matching = PrintJob.objects.create(label=label, printer=printer, copies=2)
    other_label = Label.objects.create(serial_number="OTHER-999")
    PrintJob.objects.create(label=other_label, printer=other_printer)
    PrintEvent.objects.create(
        print_job=matching,
        event_type=PrintEvent.EventType.JOB_QUEUED,
        message="Queued",
    )

    response = client.get(
        LIST_URL,
        {
            "status": "queued",
            "printer": str(printer.pk),
            "serial_number": "00123",
            "requested_date": timezone.localdate().isoformat(),
        },
    )

    assert response.status_code == 200
    assert list(response.context["page"].object_list) == [matching]

    detail = client.get(reverse("printing:print_job_detail", args=[matching.id]))
    assert detail.status_code == 200
    assert b"Event History" in detail.content
    assert b"Queued" in detail.content


@pytest.mark.django_db
def test_queued_job_can_be_cancelled(
    client: Client, operator, label: Label, printer: Printer
) -> None:
    login(client, operator)
    job = PrintJob.objects.create(label=label, printer=printer)

    response = client.post(reverse("printing:print_job_cancel", args=[job.id]))

    assert response.status_code == 302
    job.refresh_from_db()
    assert job.status == PrintJob.Status.CANCELLED
    assert job.finished_at is not None
    assert job.events.get().event_type == PrintEvent.EventType.JOB_CANCELLED


@pytest.mark.django_db
def test_sending_job_is_not_cancelled_and_records_reconciliation(
    client: Client, operator, label: Label, printer: Printer
) -> None:
    login(client, operator)
    worker = PrintWorker(name="print-station-01")
    worker.set_token("token")
    worker.save()
    now = timezone.now()
    job = PrintJob.objects.create(
        label=label,
        printer=printer,
        status=PrintJob.Status.SENDING,
        claimed_by=worker,
        claimed_at=now,
        claim_expires_at=now + timedelta(minutes=10),
    )
    url = reverse("printing:print_job_cancel", args=[job.id])

    first = client.post(url)
    second = client.post(url)

    assert first.status_code == 302
    assert second.status_code == 302
    job.refresh_from_db()
    assert job.status == PrintJob.Status.SENDING
    reconciliation_events = job.events.filter(details__reconciliation_reason="sending_cancellation")
    assert reconciliation_events.count() == 1


@pytest.mark.django_db
def test_reprint_creates_new_job_for_existing_label(
    client: Client, operator, label: Label, printer: Printer
) -> None:
    login(client, operator)
    original = PrintJob.objects.create(
        label=label,
        printer=printer,
        copies=2,
        status=PrintJob.Status.SUBMITTED,
    )

    response = client.post(reverse("printing:print_job_reprint", args=[original.id]))

    assert response.status_code == 302
    reprint = PrintJob.objects.exclude(pk=original.pk).get()
    assert reprint.label == label
    assert reprint.printer == printer
    assert reprint.copies == 2
    assert reprint.status == PrintJob.Status.QUEUED
    assert reprint.requested_by == operator
    assert reprint.reprint_of == original
    assert reprint.events.get().details["reprint_of"] == original.id
