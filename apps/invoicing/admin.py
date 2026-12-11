from django.contrib import admin

from common.admin_site import WorkflowRecordAdmin

from .models import Invoice, InvoiceMatch, Payment


@admin.register(Invoice)
class InvoiceAdmin(WorkflowRecordAdmin):
    list_display = (
        "reference",
        "invoice_number",
        "supplier",
        "purchase_order",
        "amount",
        "status",
        "created_at",
    )
    list_filter = ("status", "tenant", "supplier")
    search_fields = ("reference", "invoice_number", "purchase_order__reference")
    readonly_fields = ("reference", "public_id", "created_at", "updated_at")


@admin.register(InvoiceMatch)
class InvoiceMatchAdmin(WorkflowRecordAdmin):
    tenant_lookup = "invoice__tenant_id"
    list_display = (
        "invoice",
        "result",
        "invoiced_value",
        "accepted_value",
        "price_variance",
        "quantity_variance",
        "computed_at",
    )
    list_filter = ("result",)
    readonly_fields = ("public_id", "created_at", "updated_at")


@admin.register(Payment)
class PaymentAdmin(WorkflowRecordAdmin):
    tenant_lookup = "invoice__tenant_id"
    list_display = (
        "invoice",
        "reference",
        "amount",
        "currency",
        "status",
        "paid_at",
        "recorded_by",
    )
    list_filter = ("status", "currency")
    search_fields = ("reference", "invoice__reference")
    readonly_fields = ("public_id", "created_at", "updated_at")
