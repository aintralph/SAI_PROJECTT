import uuid

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from common.models import BaseModel


class RFQ(BaseModel):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        ISSUED = "issued", "Issued"
        QUOTES_RECEIVED = "quotes_received", "Quotes received"
        AWARDED = "awarded", "Awarded"
        CLOSED = "closed", "Closed"
        CANCELLED = "cancelled", "Cancelled"

    tenant = models.ForeignKey(
        "identity.Tenant", on_delete=models.CASCADE, related_name="rfqs"
    )
    requisition = models.ForeignKey(
        "requisitions.Requisition",
        on_delete=models.PROTECT,
        related_name="rfqs",
    )
    reference = models.CharField(max_length=30, unique=True, blank=True)
    buyer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="rfqs",
    )
    status = models.CharField(
        max_length=30, choices=Status.choices, default=Status.ISSUED
    )
    issued_at = models.DateTimeField(null=True, blank=True)
    due_at = models.DateField(null=True, blank=True)
    outreach_reference = models.CharField(max_length=255, blank=True)
    comparison_criteria = models.CharField(max_length=1000, blank=True)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="rfqs_created",
    )

    class Meta(BaseModel.Meta):
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["tenant", "status", "created_at"]),
            models.Index(fields=["tenant", "requisition"]),
        ]

    def __str__(self):
        return self.reference or f"RFQ {self.pk}"

    def save(self, *args, **kwargs):
        if not self.reference:
            self.reference = (
                f"RFQ-{timezone.now().year}-{uuid.uuid4().hex[:6].upper()}"
            )
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("sourcing:rfq_detail", args=[self.public_id])

    @property
    def is_open(self):
        return self.status in {
            self.Status.ISSUED,
            self.Status.QUOTES_RECEIVED,
        }


class Quotation(BaseModel):
    class Status(models.TextChoices):
        RECEIVED = "received", "Received"
        SELECTED = "selected", "Selected"
        REJECTED = "rejected", "Not selected"
        EXPIRED = "expired", "Expired"

    class Source(models.TextChoices):
        MANUAL = "manual", "Manual"
        EMAIL = "email", "Email"

    tenant = models.ForeignKey(
        "identity.Tenant", on_delete=models.CASCADE, related_name="quotations"
    )
    rfq = models.ForeignKey(RFQ, on_delete=models.CASCADE, related_name="quotations")
    supplier = models.ForeignKey(
        "catalog.Supplier",
        on_delete=models.PROTECT,
        related_name="quotations",
    )
    reference = models.CharField(max_length=60)
    currency = models.CharField(max_length=3, default="PHP")
    valid_until = models.DateField(null=True, blank=True)
    total_amount = models.DecimalField(max_digits=18, decimal_places=4, default=0)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.RECEIVED
    )
    source = models.CharField(
        max_length=20, choices=Source.choices, default=Source.MANUAL
    )
    received_at = models.DateTimeField(default=timezone.now)
    evidence_reference = models.CharField(max_length=255, blank=True)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="quotations_created",
    )

    class Meta(BaseModel.Meta):
        ordering = ["total_amount", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["rfq", "supplier", "reference"],
                name="unique_quotation_reference_per_supplier_rfq",
            )
        ]
        indexes = [models.Index(fields=["tenant", "rfq", "status"])]

    def __str__(self):
        return f"{self.reference} ({self.supplier})"

    @property
    def is_selected(self):
        return self.status == self.Status.SELECTED


class QuotationLine(models.Model):
    quotation = models.ForeignKey(
        Quotation, on_delete=models.CASCADE, related_name="lines"
    )
    requisition_line = models.ForeignKey(
        "requisitions.RequisitionLine",
        on_delete=models.PROTECT,
        related_name="quotation_lines",
    )
    quantity = models.DecimalField(max_digits=18, decimal_places=4)
    unit_price = models.DecimalField(max_digits=18, decimal_places=4, default=0)
    lead_time_days = models.PositiveIntegerField(null=True, blank=True)
    warranty = models.CharField(max_length=160, blank=True)
    is_compliant = models.BooleanField(default=True)
    notes = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["requisition_line__line_no"]
        constraints = [
            models.UniqueConstraint(
                fields=["quotation", "requisition_line"],
                name="unique_quotation_line_per_requisition_line",
            )
        ]

    def __str__(self):
        return f"{self.quotation.reference} line {self.requisition_line_id}"

    @property
    def line_total(self):
        return self.quantity * self.unit_price


class Award(BaseModel):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        AWARDED = "awarded", "Awarded"
        CANCELLED = "cancelled", "Cancelled"

    tenant = models.ForeignKey(
        "identity.Tenant", on_delete=models.CASCADE, related_name="awards"
    )
    rfq = models.OneToOneField(RFQ, on_delete=models.PROTECT, related_name="award")
    quotation = models.ForeignKey(
        Quotation, on_delete=models.PROTECT, related_name="awards"
    )
    awarded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="awards_granted",
    )
    awarded_at = models.DateTimeField(default=timezone.now)
    rationale = models.TextField(blank=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.AWARDED
    )

    class Meta(BaseModel.Meta):
        ordering = ["-awarded_at"]

    def __str__(self):
        return f"Award {self.rfq.reference} -> {self.quotation.supplier}"
