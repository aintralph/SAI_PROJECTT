from django.contrib import admin

from .models import WorkflowTask


@admin.register(WorkflowTask)
class WorkflowTaskAdmin(admin.ModelAdmin):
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
