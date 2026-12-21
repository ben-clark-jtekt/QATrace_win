"""Views for guided QATrace label data entry."""

from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from django.contrib import messages
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from .forms import LabelDataEntryForm
from .models import Label

EASTERN_TIME_ZONE = ZoneInfo("America/New_York")
PENDING_DUPLICATE_SESSION_KEY = "printing.pending_duplicate_label"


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


def _entry_context(form: LabelDataEntryForm) -> dict[str, Any]:
    return {
        "form": form,
        "timestamp_display": format_label_timestamp(_current_unix_timestamp()),
    }


def _current_unix_timestamp() -> int:
    return int(timezone.now().timestamp())
