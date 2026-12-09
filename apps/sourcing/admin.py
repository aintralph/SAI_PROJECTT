from django.contrib import admin

from common.admin_site import WorkflowInline, WorkflowRecordAdmin

from .models import Award, Quotation, QuotationLine, RFQ


class QuotationLineInline(WorkflowInline):
    model = QuotationLine
    extra = 0


@admin.register(RFQ)
class RFQAdmin(WorkflowRecordAdmin):
    list_display = ("reference", "requisition", "status", "buyer", "due_at", "tenant")
    list_filter = ("status", "tenant")
    search_fields = ("reference", "requisition__reference")


@admin.register(Quotation)
class QuotationAdmin(WorkflowRecordAdmin):
    list_display = (
        "reference",
        "rfq",
        "supplier",
        "total_amount",
        "currency",
        "status",
        "received_at",
    )
    list_filter = ("status", "tenant")
    search_fields = ("reference", "supplier__name", "rfq__reference")
    inlines = [QuotationLineInline]


@admin.register(Award)
class AwardAdmin(WorkflowRecordAdmin):
    list_display = ("rfq", "quotation", "awarded_by", "awarded_at", "status")
    list_filter = ("status", "tenant")
    search_fields = ("rfq__reference", "quotation__reference")
