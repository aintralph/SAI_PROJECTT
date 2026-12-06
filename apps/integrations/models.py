from django.db import models

from common.models import BaseModel


class OutboxEvent(BaseModel):
    """Transactional outbox row for SAP, email, and external side effects."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PUBLISHED = "published", "Published"
        FAILED = "failed", "Failed"
        DEAD = "dead", "Dead letter"

    tenant = models.ForeignKey(
        "identity.Tenant", on_delete=models.CASCADE, related_name="outbox_events"
    )
    aggregate_type = models.CharField(max_length=80)
    aggregate_id = models.CharField(max_length=80)
    event_type = models.CharField(max_length=120)
    payload = models.JSONField(default=dict, blank=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING
    )
    attempts = models.PositiveIntegerField(default=0)
    next_attempt_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta(BaseModel.Meta):
        ordering = ["created_at"]
        indexes = [
            models.Index(fields=["status", "next_attempt_at"]),
            models.Index(fields=["tenant", "aggregate_type", "aggregate_id"]),
        ]

    def __str__(self):
        return f"{self.event_type} ({self.status})"
