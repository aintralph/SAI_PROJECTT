from django import forms
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import UserChangeForm
from django.contrib.auth.models import Group

from apps.audit.services import record_event
from common.access import ROLE_ADMIN, is_admin_user
from common.admin_site import MasterDataAdmin, TenantAdminScope, WorkflowRecordAdmin
from common.roles import ROLE_CODES

from .models import Site, Tenant, UserProfile


@admin.register(Tenant)
class TenantAdmin(WorkflowRecordAdmin):
    tenant_lookup = "pk"
    list_display = ("name", "code", "default_currency", "is_active")
    search_fields = ("name", "code")


@admin.register(Site)
class SiteAdmin(MasterDataAdmin):
    list_display = ("name", "tenant", "code", "is_active")
    list_filter = ("tenant", "is_active")
    search_fields = ("name", "code")


@admin.register(UserProfile)
class UserProfileAdmin(MasterDataAdmin):
    readonly_fields = ("user", "tenant")

    list_display = ("user", "tenant", "site", "employee_id", "department")
    list_filter = ("tenant", "site")
    search_fields = ("user__username", "employee_id", "department")

    def has_add_permission(self, request):
        return False


class RoleAssignmentForm(UserChangeForm):
    def clean_groups(self):
        groups = self.cleaned_data["groups"]
        if groups.filter(name__in=ROLE_CODES).count() > 1:
            raise forms.ValidationError("Choose at most one SAI workspace role.")
        return groups


admin.site.unregister(Group)
admin.site.unregister(get_user_model())


@admin.register(get_user_model())
class WorkspaceUserAdmin(TenantAdminScope, UserAdmin):
    tenant_lookup = "profile__tenant_id"
    form = RoleAssignmentForm
    list_filter = ("is_active",)
    fieldsets = (
        (None, {"fields": ("username", "password")}),
        ("Identity", {"fields": ("first_name", "last_name", "email")}),
        ("Workspace access", {"fields": ("is_active", "groups")}),
    )
    filter_horizontal = ("groups",)

    def get_queryset(self, request):
        return (
            super().get_queryset(request)
            .filter(is_staff=False, is_superuser=False)
            .exclude(groups__name=ROLE_ADMIN)
        )

    def formfield_for_manytomany(self, db_field, request, **kwargs):
        field = super().formfield_for_manytomany(db_field, request, **kwargs)
        if db_field.name == "groups":
            field.queryset = Group.objects.filter(name__in=set(ROLE_CODES) - {ROLE_ADMIN})
            field.label = "Workspace role"
        return field

    def has_add_permission(self, request):
        return is_admin_user(request.user)

    def has_change_permission(self, request, obj=None):
        return is_admin_user(request.user) and (
            obj is None or self.get_queryset(request).filter(pk=obj.pk).exists()
        )

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if not change:
            UserProfile.objects.get_or_create(
                user=obj, defaults={"tenant": request.user.profile.tenant}
            )


    def log_addition(self, request, obj, message):
        result = super().log_addition(request, obj, message)
        self._record_account_change(request, obj, "created")
        return result

    def log_change(self, request, obj, message):
        result = super().log_change(request, obj, message)
        if message:
            self._record_account_change(request, obj, "updated")
        return result

    def _record_account_change(self, request, obj, change):
        record_event(
            actor=request.user,
            tenant=request.user.profile.tenant,
            action=f"account.{change}",
            entity_type="user",
            entity_id=obj.get_username(),
            summary=f"Workspace account {change}",
            after={
                "roles": list(obj.groups.filter(name__in=ROLE_CODES).values_list("name", flat=True)),
                "active": obj.is_active,
            },
        )
