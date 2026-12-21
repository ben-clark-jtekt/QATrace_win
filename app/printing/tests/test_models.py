"""Tests for the approved QATrace printing schema."""

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.db.models import ProtectedError

from printing.models import Label, Printer, PrintEvent, PrintJob, PrintWorker

SERIAL_NUMBER = "42340-0E330 D62160076"


@pytest.fixture
def label() -> Label:
    return Label.objects.create(
        serial_number=SERIAL_NUMBER,
        metadata={"shift": "A", "operator": "42"},
    )


@pytest.fixture
def printer() -> Printer:
    return Printer.objects.create(
        name="QA Zebra 01",
        host="printer-qa-01.local",
    )


@pytest.fixture
def print_job(label: Label, printer: Printer) -> PrintJob:
    return PrintJob.objects.create(label=label, printer=printer)


@pytest.fixture
def print_worker() -> PrintWorker:
    worker = PrintWorker(name="print-station-01")
    worker.set_token("test-worker-token")
    worker.save()
    return worker


@pytest.mark.django_db
def test_label_creation_defaults_and_json_metadata() -> None:
    label = Label.objects.create(serial_number=SERIAL_NUMBER)

    assert label.metadata == {}
    assert label.metadata_version == 1
    assert label.created_at is not None
    assert label.created_by is None


@pytest.mark.django_db
def test_label_serial_number_length_validation() -> None:
    Label(serial_number="S" * 64).full_clean()

    with pytest.raises(ValidationError) as exc:
        Label(serial_number="S" * 65).full_clean()
    assert "serial_number" in exc.value.error_dict


@pytest.mark.django_db
def test_label_serial_number_is_not_unique() -> None:
    first = Label.objects.create(serial_number=SERIAL_NUMBER)
    second = Label.objects.create(serial_number=SERIAL_NUMBER)

    assert first.pk != second.pk


@pytest.mark.django_db
def test_label_metadata_version_must_be_positive() -> None:
    with pytest.raises(ValidationError) as exc:
        Label(serial_number=SERIAL_NUMBER, metadata_version=0).full_clean()
    assert "metadata_version" in exc.value.error_dict


@pytest.mark.django_db
def test_label_required_field_validation() -> None:
    with pytest.raises(ValidationError) as exc:
        Label().full_clean()
    assert "serial_number" in exc.value.error_dict


@pytest.mark.django_db
def test_metadata_json_round_trip() -> None:
    metadata = {
        "shift": "B",
        "operator": {"id": 17, "name": "QA Operator"},
        "flags": ["verified", "rework"],
    }
    label = Label.objects.create(serial_number=SERIAL_NUMBER, metadata=metadata)

    label.refresh_from_db()

    assert label.metadata == metadata


@pytest.mark.django_db
def test_label_created_by_uses_auth_user_model() -> None:
    user = get_user_model().objects.create_user(username="operator")
    label = Label.objects.create(serial_number=SERIAL_NUMBER, created_by=user)

    assert Label._meta.get_field("created_by").remote_field.model == get_user_model()
    assert label.created_by == user


@pytest.mark.django_db
def test_printer_defaults_and_port_validation() -> None:
    printer = Printer(name="QA Zebra 02", host="192.0.2.10")
    printer.full_clean()
    printer.save()

    assert printer.port == 9100
    assert printer.is_active is True
    assert printer.created_at is not None

    for port in (0, 65536):
        with pytest.raises(ValidationError) as exc:
            Printer(name=f"Printer {port}", host="192.0.2.20", port=port).full_clean()
        assert "port" in exc.value.error_dict


@pytest.mark.django_db
def test_printer_name_is_unique(printer: Printer) -> None:
    with pytest.raises(IntegrityError):
        Printer.objects.create(name=printer.name, host="192.0.2.30")


@pytest.mark.django_db
def test_label_supports_multiple_print_jobs(label: Label, printer: Printer) -> None:
    first = PrintJob.objects.create(label=label, printer=printer)
    second = PrintJob.objects.create(label=label, printer=printer, copies=2)

    assert label.print_jobs.count() == 2
    assert {first.label_id, second.label_id} == {label.pk}


@pytest.mark.django_db
def test_printer_supports_multiple_print_jobs(label: Label, printer: Printer) -> None:
    other_printer = Printer.objects.create(name="QA Zebra 02", host="192.0.2.40")
    first = PrintJob.objects.create(label=label, printer=printer)
    second = PrintJob.objects.create(label=label, printer=other_printer)

    assert printer.print_jobs.get() == first
    assert other_printer.print_jobs.get() == second


@pytest.mark.django_db
def test_print_job_defaults(print_job: PrintJob) -> None:
    assert print_job.status == PrintJob.Status.QUEUED
    assert print_job.copies == 1
    assert print_job.requested_at is not None
    assert print_job.requested_by is None
    assert print_job.submitted_at is None
    assert print_job.finished_at is None
    assert print_job.error_message is None
    assert print_job.reprint_of is None
    assert print_job.spooler_job_id is None
    assert print_job.claimed_by is None
    assert print_job.claimed_at is None
    assert print_job.claim_expires_at is None


@pytest.mark.django_db
def test_print_worker_token_is_hashed(print_worker: PrintWorker) -> None:
    assert print_worker.token_hash != "test-worker-token"
    assert print_worker.check_token("test-worker-token")
    assert not print_worker.check_token("wrong-token")


@pytest.mark.django_db
def test_print_job_spooler_job_id_validation(print_job: PrintJob) -> None:
    print_job.spooler_job_id = 4_294_967_295
    print_job.full_clean()

    for job_id in (0, 4_294_967_296):
        print_job.spooler_job_id = job_id
        with pytest.raises(ValidationError) as exc:
            print_job.full_clean()
        assert "spooler_job_id" in exc.value.error_dict


@pytest.mark.django_db(transaction=True)
def test_print_job_claim_fields_must_be_consistent(
    print_job: PrintJob, print_worker: PrintWorker
) -> None:
    print_job.claimed_by = print_worker
    with pytest.raises(IntegrityError):
        print_job.save()


@pytest.mark.django_db
def test_print_worker_deletion_is_protected_when_claims_exist(
    print_job: PrintJob, print_worker: PrintWorker
) -> None:
    now = print_job.requested_at
    print_job.claimed_by = print_worker
    print_job.claimed_at = now
    print_job.claim_expires_at = now
    print_job.save()

    with pytest.raises(ProtectedError):
        print_worker.delete()


@pytest.mark.django_db
def test_print_job_reprint_references_existing_job(print_job: PrintJob) -> None:
    reprint = PrintJob.objects.create(
        label=print_job.label,
        printer=print_job.printer,
        reprint_of=print_job,
    )

    assert reprint.label_id == print_job.label_id
    assert print_job.reprints.get() == reprint


@pytest.mark.django_db
def test_print_job_status_validation_and_transition(print_job: PrintJob) -> None:
    for status in PrintJob.Status.values:
        print_job.status = status
        print_job.full_clean()

    print_job.status = PrintJob.Status.SUBMITTED
    print_job.save()
    print_job.refresh_from_db()
    assert print_job.status == PrintJob.Status.SUBMITTED

    print_job.status = "invalid"
    with pytest.raises(ValidationError) as exc:
        print_job.full_clean()
    assert "status" in exc.value.error_dict


@pytest.mark.django_db(transaction=True)
def test_print_job_status_database_constraint(print_job: PrintJob) -> None:
    print_job.status = "invalid"
    with pytest.raises(IntegrityError):
        print_job.save()


@pytest.mark.django_db
def test_print_job_copies_must_be_positive(print_job: PrintJob) -> None:
    print_job.copies = 0
    with pytest.raises(ValidationError) as exc:
        print_job.full_clean()
    assert "copies" in exc.value.error_dict


@pytest.mark.django_db
def test_print_events_preserve_job_history(print_job: PrintJob) -> None:
    queued = PrintEvent.objects.create(
        print_job=print_job,
        event_type=PrintEvent.EventType.JOB_QUEUED,
        message="Queued",
        details={"worker": "print-worker-1"},
    )
    print_job.status = PrintJob.Status.SENDING
    print_job.save()
    sending = PrintEvent.objects.create(
        print_job=print_job,
        event_type=PrintEvent.EventType.CONNECTION_STARTED,
        message="Connecting",
        details={"host": print_job.printer.host, "port": print_job.printer.port},
    )
    print_job.status = PrintJob.Status.FAILED
    print_job.error_message = "Connection refused"
    print_job.save()
    failed = PrintEvent.objects.create(
        print_job=print_job,
        event_type=PrintEvent.EventType.CONNECTION_FAILED,
        message="Connection refused",
        details={"error": "ECONNREFUSED"},
    )

    assert list(print_job.events.order_by("occurred_at", "id")) == [queued, sending, failed]
    assert queued.details == {"worker": "print-worker-1"}
    assert failed.details == {"error": "ECONNREFUSED"}


@pytest.mark.django_db
def test_print_event_type_validation(print_job: PrintJob) -> None:
    with pytest.raises(ValidationError) as exc:
        PrintEvent(print_job=print_job, event_type="invalid").full_clean()
    assert "event_type" in exc.value.error_dict


@pytest.mark.django_db
def test_label_and_printer_deletion_are_restricted(
    label: Label, printer: Printer, print_job: PrintJob
) -> None:
    with pytest.raises(ProtectedError):
        label.delete()
    with pytest.raises(ProtectedError):
        printer.delete()
    assert PrintJob.objects.filter(pk=print_job.pk).exists()


@pytest.mark.django_db
def test_print_job_deletion_is_restricted_when_events_exist(print_job: PrintJob) -> None:
    PrintEvent.objects.create(
        print_job=print_job,
        event_type=PrintEvent.EventType.JOB_QUEUED,
    )

    with pytest.raises(ProtectedError):
        print_job.delete()
    assert PrintJob.objects.filter(pk=print_job.pk).exists()


@pytest.mark.django_db
def test_reprint_of_is_set_null_when_original_job_deleted(
    label: Label, printer: Printer, print_job: PrintJob
) -> None:
    reprint = PrintJob.objects.create(
        label=label,
        printer=printer,
        reprint_of=print_job,
    )

    print_job.delete()
    reprint.refresh_from_db()

    assert reprint.reprint_of is None


@pytest.mark.django_db
def test_user_deletion_preserves_label_and_print_job(label: Label, printer: Printer) -> None:
    user = get_user_model().objects.create_user(username="requester")
    label.created_by = user
    label.save()
    job = PrintJob.objects.create(label=label, printer=printer, requested_by=user)

    user.delete()
    label.refresh_from_db()
    job.refresh_from_db()

    assert label.created_by is None
    assert job.requested_by is None


def test_approved_table_names_and_indexes() -> None:
    assert Label._meta.db_table == "labels"
    assert Printer._meta.db_table == "printers"
    assert PrintJob._meta.db_table == "print_jobs"
    assert PrintEvent._meta.db_table == "print_events"
    assert PrintWorker._meta.db_table == "print_workers"
    assert {index.name for index in Label._meta.indexes} == {
        "ix_labels_serial_number",
        "ix_labels_created_at",
    }
    assert {index.name for index in PrintJob._meta.indexes} == {
        "ix_print_jobs_status_requested",
        "ix_print_jobs_claim_expires",
    }
    assert {index.name for index in PrintEvent._meta.indexes} == {"ix_print_events_job_occurred"}
