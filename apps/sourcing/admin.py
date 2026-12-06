from django.contrib import admin

from .models import Award, Quotation, QuotationLine, RFQ


class QuotationLineInline(admin.TabularInline):
    model = QuotationLine
    extra = 0


@admin.register(RFQ)
class RFQAdmin(admin.ModelAdmin):
    list_display = ("reference", "requisition", "status", "buyer", "due_at", "tenant")
    list_filter = ("status", "tenant")
    search_fields = ("reference", "requisition__reference")


@admin.register(Quotation)
class QuotationAdmin(admin.ModelAdmin):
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
class AwardAdmin(admin.ModelAdmin):
    list_display = ("rfq", "quotation", "awarded_by", "awarded_at", "status")
    list_filter = ("status", "tenant")
    search_fields = ("rfq__reference", "quotation__reference")
