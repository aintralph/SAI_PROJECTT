from django.contrib import admin

from .models import Delivery, DeliveryLine, Inspection, NonConformance


class DeliveryLineInline(admin.TabularInline):
    model = DeliveryLine
    extra = 0


@admin.register(Delivery)
class DeliveryAdmin(admin.ModelAdmin):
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
class InspectionAdmin(admin.ModelAdmin):
    list_display = ("delivery_line", "inspector", "result", "inspected_at")
    list_filter = ("result",)


@admin.register(NonConformance)
class NonConformanceAdmin(admin.ModelAdmin):
    list_display = ("delivery_line", "status", "created_at", "tenant")
    list_filter = ("status", "tenant")
    search_fields = ("reason", "delivery_line__delivery__reference")
