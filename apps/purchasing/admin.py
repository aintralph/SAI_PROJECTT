from django.contrib import admin

from common.admin_site import WorkflowInline, WorkflowRecordAdmin

from .models import POApproval, PurchaseOrder, PurchaseOrderLine


class PurchaseOrderLineInline(WorkflowInline):
    model = PurchaseOrderLine
    extra = 0


class POApprovalInline(WorkflowInline):
    model = POApproval
    extra = 0


@admin.register(PurchaseOrder)
class PurchaseOrderAdmin(WorkflowRecordAdmin):
    list_display = (
        "reference",
        "supplier",
        "requisition",
        "status",
        "total",
        "currency",
        "tenant",
    )
    list_filter = ("status", "tenant")
    search_fields = ("reference", "supplier__name", "requisition__reference")
    inlines = [PurchaseOrderLineInline, POApprovalInline]
    readonly_fields = ("reference", "approved_at", "sent_at", "public_id")
