from django.contrib import admin

from .models import Requisition, RequisitionEvent, RequisitionLine


class RequisitionLineInline(admin.TabularInline):
    model = RequisitionLine
    extra = 1


class RequisitionEventInline(admin.TabularInline):
    model = RequisitionEvent
    extra = 0
    readonly_fields = ("actor", "action", "from_status", "to_status", "note")


@admin.register(Requisition)
class RequisitionAdmin(admin.ModelAdmin):
    list_display = (
        "reference",
        "requester",
        "department",
        "status",
        "priority",
        "needed_by",
        "tenant",
    )
    list_filter = ("status", "priority", "tenant")
    search_fields = ("reference", "justification", "requester__username")
    inlines = [RequisitionLineInline, RequisitionEventInline]
    readonly_fields = ("reference", "submitted_at", "decided_at", "public_id")
