"""Views for guided QATrace label data entry."""

import secrets
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import (
    LabelDataEntryForm,
    LabelSearchForm,
    PrintJobFilterForm,
    PrintJobRequestForm,
)
from .models import Label, PrintEvent, PrintJob

EASTERN_TIME_ZONE = ZoneInfo("America/New_York")
PENDING_DUPLICATE_SESSION_KEY = "printing.pending_duplicate_label"
PRINT_JOB_SUBMISSION_SESSION_KEY = "printing.print_job_submission_token"


def format_label_timestamp(timestamp: int) -> str:
    """Format a Unix timestamp in Eastern time for operator display."""
    return (
        datetime.fromtimestamp(timestamp, UTC)
        .astimezone(EASTERN_TIME_ZONE)
        .strftime("%m/%d/%Y %H:%M:%S")
    )


def build_label_metadata(cleaned_data: dict[str, str], created_timestamp: int) -> dict[str, Any]:
    """Build the fixed application-controlled metadata payload for a label."""
    return {
        "line": cleaned_data["line"],
        "shift": cleaned_data["shift"],
        "operator_name": cleaned_data["operator_name"],
        "timestamp": created_timestamp,
    }


def create_label(
    request: HttpRequest, cleaned_data: dict[str, str], created_timestamp: int
) -> Label:
    """Create a label using server-controlled metadata and nullable authorship."""
    return Label.objects.create(
        serial_number=cleaned_data["serial_number"],
        metadata=build_label_metadata(cleaned_data, created_timestamp),
        created_by=request.user if request.user.is_authenticated else None,
    )


def label_entry(request: HttpRequest) -> HttpResponse:
    """Create a label, requiring session-backed confirmation for duplicates."""
    if request.method == "POST":
        duplicate_action = request.POST.get("duplicate_action")
        if duplicate_action in {"confirm", "cancel"}:
            return _handle_duplicate_confirmation(request, duplicate_action)

        form = LabelDataEntryForm(request.POST)
        if form.is_valid():
            cleaned_data = form.cleaned_data
            if Label.objects.filter(serial_number=cleaned_data["serial_number"]).exists():
                request.session[PENDING_DUPLICATE_SESSION_KEY] = cleaned_data
                return render(
                    request,
                    "printing/label_duplicate_confirm.html",
                    {
                        "form_data": cleaned_data,
                        "duplicate_count": Label.objects.filter(
                            serial_number=cleaned_data["serial_number"]
                        ).count(),
                    },
                )

            label = create_label(request, cleaned_data, _current_unix_timestamp())
            request.session.pop(PENDING_DUPLICATE_SESSION_KEY, None)
            return redirect("printing:label_created", pk=label.pk)
    else:
        request.session.pop(PENDING_DUPLICATE_SESSION_KEY, None)
        form = LabelDataEntryForm()

    return render(request, "printing/label_entry.html", _entry_context(form))


def label_created(request: HttpRequest, pk: int) -> HttpResponse:
    """Display the label and fixed metadata created by guided data entry."""
    label = get_object_or_404(Label, pk=pk)
    return render(
        request,
        "printing/label_created.html",
        {
            "label": label,
            "metadata_timestamp_display": format_label_timestamp(label.metadata["timestamp"]),
        },
    )


@login_required
def print_job_create(request: HttpRequest) -> HttpResponse:
    """Search for a label and queue it for an active Windows printer."""
    if request.method == "POST":
        form = PrintJobRequestForm(request.POST)
        expected_token = request.session.get(PRINT_JOB_SUBMISSION_SESSION_KEY)
        submitted_token = request.POST.get("submission_token")
        if not expected_token or submitted_token != expected_token:
            form.add_error(
                None,
                "This print request has already been submitted or the form expired.",
            )
        elif form.is_valid():
            if request.POST.get("confirm") != "1":
                return render(
                    request,
                    "printing/print_job_confirm.html",
                    {"form": form},
                )
            try:
                with transaction.atomic():
                    job = PrintJob.objects.create(
                        label=form.cleaned_data["label"],
                        printer=form.cleaned_data["printer"],
                        copies=form.cleaned_data["copies"],
                        requested_by=request.user,
                        submission_id=submitted_token,
                    )
                    PrintEvent.objects.create(
                        print_job=job,
                        event_type=PrintEvent.EventType.JOB_QUEUED,
                        message="Print request queued",
                        details={"requested_by": request.user.username},
                    )
            except IntegrityError:
                job = PrintJob.objects.get(submission_id=submitted_token)
            request.session.pop(PRINT_JOB_SUBMISSION_SESSION_KEY, None)
            messages.success(request, f"Print job #{job.pk} queued.")
            return redirect("printing:print_job_detail", job_id=job.pk)
    else:
        form = _new_print_job_form(request)

    search_form = LabelSearchForm(request.GET or None)
    labels = _printable_label_queryset(search_form)
    if not form.is_bound:
        form.fields["label"].queryset = labels

    return render(
        request,
        "printing/print_job_form.html",
        {
            "form": form,
            "search_form": search_form,
            "label_count": labels.count(),
        },
    )


@login_required
def print_job_list(request: HttpRequest) -> HttpResponse:
    """Browse and filter submitted print jobs."""
    filter_form = PrintJobFilterForm(request.GET or None)
    jobs = PrintJob.objects.select_related("label", "printer", "requested_by", "claimed_by")

    if filter_form.is_valid():
        if filter_form.cleaned_data["status"]:
            jobs = jobs.filter(status=filter_form.cleaned_data["status"])
        if filter_form.cleaned_data["printer"]:
            jobs = jobs.filter(printer=filter_form.cleaned_data["printer"])
        if filter_form.cleaned_data["serial_number"]:
            jobs = jobs.filter(
                label__serial_number__icontains=filter_form.cleaned_data["serial_number"]
            )
        if filter_form.cleaned_data["requested_date"]:
            jobs = jobs.filter(requested_at__date=filter_form.cleaned_data["requested_date"])

    paginator = Paginator(jobs.order_by("-requested_at", "-id"), 25)
    page = paginator.get_page(request.GET.get("page"))
    query_params = request.GET.copy()
    query_params.pop("page", None)
    return render(
        request,
        "printing/print_job_list.html",
        {
            "filter_form": filter_form,
            "page": page,
            "querystring": query_params.urlencode(),
        },
    )


@login_required
def print_job_detail(request: HttpRequest, job_id: int) -> HttpResponse:
    """Display job state, claim data, and chronological event history."""
    job = get_object_or_404(
        PrintJob.objects.select_related(
            "label", "printer", "requested_by", "claimed_by", "reprint_of"
        ),
        pk=job_id,
    )
    return render(
        request,
        "printing/print_job_detail.html",
        {
            "job": job,
            "events": job.events.order_by("occurred_at", "id"),
            "claim_expired": bool(job.claim_expires_at and job.claim_expires_at <= timezone.now()),
        },
    )


@login_required
@require_POST
def cancel_print_job(request: HttpRequest, job_id: int) -> HttpResponse:
    """Cancel a queued job or preserve an in-flight job for reconciliation."""
    with transaction.atomic():
        job = get_object_or_404(
            PrintJob.objects.select_for_update().select_related("printer"), pk=job_id
        )
        if job.status == PrintJob.Status.QUEUED:
            job.status = PrintJob.Status.CANCELLED
            job.finished_at = timezone.now()
            job.save(update_fields=("status", "finished_at"))
            PrintEvent.objects.create(
                print_job=job,
                event_type=PrintEvent.EventType.JOB_CANCELLED,
                message="Queued job cancelled by operator",
                details={"cancelled_by": request.user.username},
            )
            messages.success(request, f"Print job #{job.pk} cancelled.")
        elif job.status == PrintJob.Status.SENDING:
            if not job.events.filter(
                event_type=PrintEvent.EventType.SPOOLER_STATUS,
                details__reconciliation_reason="sending_cancellation",
            ).exists():
                PrintEvent.objects.create(
                    print_job=job,
                    event_type=PrintEvent.EventType.SPOOLER_STATUS,
                    message="Cancellation requested while job is claimed; reconciliation required",
                    details={
                        "reconciliation_required": True,
                        "reconciliation_reason": "sending_cancellation",
                        "requested_by": request.user.username,
                    },
                )
            messages.warning(
                request,
                "The job is claimed and may already be in the Windows spooler; "
                "it was not cancelled.",
            )
        else:
            messages.info(
                request, "Only queued or claimed jobs can be considered for cancellation."
            )

    return redirect("printing:print_job_detail", job_id=job_id)


@login_required
@require_POST
def reprint_job(request: HttpRequest, job_id: int) -> HttpResponse:
    """Queue an explicit reprint against the original job and label."""
    original = get_object_or_404(PrintJob.objects.select_related("label", "printer"), pk=job_id)
    if not original.printer.is_active:
        messages.error(request, "The original printer is inactive and cannot receive a reprint.")
        return redirect("printing:print_job_detail", job_id=job_id)

    with transaction.atomic():
        job = PrintJob.objects.create(
            label=original.label,
            printer=original.printer,
            copies=original.copies,
            requested_by=request.user,
            reprint_of=original,
        )
        PrintEvent.objects.create(
            print_job=job,
            event_type=PrintEvent.EventType.JOB_QUEUED,
            message="Reprint queued",
            details={"reprint_of": original.pk, "requested_by": request.user.username},
        )

    messages.success(request, f"Reprint job #{job.pk} queued.")
    return redirect("printing:print_job_detail", job_id=job.pk)


def _handle_duplicate_confirmation(request: HttpRequest, action: str) -> HttpResponse:
    """Confirm or cancel a duplicate using only session-preserved input."""
    pending_data = request.session.pop(PENDING_DUPLICATE_SESSION_KEY, None)
    if action == "confirm" and pending_data is not None:
        label = create_label(request, pending_data, _current_unix_timestamp())
        return redirect("printing:label_created", pk=label.pk)

    if action == "confirm":
        messages.error(
            request,
            "Duplicate confirmation expired. Review the entry and submit it again.",
        )
        form = LabelDataEntryForm()
    else:
        messages.info(request, "Label creation cancelled; no label was created.")
        form = LabelDataEntryForm(initial=pending_data or None)

    return render(request, "printing/label_entry.html", _entry_context(form))


def _new_print_job_form(request: HttpRequest) -> PrintJobRequestForm:
    token = _new_print_submission_token(request)
    return PrintJobRequestForm(initial={"submission_token": token})


def _new_print_submission_token(request: HttpRequest) -> str:
    token = secrets.token_urlsafe(24)
    request.session[PRINT_JOB_SUBMISSION_SESSION_KEY] = token
    return token


def _printable_label_queryset(search_form: LabelSearchForm):
    labels = Label.objects.order_by("serial_number", "id")
    if search_form.is_valid() and search_form.cleaned_data["serial_number"]:
        labels = labels.filter(serial_number__icontains=search_form.cleaned_data["serial_number"])
    return labels[:100]


def _entry_context(form: LabelDataEntryForm) -> dict[str, Any]:
    return {
        "form": form,
        "timestamp_display": format_label_timestamp(_current_unix_timestamp()),
    }


def _current_unix_timestamp() -> int:
    return int(timezone.now().timestamp())
