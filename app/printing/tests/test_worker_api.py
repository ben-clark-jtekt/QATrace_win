"""Tests for authenticated Windows print-worker API endpoints."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from django.db import connections
from django.test import Client
from django.urls import reverse

from printing.models import Label, Printer, PrintEvent, PrintJob, PrintWorker

CLAIM_URL = reverse("printing:worker_claim_job")
WORKER_TOKEN = "worker-token-for-tests"
OTHER_TOKEN = "other-worker-token-for-tests"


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


@pytest.fixture
def worker() -> PrintWorker:
    worker = PrintWorker(name="print-station-01")
    worker.set_token(WORKER_TOKEN)
    worker.save()
    return worker


@pytest.fixture
def other_worker() -> PrintWorker:
    worker = PrintWorker(name="print-station-02")
    worker.set_token(OTHER_TOKEN)
    worker.save()
    return worker


def worker_headers(name: str, token: str) -> dict[str, str]:
    return {
        "HTTP_X_QATRACE_WORKER": name,
        "HTTP_AUTHORIZATION": f"Bearer {token}",
    }


def post_json(client: Client, url: str, payload: dict, **extra) -> object:
    return client.post(url, data=payload, content_type="application/json", **extra)


@pytest.mark.django_db
def test_worker_authentication_rejects_missing_invalid_and_inactive(
    client: Client, worker: PrintWorker, printer: Printer, label: Label
) -> None:
    job = PrintJob.objects.create(label=label, printer=printer)

    assert post_json(client, CLAIM_URL, {"printer_names": [printer.name]}).status_code == 401
    assert (
        post_json(
            client,
            CLAIM_URL,
            {"printer_names": [printer.name]},
            **worker_headers(worker.name, "wrong"),
        ).status_code
        == 401
    )

    worker.is_active = False
    worker.save(update_fields=("is_active",))
    response = post_json(
        client,
        CLAIM_URL,
        {"printer_names": [printer.name]},
        **worker_headers(worker.name, WORKER_TOKEN),
    )

    assert response.status_code == 401
    job.refresh_from_db()
    assert job.status == PrintJob.Status.QUEUED
    assert WORKER_TOKEN.encode() not in response.content


@pytest.mark.django_db
def test_claim_oldest_compatible_job_and_returns_payload(
    client: Client,
    worker: PrintWorker,
    printer: Printer,
    label: Label,
) -> None:
    other_printer = Printer.objects.create(name="Other Printer", host="unused")
    first = PrintJob.objects.create(label=label, printer=printer)
    PrintJob.objects.create(label=label, printer=other_printer)
    third = PrintJob.objects.create(label=label, printer=printer, copies=2)

    response = post_json(
        client,
        CLAIM_URL,
        {"printer_names": [printer.name]},
        **worker_headers(worker.name, WORKER_TOKEN),
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["id"] == first.id
    assert payload["document_name"] == f"QATrace-PrintJob-{first.id}"
    assert payload["status"] == PrintJob.Status.SENDING
    assert payload["printer"]["name"] == printer.name
    assert payload["label"]["serial_number"] == label.serial_number
    assert payload["copies"] == 1

    first.refresh_from_db()
    third.refresh_from_db()
    worker.refresh_from_db()
    assert first.claimed_by == worker
    assert first.claimed_at is not None
    assert first.claim_expires_at > first.claimed_at
    assert third.status == PrintJob.Status.QUEUED
    assert worker.last_seen_at is not None
    assert first.events.get().event_type == PrintEvent.EventType.JOB_CLAIMED


@pytest.mark.django_db
def test_claim_returns_no_content_for_incompatible_printer(
    client: Client, worker: PrintWorker, printer: Printer, label: Label
) -> None:
    job = PrintJob.objects.create(label=label, printer=printer)

    response = post_json(
        client,
        CLAIM_URL,
        {"printer_names": ["Different Printer"]},
        **worker_headers(worker.name, WORKER_TOKEN),
    )

    assert response.status_code == 204
    job.refresh_from_db()
    assert job.status == PrintJob.Status.QUEUED


@pytest.mark.django_db(transaction=True)
def test_concurrent_workers_cannot_claim_same_job(
    worker: PrintWorker, other_worker: PrintWorker, printer: Printer, label: Label
) -> None:
    PrintJob.objects.create(label=label, printer=printer)

    def attempt(worker: PrintWorker, token: str) -> int:
        try:
            return post_json(
                Client(),
                CLAIM_URL,
                {"printer_names": [printer.name]},
                **worker_headers(worker.name, token),
            ).status_code
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(
            executor.map(
                lambda item: attempt(item[0], item[1]),
                [(worker, WORKER_TOKEN), (other_worker, OTHER_TOKEN)],
            )
        )

    assert sorted(results) == [200, 204]
    job = PrintJob.objects.get()
    assert job.status == PrintJob.Status.SENDING
    assert job.claimed_by_id in {worker.id, other_worker.id}
    assert job.events.filter(event_type=PrintEvent.EventType.JOB_CLAIMED).count() == 1


@pytest.mark.django_db
def test_worker_event_is_idempotent_and_does_not_change_status(
    client: Client,
    worker: PrintWorker,
    printer: Printer,
    label: Label,
) -> None:
    job = PrintJob.objects.create(label=label, printer=printer)
    _claim(client, worker, printer)
    job.refresh_from_db()
    url = reverse("printing:worker_report_event", args=[job.id])
    payload = {
        "event_id": "worker-event-1",
        "event_type": "document_rendered",
        "message": "PDF generated",
        "details": {"page_count": 1},
    }

    first = post_json(client, url, payload, **worker_headers(worker.name, WORKER_TOKEN))
    second = post_json(client, url, payload, **worker_headers(worker.name, WORKER_TOKEN))

    assert first.status_code == 201
    assert second.status_code == 200
    assert second.json()["duplicate"] is True
    job.refresh_from_db()
    assert job.status == PrintJob.Status.SENDING
    assert job.events.filter(worker_event_id="worker-event-1").count() == 1


@pytest.mark.django_db
def test_worker_event_conflict_is_preserved_for_reconciliation(
    client: Client, worker: PrintWorker, printer: Printer, label: Label
) -> None:
    job = PrintJob.objects.create(label=label, printer=printer)
    _claim(client, worker, printer)
    job.refresh_from_db()
    url = reverse("printing:worker_report_event", args=[job.id])
    payload = {
        "event_id": "same-id",
        "event_type": "document_rendered",
        "details": {"attempt": 1},
    }
    post_json(client, url, payload, **worker_headers(worker.name, WORKER_TOKEN))

    response = post_json(
        client,
        url,
        {**payload, "details": {"attempt": 2}},
        **worker_headers(worker.name, WORKER_TOKEN),
    )

    assert response.status_code == 409
    conflict = job.events.get(worker_event_id="same-id:conflict")
    assert conflict.details["reconciliation_required"] is True


@pytest.mark.django_db
def test_worker_cannot_report_for_another_workers_job(
    client: Client,
    worker: PrintWorker,
    other_worker: PrintWorker,
    printer: Printer,
    label: Label,
) -> None:
    job = PrintJob.objects.create(label=label, printer=printer)
    _claim(client, worker, printer)
    job.refresh_from_db()

    response = post_json(
        client,
        reverse("printing:worker_report_outcome", args=[job.id]),
        {"event_id": "outcome-1", "outcome": "failed"},
        **worker_headers(other_worker.name, OTHER_TOKEN),
    )

    assert response.status_code == 403
    job.refresh_from_db()
    assert job.status == PrintJob.Status.SENDING


@pytest.mark.django_db
def test_submitted_outcome_is_idempotent_and_preserves_claim_history(
    client: Client, worker: PrintWorker, printer: Printer, label: Label
) -> None:
    job = PrintJob.objects.create(label=label, printer=printer)
    _claim(client, worker, printer)
    job.refresh_from_db()
    url = reverse("printing:worker_report_outcome", args=[job.id])
    payload = {
        "event_id": "submission-1",
        "outcome": "submitted",
        "spooler_job_id": 1234,
        "message": "Accepted by Windows",
    }

    first = post_json(client, url, payload, **worker_headers(worker.name, WORKER_TOKEN))
    second = post_json(client, url, payload, **worker_headers(worker.name, WORKER_TOKEN))

    assert first.status_code == 200
    assert second.status_code == 200
    assert second.json()["duplicate"] is True
    job.refresh_from_db()
    assert job.status == PrintJob.Status.SUBMITTED
    assert job.spooler_job_id == 1234
    assert job.submitted_at is not None
    assert job.claimed_by == worker
    assert job.events.filter(worker_event_id="submission-1").count() == 1


@pytest.mark.django_db
def test_outcome_conflict_is_rejected_and_recorded(
    client: Client, worker: PrintWorker, printer: Printer, label: Label
) -> None:
    job = PrintJob.objects.create(label=label, printer=printer)
    _claim(client, worker, printer)
    job.refresh_from_db()
    url = reverse("printing:worker_report_outcome", args=[job.id])
    first_payload = {
        "event_id": "same-outcome",
        "outcome": "submitted",
        "spooler_job_id": 1234,
    }
    post_json(client, url, first_payload, **worker_headers(worker.name, WORKER_TOKEN))

    response = post_json(
        client,
        url,
        {**first_payload, "spooler_job_id": 5678},
        **worker_headers(worker.name, WORKER_TOKEN),
    )

    assert response.status_code == 409
    job.refresh_from_db()
    assert job.spooler_job_id == 1234
    assert (
        job.events.get(worker_event_id="same-outcome:conflict").details["reconciliation_required"]
        is True
    )


@pytest.mark.django_db
def test_expired_claim_is_not_automatically_reclaimed(
    client: Client,
    worker: PrintWorker,
    other_worker: PrintWorker,
    printer: Printer,
    label: Label,
) -> None:
    job = PrintJob.objects.create(label=label, printer=printer)
    _claim(client, worker, printer)
    job.refresh_from_db()
    job.claim_expires_at = job.claimed_at
    job.save(update_fields=("claim_expires_at",))

    response = post_json(
        client,
        CLAIM_URL,
        {"printer_names": [printer.name]},
        **worker_headers(other_worker.name, OTHER_TOKEN),
    )

    assert response.status_code == 204
    job.refresh_from_db()
    assert job.status == PrintJob.Status.SENDING
    assert job.claimed_by == worker


def _claim(client: Client, worker: PrintWorker, printer: Printer) -> None:
    response = post_json(
        client,
        CLAIM_URL,
        {"printer_names": [printer.name]},
        **worker_headers(worker.name, WORKER_TOKEN),
    )
    assert response.status_code == 200
