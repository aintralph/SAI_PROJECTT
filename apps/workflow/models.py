from django.conf import settings
from django.db import models

from common.models import BaseModel


class WorkflowTask(BaseModel):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        CLAIMED = "claimed", "Claimed"
        DONE = "done", "Done"
        CANCELLED = "cancelled", "Cancelled"

    class Priority(models.TextChoices):
        LOW = "low", "Low"
        NORMAL = "normal", "Normal"
        HIGH = "high", "High"
        URGENT = "urgent", "Urgent"

    tenant = models.ForeignKey(
        "identity.Tenant", on_delete=models.CASCADE, related_name="workflow_tasks"
    )
    entity_type = models.CharField(max_length=80)
    entity_id = models.CharField(max_length=80)
    task_type = models.CharField(max_length=80)
    title = models.CharField(max_length=200)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.OPEN
    )
    priority = models.CharField(
        max_length=20, choices=Priority.choices, default=Priority.NORMAL
    )
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="workflow_tasks",
    )
    role_name = models.CharField(max_length=80, blank=True)
    due_at = models.DateTimeField(null=True, blank=True)
    claimed_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    payload = models.JSONField(default=dict, blank=True)

    class Meta(BaseModel.Meta):
        ordering = ["status", "due_at", "-created_at"]
        indexes = [
            models.Index(fields=["tenant", "status", "role_name"]),
            models.Index(fields=["tenant", "entity_type", "entity_id"]),
            models.Index(fields=["owner", "status"]),
        ]

    def __str__(self):
        return self.title
