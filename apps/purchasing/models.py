import uuid

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from common.models import BaseModel


class PurchaseOrder(BaseModel):
    class Status(models.TextChoices):
        PENDING_SITE_LEAD = "pending_site_lead", "Pending Site Lead approval"
        PENDING_STRATEGIC_LEAD = (
            "pending_strategic_lead",
            "Pending Strategic Lead approval",
        )
        APPROVED = "approved", "Approved"
        RETURNED = "returned", "Returned for revision"
        REJECTED = "rejected", "Rejected"
        SENT = "sent", "Sent to supplier"
        CONFIRMED = "confirmed", "Supplier confirmed"
        PARTIALLY_RECEIVED = "partially_received", "Partially received"
        RECEIVED = "received", "Received"
        CLOSED = "closed", "Closed"
        CANCELLED = "cancelled", "Cancelled"

    RECEIVING_STATUSES = (Status.SENT, Status.CONFIRMED, Status.PARTIALLY_RECEIVED)
    APPROVED_STATUSES = (
        Status.APPROVED, Status.SENT, Status.CONFIRMED, Status.PARTIALLY_RECEIVED,
        Status.RECEIVED, Status.CLOSED,
    )

    tenant = models.ForeignKey(
        "identity.Tenant", on_delete=models.CASCADE, related_name="purchase_orders"
    )
    requisition = models.ForeignKey(
        "requisitions.Requisition",
        on_delete=models.PROTECT,
        related_name="purchase_orders",
    )
    award = models.OneToOneField(
        "sourcing.Award",
        on_delete=models.PROTECT,
        related_name="purchase_order",
    )
    supplier = models.ForeignKey(
        "catalog.Supplier",
        on_delete=models.PROTECT,
        related_name="purchase_orders",
    )
    site = models.ForeignKey(
        "identity.Site",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="purchase_orders",
    )
    reference = models.CharField(max_length=30, unique=True, blank=True)
    status = models.CharField(
        max_length=30,
        choices=Status.choices,
        default=Status.PENDING_SITE_LEAD,
    )
    currency = models.CharField(max_length=3, default="PHP")
    subtotal = models.DecimalField(max_digits=18, decimal_places=4, default=0)
    tax_total = models.DecimalField(max_digits=18, decimal_places=4, default=0)
    total = models.DecimalField(max_digits=18, decimal_places=4, default=0)
    payment_terms = models.CharField(max_length=80, blank=True)
    expected_delivery_date = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="purchase_orders_created",
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    supplier_acknowledged_at = models.DateTimeField(null=True, blank=True)

    class Meta(BaseModel.Meta):
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["tenant", "status", "created_at"]),
            models.Index(fields=["tenant", "requisition"]),
        ]

    def __str__(self):
        return self.reference or f"PO {self.pk}"

    def save(self, *args, **kwargs):
        if not self.reference:
            self.reference = (
                f"PO-{timezone.now().year}-{uuid.uuid4().hex[:6].upper()}"
            )
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("purchasing:detail", args=[self.public_id])

    @property
    def current_approval(self):
        return self.approvals.filter(
            status=POApproval.Status.PENDING
        ).order_by("step").first()


class PurchaseOrderLine(models.Model):
    purchase_order = models.ForeignKey(
        PurchaseOrder, on_delete=models.CASCADE, related_name="lines"
    )
    line_no = models.PositiveIntegerField()
    requisition_line = models.ForeignKey(
        "requisitions.RequisitionLine",
        on_delete=models.PROTECT,
        related_name="purchase_order_lines",
    )
    material = models.ForeignKey(
        "catalog.Material",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="purchase_order_lines",
    )
    description = models.TextField(blank=True)
    quantity = models.DecimalField(max_digits=18, decimal_places=4)
    unit = models.CharField(max_length=24, default="pc")
    unit_price = models.DecimalField(max_digits=18, decimal_places=4, default=0)
    line_total = models.DecimalField(max_digits=18, decimal_places=4, default=0)
    received_quantity = models.DecimalField(
        max_digits=18, decimal_places=4, default=0
    )

    class Meta:
        ordering = ["line_no"]
        constraints = [
            models.UniqueConstraint(
                fields=["purchase_order", "line_no"],
                name="unique_po_line_number",
            )
        ]

    def __str__(self):
        return f"{self.purchase_order.reference} line {self.line_no}"


class POApproval(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        RETURNED = "returned", "Returned for revision"
        REJECTED = "rejected", "Rejected"

    purchase_order = models.ForeignKey(
        PurchaseOrder, on_delete=models.CASCADE, related_name="approvals"
    )
    step = models.PositiveSmallIntegerField()
    role_name = models.CharField(max_length=80)
    approver = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="po_approvals",
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING
    )
    note = models.TextField(blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["step"]
        constraints = [
            models.UniqueConstraint(
                fields=["purchase_order", "step"],
                name="unique_po_approval_step",
            )
        ]

    def __str__(self):
        return f"{self.purchase_order.reference} step {self.step}"
