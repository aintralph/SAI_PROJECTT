from django.contrib import admin

from common.admin_site import WorkflowInline, WorkflowRecordAdmin

from .models import Requisition, RequisitionEvent, RequisitionLine


class RequisitionLineInline(WorkflowInline):
    model = RequisitionLine


class RequisitionEventInline(WorkflowInline):
    model = RequisitionEvent
    extra = 0
    readonly_fields = ("actor", "action", "from_status", "to_status", "note")


@admin.register(Requisition)
class RequisitionAdmin(WorkflowRecordAdmin):
    list_display = (
        "reference",
        "requester",
        "status",
        "needed_by",
        "tenant",
    )
    list_filter = ("status", "tenant")
    search_fields = ("reference", "justification", "requester__username")
    inlines = [RequisitionLineInline, RequisitionEventInline]
    readonly_fields = ("reference", "submitted_at", "decided_at", "public_id")
