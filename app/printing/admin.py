"""Django Admin registration for printing entities."""

from django.contrib import admin
from django.http import HttpRequest

from .models import Label, Printer, PrintEvent, PrintJob


@admin.register(Label)
class LabelAdmin(admin.ModelAdmin):
    list_display = ("serial_number", "metadata_version", "created_at", "created_by")
    list_filter = ("metadata_version", "created_at")
    search_fields = ("serial_number",)
    readonly_fields = ("created_at",)
    autocomplete_fields = ("created_by",)


@admin.register(Printer)
class PrinterAdmin(admin.ModelAdmin):
    list_display = ("name", "host", "port", "is_active", "created_at")
    list_filter = ("is_active",)
    search_fields = ("name", "host")
    readonly_fields = ("created_at",)


class PrintEventInline(admin.TabularInline):
    model = PrintEvent
    extra = 0
    fields = ("event_type", "occurred_at", "message", "details")
    readonly_fields = fields
    can_delete = False
    max_num = 0


@admin.register(PrintJob)
class PrintJobAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "label",
        "printer",
        "status",
        "copies",
        "requested_at",
        "reprint_of",
    )
    list_filter = ("status", "requested_at", "printer")
    search_fields = ("label__serial_number", "printer__name", "error_message")
    readonly_fields = ("requested_at", "submitted_at", "finished_at")
    autocomplete_fields = ("label", "printer", "requested_by", "reprint_of")
    inlines = (PrintEventInline,)


@admin.register(PrintEvent)
class PrintEventAdmin(admin.ModelAdmin):
    list_display = ("id", "print_job", "event_type", "occurred_at")
    list_filter = ("event_type", "occurred_at")
    search_fields = ("print_job__label__serial_number", "message")
    readonly_fields = ("print_job", "event_type", "occurred_at", "message", "details")

    def has_change_permission(self, request: HttpRequest, obj: PrintEvent | None = None) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: PrintEvent | None = None) -> bool:
        return False
