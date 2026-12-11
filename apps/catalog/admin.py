from collections import defaultdict

from django.contrib import admin, messages
from django.contrib.admin.views.main import ChangeList
from django.db import router, transaction
from django.db.models import OuterRef, Subquery
from django.db.models.functions import Lower, Trim
from django.template.loader import render_to_string
from django.utils import timezone

from apps.audit.services import record_event
from apps.identity.models import Tenant
from common.admin_site import MasterDataAdmin

from .forms import MaterialAdminForm, materials_with_same_name
from .models import Material, Supplier


@admin.register(Supplier)
class SupplierAdmin(MasterDataAdmin):
    list_display = ("name", "code", "tenant", "contact_email", "is_active")
    list_filter = ("tenant", "is_active")
    search_fields = ("name", "code", "contact_email")


class MaterialCatalogFilter(admin.SimpleListFilter):
    title = "catalog view"
    parameter_name = "catalog_view"

    def lookups(self, request, model_admin):
        return [("archived", "Archived duplicates")]

    def queryset(self, request, queryset):
        return queryset.filter(consolidated_into__isnull=self.value() != "archived")

    def choices(self, changelist):
        choices = super().choices(changelist)
        yield {**next(choices), "display": "Current materials"}
        yield from choices


class MaterialChangeList(ChangeList):
    def get_queryset(self, request, exclude_parameters=None):
        matches = super().get_queryset(request, exclude_parameters)
        if exclude_parameters is not None:
            return matches

        self.matching_records = matches.annotate(group_name=Lower(Trim("name")))
        representative = self.matching_records.filter(
            tenant_id=OuterRef("tenant_id"), group_name=OuterRef("group_name")
        ).order_by("-is_active", "is_non_standard", "pk")
        return self.matching_records.filter(pk=Subquery(representative.values("pk")[:1]))

    def get_results(self, request):
        super().get_results(request)
        self.result_list = list(self.result_list)
        members = defaultdict(list)
        page_names = {record.group_name for record in self.result_list}
        for record in self.matching_records.filter(group_name__in=page_names).order_by(
            "is_non_standard", "-is_active", "code", "pk"
        ):
            members[record.tenant_id, record.group_name].append(record)
        for record in self.result_list:
            record.group_members = members[record.tenant_id, record.group_name]


@admin.register(Material)
class MaterialAdmin(MasterDataAdmin):
    form = MaterialAdminForm
    list_display = ("material_name", "catalog_units", "catalog_status", "tenant")
    list_display_links = None
    list_filter = (MaterialCatalogFilter, "tenant", "is_non_standard", "is_active")
    list_select_related = ("tenant",)
    search_fields = ("code", "name")
    show_full_result_count = False
    actions = None

    def get_changelist(self, request, **kwargs):
        return MaterialChangeList

    @admin.display(description="Material name", ordering="name")
    def material_name(self, obj):
        return render_to_string("admin/catalog/material/group_name.html", {"group": obj})

    @admin.display(description="Unit")
    def catalog_units(self, obj):
        return ", ".join(sorted({member.unit for member in obj.group_members}))

    @admin.display(description="Catalog status")
    def catalog_status(self, obj):
        if obj.consolidated_into_id:
            return "Archived duplicate"
        types = {member.is_non_standard for member in obj.group_members}
        status = "Standard and non-standard" if len(types) > 1 else (
            "Non-standard" if obj.is_non_standard else "Standard"
        )
        if not obj.is_active:
            return f"{status} · Inactive"
        return status

    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and (
            obj is None or obj.consolidated_into_id is None
        )

    def get_fields(self, request, obj=None):
        fields = super().get_fields(request, obj)
        if obj and not obj.consolidated_into_id and not obj.is_non_standard:
            if materials_with_same_name(obj).filter(is_non_standard=True).exists():
                return fields
        return [field for field in fields if field != "archive_matching_materials"]

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.consolidated_into_id:
            return ("consolidated_into",)
        return super().get_readonly_fields(request, obj)

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        if request.method != "POST":
            return super().changeform_view(request, object_id, form_url, extra_context)

        # Serialize catalog edits within a tenant before the admin loads and validates the form.
        using = router.db_for_write(self.model)
        with transaction.atomic(using=using):
            Tenant.objects.using(using).select_for_update().get(pk=request.user.profile.tenant_id)
            return super().changeform_view(request, object_id, form_url, extra_context)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if not form.duplicates_to_archive:
            return

        duplicates = form.duplicates_to_archive
        archived_count = Material.objects.filter(pk__in=[item.pk for item in duplicates]).update(
            consolidated_into=obj, is_active=False, updated_at=timezone.now()
        )
        record_event(
            actor=request.user,
            tenant=obj.tenant,
            action="material.group_consolidated",
            entity_type="material",
            entity_id=obj.code,
            summary=f"Consolidated {archived_count} material records into {obj.code}",
            after={"standard_code": obj.code, "archived_codes": [item.code for item in duplicates]},
        )
        self.message_user(
            request,
            f"Archived {archived_count} non-standard entries. {obj.code} is the standard catalog material.",
            messages.SUCCESS,
        )
