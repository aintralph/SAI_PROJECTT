import uuid

from django.db import models


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class PublicIdModel(models.Model):
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)

    class Meta:
        abstract = True


class BaseModel(TimeStampedModel, PublicIdModel):
    """Standard base for tenant-scoped domain records."""

    class Meta:
        abstract = True
        ordering = ["-created_at"]
