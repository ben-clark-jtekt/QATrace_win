"""Database models for QATrace label printing."""

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models.functions import Now


class Label(models.Model):
    serial_number = models.CharField(max_length=64)
    metadata = models.JSONField(default=dict, db_default={}, blank=True)
    metadata_version = models.SmallIntegerField(
        default=1, db_default=1, validators=[MinValueValidator(1)]
    )
    created_at = models.DateTimeField(auto_now_add=True, db_default=Now())
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="labels_created",
        null=True,
        blank=True,
    )

    class Meta:
        db_table = "labels"
        indexes = (
            models.Index(fields=["serial_number"], name="ix_labels_serial_number"),
            models.Index(fields=["created_at"], name="ix_labels_created_at"),
        )
        constraints = (
            models.CheckConstraint(
                condition=models.Q(metadata_version__gt=0),
                name="ck_labels_metadata_version_positive",
            ),
        )

    def __str__(self) -> str:
        return self.serial_number


class Printer(models.Model):
    name = models.CharField(max_length=100, unique=True)
    host = models.CharField(max_length=255)
    port = models.IntegerField(
        default=9100,
        db_default=9100,
        validators=[MinValueValidator(1), MaxValueValidator(65535)],
    )
    is_active = models.BooleanField(default=True, db_default=True)
    created_at = models.DateTimeField(auto_now_add=True, db_default=Now())

    class Meta:
        db_table = "printers"
        constraints = (
            models.CheckConstraint(
                condition=models.Q(port__gte=1) & models.Q(port__lte=65535),
                name="ck_printers_port_range",
            ),
        )

    def __str__(self) -> str:
        return self.name


class PrintWorker(models.Model):
    name = models.CharField(max_length=100, unique=True)
    token_hash = models.CharField(max_length=255)
    is_active = models.BooleanField(default=True, db_default=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_default=Now())

    class Meta:
        db_table = "print_workers"

    def set_token(self, token: str) -> None:
        self.token_hash = make_password(token)

    def check_token(self, token: str) -> bool:
        return check_password(token, self.token_hash)

    def __str__(self) -> str:
        return self.name


class PrintJob(models.Model):
    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        SENDING = "sending", "Sending"
        SUBMITTED = "submitted", "Submitted"
        FAILED = "failed", "Failed"
        OUTCOME_UNKNOWN = "outcome_unknown", "Outcome unknown"
        CANCELLED = "cancelled", "Cancelled"

    label = models.ForeignKey(
        Label,
        on_delete=models.PROTECT,
        related_name="print_jobs",
    )
    printer = models.ForeignKey(
        Printer,
        on_delete=models.PROTECT,
        related_name="print_jobs",
    )
    status = models.CharField(
        max_length=24,
        choices=Status.choices,
        default=Status.QUEUED,
        db_default=Status.QUEUED,
    )
    copies = models.IntegerField(default=1, db_default=1, validators=[MinValueValidator(1)])
    requested_at = models.DateTimeField(auto_now_add=True, db_default=Now())
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="print_jobs_requested",
        null=True,
        blank=True,
    )
    submitted_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    error_message = models.TextField(null=True, blank=True)
    reprint_of = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        related_name="reprints",
        null=True,
        blank=True,
    )
    submission_id = models.CharField(max_length=64, null=True, blank=True, unique=True)
    spooler_job_id = models.BigIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(4_294_967_295)],
    )
    claimed_by = models.ForeignKey(
        PrintWorker,
        on_delete=models.PROTECT,
        related_name="claimed_print_jobs",
        null=True,
        blank=True,
    )
    claimed_at = models.DateTimeField(null=True, blank=True)
    claim_expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "print_jobs"
        indexes = (
            models.Index(fields=["status", "requested_at"], name="ix_print_jobs_status_requested"),
            models.Index(fields=["claim_expires_at"], name="ix_print_jobs_claim_expires"),
        )
        constraints = (
            models.CheckConstraint(
                condition=models.Q(copies__gt=0),
                name="ck_print_jobs_copies_positive",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    status__in=[
                        "queued",
                        "sending",
                        "submitted",
                        "failed",
                        "outcome_unknown",
                        "cancelled",
                    ]
                ),
                name="ck_print_jobs_status_valid",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(spooler_job_id__isnull=True)
                    | (
                        models.Q(spooler_job_id__gte=1)
                        & models.Q(spooler_job_id__lte=4_294_967_295)
                    )
                ),
                name="ck_print_jobs_spooler_job_id_range",
            ),
            models.CheckConstraint(
                condition=(
                    (
                        models.Q(claimed_by__isnull=True)
                        & models.Q(claimed_at__isnull=True)
                        & models.Q(claim_expires_at__isnull=True)
                    )
                    | (
                        models.Q(claimed_by__isnull=False)
                        & models.Q(claimed_at__isnull=False)
                        & models.Q(claim_expires_at__isnull=False)
                    )
                ),
                name="ck_print_jobs_claim_fields_consistent",
            ),
        )

    def __str__(self) -> str:
        return f"Print job {self.pk} for {self.label_id}"


class PrintEvent(models.Model):
    class EventType(models.TextChoices):
        JOB_QUEUED = "job_queued", "Job queued"
        CONNECTION_STARTED = "connection_started", "Connection started"
        DATA_SENT = "data_sent", "Data sent"
        CONNECTION_FAILED = "connection_failed", "Connection failed"
        JOB_CANCELLED = "job_cancelled", "Job cancelled"
        JOB_CLAIMED = "job_claimed", "Job claimed"
        DOCUMENT_RENDERED = "document_rendered", "Document rendered"
        SUBMISSION_SUCCEEDED = "submission_succeeded", "Submission succeeded"
        SUBMISSION_FAILED = "submission_failed", "Submission failed"
        OUTCOME_UNKNOWN = "outcome_unknown", "Outcome unknown"
        SPOOLER_STATUS = "spooler_status", "Spooler status"

    print_job = models.ForeignKey(
        PrintJob,
        on_delete=models.PROTECT,
        related_name="events",
    )
    event_type = models.CharField(max_length=32, choices=EventType.choices)
    occurred_at = models.DateTimeField(auto_now_add=True, db_default=Now())
    message = models.TextField(null=True, blank=True)
    details = models.JSONField(default=dict, db_default={}, blank=True)
    worker_event_id = models.CharField(max_length=64, null=True, blank=True, unique=True)

    class Meta:
        db_table = "print_events"
        indexes = (
            models.Index(fields=["print_job", "occurred_at"], name="ix_print_events_job_occurred"),
        )

    def __str__(self) -> str:
        return f"{self.event_type} for print job {self.print_job_id}"
