import uuid

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from common.models import BaseModel


def uses_piece_counts(unit):
    return unit.strip().casefold() in {"pc", "pcs", "piece", "pieces", "ea", "each"}


class Delivery(BaseModel):
    class Status(models.TextChoices):
        PENDING_INSPECTION = "pending_inspection", "Pending inspection"
        RECEIVED = "received", "Received"
        ACCEPTED = "accepted", "Accepted"
        PARTIALLY_ACCEPTED = "partially_accepted", "Partially accepted"
        REJECTED = "rejected", "Rejected"
        CLOSED = "closed", "Closed"

    ACCEPTED_STATUSES = (Status.ACCEPTED, Status.PARTIALLY_ACCEPTED)

    class EndUserStatus(models.TextChoices):
        PENDING = "pending", "Awaiting end-user acceptance"
        ACCEPTED = "accepted", "Accepted by end user"
        DISPUTED = "disputed", "Disputed by end user"

    tenant = models.ForeignKey(
        "identity.Tenant", on_delete=models.CASCADE, related_name="deliveries"
    )
    reference = models.CharField(max_length=30, unique=True, blank=True)
    purchase_order = models.ForeignKey(
        "purchasing.PurchaseOrder",
        on_delete=models.PROTECT,
        related_name="deliveries",
    )
    supplier = models.ForeignKey(
        "catalog.Supplier",
        on_delete=models.PROTECT,
        related_name="deliveries",
    )
    site = models.ForeignKey(
        "identity.Site",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="deliveries",
    )
    warehouse = models.ForeignKey(
        "inventory.Warehouse",
        on_delete=models.PROTECT,
        related_name="deliveries",
    )
    status = models.CharField(
        max_length=30,
        choices=Status.choices,
        default=Status.PENDING_INSPECTION,
    )
    received_at = models.DateTimeField(default=timezone.now)
    inspected_at = models.DateTimeField(null=True, blank=True)
    end_user_status = models.CharField(
        max_length=20,
        choices=EndUserStatus.choices,
        default=EndUserStatus.PENDING,
        db_index=True,
    )
    end_user_checked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="delivery_acceptances",
    )
    end_user_checked_at = models.DateTimeField(null=True, blank=True)
    end_user_notes = models.TextField(blank=True)
    evidence_reference = models.CharField(max_length=255, blank=True)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="deliveries_created",
    )

    class Meta(BaseModel.Meta):
        ordering = ["-received_at"]
        indexes = [
            models.Index(fields=["tenant", "status", "received_at"]),
            models.Index(fields=["tenant", "purchase_order"]),
        ]

    def __str__(self):
        return self.reference or f"Delivery {self.pk}"

    def save(self, *args, **kwargs):
        if not self.reference:
            self.reference = (
                f"GR-{timezone.now().year}-{uuid.uuid4().hex[:6].upper()}"
            )
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("receiving:detail", args=[self.public_id])


class DeliveryLine(models.Model):
    class Disposition(models.TextChoices):
        RESTOCK = "restock", "Restock"
        RETURN = "return", "Return to supplier"
        QUARANTINE = "quarantine", "Quarantine"

    delivery = models.ForeignKey(
        Delivery, on_delete=models.CASCADE, related_name="lines"
    )
    purchase_order_line = models.ForeignKey(
        "purchasing.PurchaseOrderLine",
        on_delete=models.PROTECT,
        related_name="delivery_lines",
    )
    quantity_expected = models.DecimalField(max_digits=18, decimal_places=4)
    quantity_received = models.DecimalField(max_digits=18, decimal_places=4)
    quantity_accepted = models.DecimalField(
        max_digits=18, decimal_places=4, default=0
    )
    quantity_rejected = models.DecimalField(
        max_digits=18, decimal_places=4, default=0
    )
    disposition = models.CharField(
        max_length=20, choices=Disposition.choices, default=Disposition.RESTOCK
    )
    notes = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["purchase_order_line__line_no"]
        constraints = [
            models.UniqueConstraint(
                fields=["delivery", "purchase_order_line"],
                name="unique_delivery_line_per_po_line",
            )
        ]

    def __str__(self):
        return f"{self.delivery.reference} line {self.purchase_order_line_id}"

    @property
    def whole_inspection_units(self):
        return (
            uses_piece_counts(self.purchase_order_line.unit)
            and self.quantity_received == self.quantity_received.to_integral_value()
        )


class Inspection(BaseModel):
    class Result(models.TextChoices):
        ACCEPTED = "accepted", "Accepted"
        PARTIALLY_ACCEPTED = "partially_accepted", "Partially accepted"
        REJECTED = "rejected", "Rejected"

    delivery_line = models.OneToOneField(
        DeliveryLine, on_delete=models.CASCADE, related_name="inspection"
    )
    inspector = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="inspections",
    )
    result = models.CharField(max_length=30, choices=Result.choices)
    inspected_at = models.DateTimeField(default=timezone.now)
    notes = models.TextField(blank=True)

    def __str__(self):
        return f"Inspection {self.delivery_line_id}: {self.result}"


class NonConformance(BaseModel):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        RESOLVED = "resolved", "Resolved"
        CLOSED = "closed", "Closed"

    tenant = models.ForeignKey(
        "identity.Tenant", on_delete=models.CASCADE, related_name="non_conformances"
    )
    delivery_line = models.ForeignKey(
        DeliveryLine, on_delete=models.CASCADE, related_name="non_conformances"
    )
    reason = models.TextField()
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.OPEN
    )
    resolution = models.TextField(blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="non_conformances_created",
    )

    class Meta(BaseModel.Meta):
        ordering = ["-created_at"]

    def __str__(self):
        return f"NCR {self.delivery_line.delivery.reference}"
