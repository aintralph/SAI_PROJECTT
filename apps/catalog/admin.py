from django.contrib import admin

from .models import Material, Supplier


@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "tenant", "contact_email", "is_active")
    list_filter = ("tenant", "is_active")
    search_fields = ("name", "code", "contact_email")


@admin.register(Material)
class MaterialAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "tenant", "unit", "is_non_standard", "is_active")
    list_filter = ("tenant", "is_non_standard", "is_active")
    search_fields = ("code", "name")
