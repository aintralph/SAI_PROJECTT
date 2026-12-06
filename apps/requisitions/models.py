import uuid

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from common.models import BaseModel


class Requisition(BaseModel):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SUBMITTED = "submitted", "Submitted"
        IN_REVIEW = "in_review", "In review"
        APPROVED = "approved", "Approved"
        URGENT = "urgent", "Urgent - purchasing"
        SOURCING = "sourcing", "Sourcing in progress"
        CONVERTED = "converted", "Converted to PO"
        RETURNED = "returned", "Returned for information"
        REJECTED = "rejected", "Rejected"
        CANCELLED = "cancelled", "Cancelled"

    class Priority(models.TextChoices):
        LOW = "low", "Low"
        NORMAL = "normal", "Normal"
        HIGH = "high", "High"
        URGENT = "urgent", "Urgent"

    class UrgencySource(models.TextChoices):
        END_USER = "end_user", "End user"
        STOCKROOM_LEAD = "stockroom_lead", "Stockroom Lead"

    tenant = models.ForeignKey(
        "identity.Tenant",
        on_delete=models.CASCADE,
        related_name="requisitions",
    )
    reference = models.CharField(max_length=30, unique=True, blank=True)
    requester = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="requisitions",
    )
    site = models.ForeignKey(
        "identity.Site",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="requisitions",
    )
    department = models.CharField(max_length=120)
    justification = models.TextField(blank=True)
    priority = models.CharField(
        max_length=20, choices=Priority.choices, default=Priority.NORMAL
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.DRAFT
    )
    is_urgent = models.BooleanField(default=False, db_index=True)
    urgency_source = models.CharField(
        max_length=20, choices=UrgencySource.choices, blank=True
    )
    approval_bypassed = models.BooleanField(default=False)
    needed_by = models.DateField(null=True, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.TextField(blank=True)

    class Meta(BaseModel.Meta):
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["tenant", "status", "created_at"]),
            models.Index(fields=["tenant", "requester", "status"]),
        ]

    def __str__(self):
        return self.reference or f"Requisition {self.pk}"

    def save(self, *args, **kwargs):
        if not self.reference:
            year = timezone.now().year
            self.reference = f"REQ-{year}-{uuid.uuid4().hex[:6].upper()}"
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("requisitions:detail", args=[self.public_id])

    @property
    def total_estimated(self):
        return sum((line.line_total for line in self.lines.all()), start=0)

    @property
    def can_edit(self):
        return self.status in {self.Status.DRAFT, self.Status.RETURNED}


class RequisitionLine(models.Model):
    class ItemType(models.TextChoices):
        STANDARD = "standard", "Standard material"
        NON_STANDARD = "non_standard", "Non-standard material"

    requisition = models.ForeignKey(
        Requisition, on_delete=models.CASCADE, related_name="lines"
    )
    line_no = models.PositiveIntegerField(default=1)
    item_type = models.CharField(
        max_length=20,
        choices=ItemType.choices,
        default=ItemType.STANDARD,
        db_index=True,
    )
    material = models.ForeignKey(
        "catalog.Material",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="requisition_lines",
    )
    description = models.TextField(blank=True)
    specification = models.TextField(blank=True)
    quantity = models.DecimalField(max_digits=18, decimal_places=4)
    unit = models.CharField(max_length=24, default="pc")
    estimated_unit_price = models.DecimalField(
        max_digits=18, decimal_places=4, default=0
    )

    class Meta:
        ordering = ["line_no"]
        constraints = [
            models.UniqueConstraint(
                fields=["requisition", "line_no"],
                name="unique_requisition_line_number",
            )
        ]

    def __str__(self):
        return f"{self.requisition.reference} line {self.line_no}"

    @property
    def line_total(self):
        return self.quantity * self.estimated_unit_price

    @property
    def item_type_label(self):
        return self.get_item_type_display()

    @property
    def display_description(self):
        if self.item_type == self.ItemType.NON_STANDARD:
            return self.description
        return str(self.material) if self.material_id else self.description


class RequisitionEvent(models.Model):
    requisition = models.ForeignKey(
        Requisition, on_delete=models.CASCADE, related_name="events"
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    action = models.CharField(max_length=40)
    from_status = models.CharField(max_length=20, blank=True)
    to_status = models.CharField(max_length=20, blank=True)
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.requisition.reference}: {self.action}"
