from django.contrib import admin

from .models import StockBalance, StockMovement, Warehouse


@admin.register(Warehouse)
class WarehouseAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "tenant", "site", "is_active")
    list_filter = ("tenant", "site", "is_active")
    search_fields = ("name", "code")


@admin.register(StockBalance)
class StockBalanceAdmin(admin.ModelAdmin):
    list_display = (
        "material",
        "warehouse",
        "quantity_on_hand",
        "quantity_reserved",
        "last_movement_at",
    )
    list_filter = ("warehouse", "tenant")
    search_fields = ("material__code", "material__name")


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = (
        "created_at",
        "movement_type",
        "material",
        "warehouse",
        "quantity",
        "reference",
    )
    list_filter = ("movement_type", "warehouse", "tenant")
    search_fields = ("material__code", "material__name", "reference")
    readonly_fields = [field.name for field in StockMovement._meta.fields]
