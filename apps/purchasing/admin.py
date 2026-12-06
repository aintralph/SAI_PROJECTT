from django.contrib import admin

from .models import POApproval, PurchaseOrder, PurchaseOrderLine


class PurchaseOrderLineInline(admin.TabularInline):
    model = PurchaseOrderLine
    extra = 0


class POApprovalInline(admin.TabularInline):
    model = POApproval
    extra = 0


@admin.register(PurchaseOrder)
class PurchaseOrderAdmin(admin.ModelAdmin):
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
