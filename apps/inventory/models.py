import uuid

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from common.models import BaseModel


class Warehouse(BaseModel):
    tenant = models.ForeignKey(
        "identity.Tenant", on_delete=models.CASCADE, related_name="warehouses"
    )
    site = models.ForeignKey(
        "identity.Site",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="warehouses",
    )
    code = models.SlugField(max_length=40)
    name = models.CharField(max_length=160)
    is_active = models.BooleanField(default=True)

    class Meta(BaseModel.Meta):
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "code"],
                name="unique_warehouse_code_per_tenant",
            )
        ]

    def __str__(self):
        return self.name


class StockBalance(BaseModel):
    tenant = models.ForeignKey(
        "identity.Tenant", on_delete=models.CASCADE, related_name="stock_balances"
    )
    warehouse = models.ForeignKey(
        Warehouse, on_delete=models.PROTECT, related_name="balances"
    )
    material = models.ForeignKey(
        "catalog.Material", on_delete=models.PROTECT, related_name="stock_balances"
    )
    quantity_on_hand = models.DecimalField(
        max_digits=18, decimal_places=4, default=0
    )
    quantity_reserved = models.DecimalField(
        max_digits=18, decimal_places=4, default=0
    )
    minimum_stock = models.DecimalField(max_digits=18, decimal_places=4, null=True, blank=True)
    last_movement_at = models.DateTimeField(null=True, blank=True)

    class Meta(BaseModel.Meta):
        ordering = ["material__name"]
        constraints = [
            models.UniqueConstraint(
                fields=["warehouse", "material"],
                name="unique_stock_balance_per_warehouse_material",
            )
        ]
        indexes = [
            models.Index(fields=["tenant", "warehouse", "material"]),
        ]

    def __str__(self):
        return f"{self.material} @ {self.warehouse}: {self.quantity_on_hand}"

    @property
    def below_minimum(self):
        return self.minimum_stock is not None and self.available <= self.minimum_stock

    @property
    def available(self):
        return self.quantity_on_hand - self.quantity_reserved


class StockMovement(BaseModel):
    class Type(models.TextChoices):
        RECEIPT = "receipt", "Receipt"
        ISSUE = "issue", "Issue"
        ADJUSTMENT = "adjustment", "Adjustment"
        RETURN = "return", "Return"

    tenant = models.ForeignKey(
        "identity.Tenant", on_delete=models.CASCADE, related_name="stock_movements"
    )
    warehouse = models.ForeignKey(
        Warehouse, on_delete=models.PROTECT, related_name="movements"
    )
    material = models.ForeignKey(
        "catalog.Material", on_delete=models.PROTECT, related_name="stock_movements"
    )
    movement_type = models.CharField(max_length=20, choices=Type.choices)
    quantity = models.DecimalField(max_digits=18, decimal_places=4)
    unit_cost = models.DecimalField(max_digits=18, decimal_places=4, default=0)
    reference = models.CharField(max_length=80, blank=True)
    note = models.TextField(blank=True)
    source_type = models.CharField(max_length=60, blank=True)
    source_id = models.CharField(max_length=80, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="stock_movements",
    )

    class Meta(BaseModel.Meta):
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["tenant", "warehouse", "material", "created_at"]),
            models.Index(fields=["tenant", "source_type", "source_id"]),
        ]

    def __str__(self):
        return f"{self.get_movement_type_display()} {self.quantity} {self.material}"


class IssueRequest(BaseModel):
    """End-user request to be issued stock already held by the stockroom."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending stockroom issue"
        ISSUED = "issued", "Issued - awaiting acknowledgement"
        ACKNOWLEDGED = "acknowledged", "Acknowledged by requester"
        DISPUTED = "disputed", "Condition disputed"
        RESOLVED = "resolved", "Dispute resolved"
        REJECTED = "rejected", "Rejected"
        CANCELLED = "cancelled", "Cancelled"

    tenant = models.ForeignKey(
        "identity.Tenant",
        on_delete=models.CASCADE,
        related_name="issue_requests",
    )
    reference = models.CharField(max_length=30, unique=True, blank=True)
    requester = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="issue_requests",
    )
    requisition = models.ForeignKey(
        "requisitions.Requisition",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="issue_requests",
    )
    material = models.ForeignKey(
        "catalog.Material",
        on_delete=models.PROTECT,
        related_name="issue_requests",
    )
    quantity = models.DecimalField(max_digits=18, decimal_places=4)
    unit = models.CharField(max_length=24, default="pc")
    warehouse = models.ForeignKey(
        Warehouse,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="issue_requests",
    )
    note = models.TextField(blank=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    issued_quantity = models.DecimalField(
        max_digits=18, decimal_places=4, default=0
    )
    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="issued_requests",
    )
    issued_at = models.DateTimeField(null=True, blank=True)
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    class DisputeReason(models.TextChoices):
        MISSING = "missing", "Missing quantity"
        DAMAGED = "damaged", "Damaged item"
        WRONG = "wrong", "Wrong material"
        OTHER = "other", "Other"

    dispute_note = models.TextField(blank=True)
    dispute_reason = models.CharField(max_length=20, choices=DisputeReason.choices, blank=True)
    dispute_evidence = models.TextField(blank=True)
    replenishment_review_requested_at = models.DateTimeField(null=True, blank=True)
    resolution_note = models.TextField(blank=True)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="resolved_issue_requests",
    )
    resolved_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.TextField(blank=True)

    class Meta(BaseModel.Meta):
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["tenant", "status", "created_at"]),
            models.Index(fields=["tenant", "requester", "status"]),
        ]

    def __str__(self):
        return self.reference or f"Issue request {self.pk}"

    def save(self, *args, **kwargs):
        if not self.reference:
            self.reference = (
                f"ISS-{timezone.now().year}-{uuid.uuid4().hex[:6].upper()}"
            )
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("inventory:issue_detail", args=[self.public_id])


class ReplenishmentRequest(BaseModel):
    """A legacy Stockroom request or a proposal assigned by a Stockroom Lead."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending Stockroom Lead"
        APPROVED = "approved", "Approved"
        HELD = "held", "Held"
        REJECTED = "rejected", "Rejected"
        DRAFT_READY = "draft_ready", "Awaiting Requestor verification"
        CONVERTED = "converted", "Converted to requisition"

    tenant = models.ForeignKey(
        "identity.Tenant",
        on_delete=models.CASCADE,
        related_name="replenishment_requests",
    )
    reference = models.CharField(max_length=30, unique=True, blank=True)
    material = models.ForeignKey(
        "catalog.Material",
        on_delete=models.PROTECT,
        related_name="replenishment_requests",
    )
    quantity = models.DecimalField(max_digits=18, decimal_places=4)
    note = models.TextField(blank=True)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="replenishment_requests",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="decided_replenishments",
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.TextField(blank=True)
    requisition = models.ForeignKey(
        "requisitions.Requisition",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="replenishment_requests",
    )
    assigned_at = models.DateTimeField(null=True, blank=True)
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="replenishments_assigned",
    )
    assigned_requestor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="assigned_replenishments",
    )
    is_urgent = models.BooleanField(default=False)
    needed_by = models.DateField(null=True, blank=True)
    stock_balance = models.ForeignKey(
        StockBalance,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="replenishment_requests",
    )
    stock_snapshot = models.JSONField(default=dict, blank=True)
    assignment_context = models.JSONField(default=dict, blank=True)
    site_verification = models.JSONField(default=dict, blank=True)
    is_lead_proposal = models.BooleanField(default=False)

    class Meta(BaseModel.Meta):
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["tenant", "status", "created_at"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["stock_balance"],
                condition=models.Q(status__in=["pending", "approved", "held", "draft_ready"]),
                name="unique_open_replenishment_balance",
            ),
            models.UniqueConstraint(
                fields=["requisition"],
                condition=models.Q(requisition__isnull=False, stock_balance__isnull=False),
                name="unique_replenishment_pr_handoff",
            ),
        ]

    @property
    def needs_verification(self):
        return self.site_verification.get("required", False)

    def get_absolute_url(self):
        if self.is_lead_proposal:
            return reverse("inventory:proposal_detail", args=[self.public_id])
        return reverse("inventory:replenishment_list")

    def __str__(self):
        return self.reference or f"Replenishment {self.pk}"

    def save(self, *args, **kwargs):
        if not self.reference:
            self.reference = (
                f"RPL-{timezone.now().year}-{uuid.uuid4().hex[:6].upper()}"
            )
        super().save(*args, **kwargs)


class StockAdjustment(BaseModel):
    """A stock correction requested by SIC and approved by the Stockroom Lead."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending Stockroom Lead"
        APPROVED = "approved", "Approved and posted"
        REJECTED = "rejected", "Rejected"

    tenant = models.ForeignKey(
        "identity.Tenant",
        on_delete=models.CASCADE,
        related_name="stock_adjustments",
    )
    reference = models.CharField(max_length=30, unique=True, blank=True)
    warehouse = models.ForeignKey(
        Warehouse, on_delete=models.PROTECT, related_name="adjustments"
    )
    material = models.ForeignKey(
        "catalog.Material",
        on_delete=models.PROTECT,
        related_name="stock_adjustments",
    )
    quantity_delta = models.DecimalField(max_digits=18, decimal_places=4)
    reason = models.TextField()
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="stock_adjustments_requested",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="stock_adjustments_decided",
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.TextField(blank=True)

    class Meta(BaseModel.Meta):
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["tenant", "status", "created_at"]),
        ]

    def __str__(self):
        return self.reference or f"Adjustment {self.pk}"

    def save(self, *args, **kwargs):
        if not self.reference:
            self.reference = (
                f"ADJ-{timezone.now().year}-{uuid.uuid4().hex[:6].upper()}"
            )
        super().save(*args, **kwargs)
