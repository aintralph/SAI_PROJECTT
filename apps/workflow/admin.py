from django.contrib import admin

from common.admin_site import WorkflowRecordAdmin

from .models import WorkflowTask


@admin.register(WorkflowTask)
class WorkflowTaskAdmin(WorkflowRecordAdmin):
    list_display = (
        "title",
        "status",
        "priority",
        "role_name",
        "owner",
        "due_at",
        "tenant",
    )
    list_filter = ("status", "priority", "role_name", "tenant")
    search_fields = ("title", "entity_id", "owner__username")
