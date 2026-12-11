from django.contrib import admin

from common.admin_site import WorkflowInline, WorkflowRecordAdmin

from .models import Delivery, DeliveryLine, Inspection, NonConformance


class DeliveryLineInline(WorkflowInline):
    model = DeliveryLine
    extra = 0


@admin.register(Delivery)
class DeliveryAdmin(WorkflowRecordAdmin):
    list_display = (
        "reference",
        "purchase_order",
        "supplier",
        "warehouse",
        "status",
        "received_at",
        "tenant",
    )
    list_filter = ("status", "warehouse", "tenant")
    search_fields = ("reference", "purchase_order__reference", "supplier__name")
    inlines = [DeliveryLineInline]


@admin.register(Inspection)
class InspectionAdmin(WorkflowRecordAdmin):
    tenant_lookup = "delivery_line__delivery__tenant_id"
    list_display = ("delivery_line", "inspector", "result", "inspected_at")
    list_filter = ("result",)


@admin.register(NonConformance)
class NonConformanceAdmin(WorkflowRecordAdmin):
    list_display = ("delivery_line", "status", "created_at", "tenant")
    list_filter = ("status", "tenant")
    search_fields = ("reason", "delivery_line__delivery__reference")
