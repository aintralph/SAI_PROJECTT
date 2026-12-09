from django.contrib import admin

from common.admin_site import WorkflowRecordAdmin

from .models import AuditEvent


@admin.register(AuditEvent)
class AuditEventAdmin(WorkflowRecordAdmin):
    list_display = ("created_at", "action", "entity_type", "entity_id", "actor")
    list_filter = ("action", "entity_type")
    search_fields = ("entity_id", "summary", "actor__username")
    readonly_fields = (
        "tenant",
        "actor",
        "action",
        "entity_type",
        "entity_id",
        "summary",
        "before",
        "after",
        "correlation_id",
        "created_at",
        "updated_at",
    )
