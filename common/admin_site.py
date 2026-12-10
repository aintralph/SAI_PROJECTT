from django.contrib import admin
from django.contrib.admin.forms import AdminAuthenticationForm
from django.core.exceptions import ValidationError

from common.access import is_admin_user


class AdministratorLoginForm(AdminAuthenticationForm):
    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not is_admin_user(user):
            raise ValidationError(
                self.error_messages["invalid_login"],
                code="invalid_login",
                params={"username": self.username_field.verbose_name},
            )


class SAIAdminSite(admin.AdminSite):
    login_form = AdministratorLoginForm
    index_template = "admin/workspace_index.html"

    def has_permission(self, request):
        return is_admin_user(request.user)


class WorkspaceAdminPermissions:
    def has_module_permission(self, request):
        return is_admin_user(request.user)

    def has_view_permission(self, request, obj=None):
        return is_admin_user(request.user)

    def has_delete_permission(self, request, obj=None):
        return False


class TenantAdminScope(WorkspaceAdminPermissions):
    tenant_lookup = "tenant_id"

    def get_queryset(self, request):
        return super().get_queryset(request).filter(
            **{self.tenant_lookup: request.user.profile.tenant_id}
        )

    def get_list_filter(self, request):
        return [
            (field, admin.RelatedOnlyFieldListFilter)
            if isinstance(field, str) and self.model._meta.get_field(field).is_relation else field
            for field in super().get_list_filter(request)
        ]


class MasterDataAdmin(TenantAdminScope, admin.ModelAdmin):
    def has_add_permission(self, request):
        return is_admin_user(request.user)

    def has_change_permission(self, request, obj=None):
        return is_admin_user(request.user)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "tenant":
            kwargs["queryset"] = db_field.related_model.objects.filter(
                pk=request.user.profile.tenant_id
            )
        elif db_field.name == "site":
            kwargs["queryset"] = db_field.related_model.objects.filter(
                tenant_id=request.user.profile.tenant_id
            )
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


class ReadOnlyWorkflowMixin(WorkspaceAdminPermissions):
    """Operational transitions must run through the workflow services."""

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class WorkflowRecordAdmin(ReadOnlyWorkflowMixin, TenantAdminScope, admin.ModelAdmin):
    pass


class WorkflowInline(ReadOnlyWorkflowMixin, admin.TabularInline):
    extra = 0
