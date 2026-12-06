from django.contrib import admin

from .models import OutboxEvent


@admin.register(OutboxEvent)
class OutboxEventAdmin(admin.ModelAdmin):
    list_display = (
        "event_type",
        "aggregate_type",
        "aggregate_id",
        "status",
        "attempts",
        "created_at",
    )
    list_filter = ("status", "event_type", "tenant")
    search_fields = ("aggregate_id", "event_type")
    readonly_fields = ("payload", "last_error", "published_at")
