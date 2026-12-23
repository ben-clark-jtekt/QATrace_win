"""URL configuration for QATrace printing workflows."""

from django.urls import path

from . import api, views

app_name = "printing"

urlpatterns = [
    path("labels/new/", views.label_entry, name="label_entry"),
    path("labels/<int:pk>/created/", views.label_created, name="label_created"),
    path("print-jobs/", views.print_job_list, name="print_job_list"),
    path("print-jobs/new/", views.print_job_create, name="print_job_create"),
    path("print-jobs/<int:job_id>/", views.print_job_detail, name="print_job_detail"),
    path(
        "print-jobs/<int:job_id>/cancel/",
        views.cancel_print_job,
        name="print_job_cancel",
    ),
    path(
        "print-jobs/<int:job_id>/reprint/",
        views.reprint_job,
        name="print_job_reprint",
    ),
    path("api/printing/worker/jobs/claim/", api.claim_job, name="worker_claim_job"),
    path(
        "api/printing/worker/jobs/<int:job_id>/events/",
        api.report_event,
        name="worker_report_event",
    ),
    path(
        "api/printing/worker/jobs/<int:job_id>/outcome/",
        api.report_outcome,
        name="worker_report_outcome",
    ),
]
