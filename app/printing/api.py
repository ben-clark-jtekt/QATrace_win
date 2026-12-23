"""Authenticated API endpoints for QATrace Windows print workers."""

import functools
import hashlib
import json
from collections.abc import Callable
from datetime import timedelta
from typing import Any

from django.db import IntegrityError, transaction
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .models import PrintEvent, PrintJob, PrintWorker

CLAIM_TTL = timedelta(minutes=10)
MAX_PRINTER_NAMES = 100
MAX_WORKER_IDEMPOTENCY_ID = 64

WORKER_EVENT_TYPES = frozenset(
    {
        PrintEvent.EventType.CONNECTION_STARTED,
        PrintEvent.EventType.DATA_SENT,
        PrintEvent.EventType.CONNECTION_FAILED,
        PrintEvent.EventType.DOCUMENT_RENDERED,
        PrintEvent.EventType.SPOOLER_STATUS,
    }
)

OUTCOME_TO_STATUS = {
    "submitted": PrintJob.Status.SUBMITTED,
    "failed": PrintJob.Status.FAILED,
    "outcome_unknown": PrintJob.Status.OUTCOME_UNKNOWN,
}

OUTCOME_TO_EVENT_TYPE = {
    "submitted": PrintEvent.EventType.SUBMISSION_SUCCEEDED,
    "failed": PrintEvent.EventType.SUBMISSION_FAILED,
    "outcome_unknown": PrintEvent.EventType.OUTCOME_UNKNOWN,
}


def worker_required(view: Callable[..., HttpResponse]) -> Callable[..., HttpResponse]:
    """Authenticate the dedicated worker headers and attach request.worker."""

    @functools.wraps(view)
    def wrapped(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        worker_name = request.headers.get("X-QATrace-Worker", "").strip()
        authorization = request.headers.get("Authorization", "")
        parts = authorization.split(None, 1)
        token = parts[1] if len(parts) == 2 and parts[0].lower() == "bearer" else ""

        if not worker_name or not token:
            return _error("worker_authentication_required", "Worker credentials are required.", 401)

        worker = PrintWorker.objects.filter(name=worker_name, is_active=True).first()
        if worker is None or not worker.check_token(token):
            return _error("invalid_worker_credentials", "Invalid worker credentials.", 401)

        seen_at = timezone.now()
        PrintWorker.objects.filter(pk=worker.pk).update(last_seen_at=seen_at)
        worker.last_seen_at = seen_at
        request.print_worker = worker
        return view(request, *args, **kwargs)

    return wrapped


@csrf_exempt
@require_POST
@worker_required
def claim_job(request: HttpRequest) -> HttpResponse:
    """Atomically claim the oldest queued job compatible with this worker."""
    body = _request_json(request)
    if body is None:
        return _error("invalid_json", "Request body must be valid JSON.", 400)

    printer_names = _validate_printer_names(body.get("printer_names"))
    if printer_names is None:
        return _error(
            "invalid_printer_names",
            "printer_names must contain between 1 and 100 unique non-empty names.",
            400,
        )

    now = timezone.now()
    with transaction.atomic():
        job = (
            PrintJob.objects.select_for_update(skip_locked=True)
            .filter(
                status=PrintJob.Status.QUEUED,
                printer__is_active=True,
                printer__name__in=printer_names,
            )
            .order_by("requested_at", "id")
            .first()
        )
        if job is None:
            return HttpResponse(status=204)

        job.status = PrintJob.Status.SENDING
        job.claimed_by = request.print_worker
        job.claimed_at = now
        job.claim_expires_at = now + CLAIM_TTL
        job.save(
            update_fields=(
                "status",
                "claimed_by",
                "claimed_at",
                "claim_expires_at",
            )
        )
        PrintEvent.objects.create(
            print_job=job,
            event_type=PrintEvent.EventType.JOB_CLAIMED,
            message="Job claimed by Windows print worker",
            details={"worker": request.print_worker.name},
        )

    return JsonResponse(_job_payload(job))


@csrf_exempt
@require_POST
@worker_required
def report_event(request: HttpRequest, job_id: int) -> JsonResponse:
    """Append an idempotent worker event without changing job state."""
    body = _request_json(request)
    if body is None:
        return _error("invalid_json", "Request body must be valid JSON.", 400)

    validation_error = _validate_worker_payload(body, require_event_type=True)
    if validation_error is not None:
        return validation_error

    event_type = body["event_type"]
    if event_type not in WORKER_EVENT_TYPES:
        return _error("invalid_event_type", "event_type is not permitted for workers.", 400)

    event_id = body["event_id"]
    fingerprint = _payload_fingerprint(body)

    with transaction.atomic():
        job = PrintJob.objects.select_for_update().filter(pk=job_id).first()
        ownership_error = _validate_claim_ownership(request, job)
        if ownership_error is not None:
            return ownership_error

        existing = _find_worker_event(job_id, event_id)
        if existing is not None:
            return _idempotent_or_conflict(existing, fingerprint, job_id, event_id, "worker event")

        if job.status not in {PrintJob.Status.SENDING, PrintJob.Status.SUBMITTED}:
            return _error(
                "invalid_job_state",
                "Worker events may only be reported for claimed sending or submitted jobs.",
                409,
            )

        event = PrintEvent.objects.create(
            print_job=job,
            event_type=event_type,
            message=body.get("message") or None,
            details={**body.get("details", {}), "payload_hash": fingerprint},
            worker_event_id=event_id,
        )

    return JsonResponse({"id": event.id, "duplicate": False}, status=201)


@csrf_exempt
@require_POST
@worker_required
def report_outcome(request: HttpRequest, job_id: int) -> JsonResponse:
    """Idempotently report the worker's submission outcome for a claimed job."""
    body = _request_json(request)
    if body is None:
        return _error("invalid_json", "Request body must be valid JSON.", 400)

    validation_error = _validate_worker_payload(body, require_event_type=False)
    if validation_error is not None:
        return validation_error

    outcome = body.get("outcome")
    if outcome not in OUTCOME_TO_STATUS:
        return _error(
            "invalid_outcome",
            "outcome must be submitted, failed, or outcome_unknown.",
            400,
        )

    spooler_job_id = body.get("spooler_job_id")
    spooler_error = _validate_spooler_job_id(outcome, spooler_job_id)
    if spooler_error is not None:
        return spooler_error

    event_id = body["event_id"]
    fingerprint = _payload_fingerprint(body)

    with transaction.atomic():
        job = PrintJob.objects.select_for_update().filter(pk=job_id).first()
        ownership_error = _validate_claim_ownership(request, job)
        if ownership_error is not None:
            return ownership_error

        existing = _find_worker_event(job_id, event_id)
        if existing is not None:
            return _idempotent_or_conflict(existing, fingerprint, job_id, event_id, "outcome")

        if job.status != PrintJob.Status.SENDING:
            _record_conflict(job_id, event_id, fingerprint, "outcome")
            return _error(
                "invalid_job_state",
                "An outcome may only be reported while the job is sending.",
                409,
            )

        now = timezone.now()
        job.status = OUTCOME_TO_STATUS[outcome]
        job.finished_at = now
        job.error_message = None
        if spooler_job_id is not None:
            job.spooler_job_id = spooler_job_id
        if outcome == "submitted":
            job.submitted_at = now
        else:
            job.error_message = body.get("message") or "Worker reported an uncertain outcome."
        job.save(
            update_fields=(
                "status",
                "submitted_at",
                "finished_at",
                "error_message",
                "spooler_job_id",
            )
        )

        PrintEvent.objects.create(
            print_job=job,
            event_type=OUTCOME_TO_EVENT_TYPE[outcome],
            message=body.get("message") or None,
            details={
                **body.get("details", {}),
                "outcome": outcome,
                "payload_hash": fingerprint,
            },
            worker_event_id=event_id,
        )

    return JsonResponse(_job_payload(job))


def _request_json(request: HttpRequest) -> dict[str, Any] | None:
    try:
        body = json.loads(request.body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return body if isinstance(body, dict) else None


def _validate_printer_names(value: Any) -> list[str] | None:
    if not isinstance(value, list) or not value or len(value) > MAX_PRINTER_NAMES:
        return None
    if any(not isinstance(name, str) or not name.strip() or len(name) > 100 for name in value):
        return None
    names = [name.strip() for name in value]
    return names if len(set(names)) == len(names) else None


def _validate_worker_payload(
    body: dict[str, Any], *, require_event_type: bool
) -> JsonResponse | None:
    event_id = body.get("event_id")
    if (
        not isinstance(event_id, str)
        or not event_id.strip()
        or len(event_id) > MAX_WORKER_IDEMPOTENCY_ID
    ):
        return _error(
            "invalid_event_id",
            "event_id is required and must be at most 64 characters.",
            400,
        )
    if require_event_type and not isinstance(body.get("event_type"), str):
        return _error("invalid_event_type", "event_type is required.", 400)
    if "message" in body and not isinstance(body["message"], str):
        return _error("invalid_message", "message must be a string when supplied.", 400)
    if "details" in body and not isinstance(body["details"], dict):
        return _error("invalid_details", "details must be a JSON object when supplied.", 400)
    return None


def _validate_spooler_job_id(outcome: str, value: Any) -> JsonResponse | None:
    if outcome == "submitted" and value is None:
        return _error(
            "missing_spooler_job_id",
            "spooler_job_id is required for submitted outcomes.",
            400,
        )
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 4_294_967_295:
        return _error(
            "invalid_spooler_job_id",
            "spooler_job_id must be an integer between 1 and 4294967295.",
            400,
        )
    return None


def _validate_claim_ownership(request: HttpRequest, job: PrintJob | None) -> JsonResponse | None:
    if job is None:
        return _error("job_not_found", "Print job was not found.", 404)
    if job.claimed_by_id != request.print_worker.id:
        return _error("job_not_claimed", "This worker does not currently claim the job.", 403)
    return None


def _find_worker_event(job_id: int, event_id: str) -> PrintEvent | None:
    return PrintEvent.objects.filter(print_job_id=job_id, worker_event_id=event_id).first()


def _payload_fingerprint(body: dict[str, Any]) -> str:
    payload = {key: value for key, value in body.items() if key != "event_id"}
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _idempotent_or_conflict(
    existing: PrintEvent, fingerprint: str, job_id: int, event_id: str, resource: str
) -> JsonResponse:
    if existing.details.get("payload_hash") == fingerprint:
        return JsonResponse({"id": existing.id, "duplicate": True})
    _record_conflict(job_id, event_id, fingerprint, resource)
    return _error(
        "idempotency_conflict",
        f"A different {resource} was already reported with this event_id.",
        409,
    )


def _record_conflict(job_id: int, event_id: str, fingerprint: str, resource: str) -> None:
    conflict_id = f"{event_id[:48]}:conflict"
    try:
        with transaction.atomic():
            PrintEvent.objects.create(
                print_job_id=job_id,
                event_type=PrintEvent.EventType.SPOOLER_STATUS,
                message=f"Conflicting {resource} retry requires reconciliation",
                details={
                    "conflicting_worker_event_id": event_id,
                    "attempted_payload_hash": fingerprint,
                    "reconciliation_required": True,
                },
                worker_event_id=conflict_id,
            )
    except IntegrityError:
        pass


def _job_payload(job: PrintJob) -> dict[str, Any]:
    return {
        "id": job.id,
        "document_name": f"QATrace-PrintJob-{job.id}",
        "status": job.status,
        "copies": job.copies,
        "claim_expires_at": job.claim_expires_at.isoformat() if job.claim_expires_at else None,
        "printer": {"id": job.printer_id, "name": job.printer.name},
        "label": {
            "id": job.label_id,
            "serial_number": job.label.serial_number,
            "metadata_version": job.label.metadata_version,
            "metadata": job.label.metadata,
        },
        "spooler_job_id": job.spooler_job_id,
    }


def _error(code: str, message: str, status: int) -> JsonResponse:
    return JsonResponse({"error": {"code": code, "message": message}}, status=status)
