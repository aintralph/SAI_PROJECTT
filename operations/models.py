from django.conf import settings
from django.contrib.postgres.indexes import GinIndex
from django.db import models

from accounts.models import Department


class Material(models.Model):
    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=150)
    unit = models.CharField(max_length=30)
    stock_on_hand = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    reorder_level = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    is_non_standard = models.BooleanField(default=False, db_index=True)
    tracks_batch = models.BooleanField(default=False)
    shelf_life_days = models.PositiveIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(stock_on_hand__gte=0),
                name="material_stock_on_hand_non_negative",
            ),
            models.CheckConstraint(
                condition=models.Q(reorder_level__gte=0),
                name="material_reorder_level_non_negative",
            ),
        ]

    def __str__(self):
        return f"{self.code} - {self.name}"


class Supplier(models.Model):
    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=150)
    contact_person = models.CharField(max_length=100, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    is_active = models.BooleanField(default=True, db_index=True)
    is_blocked = models.BooleanField(default=False, db_index=True)
    blocked_reason = models.TextField(blank=True, default="")
    blocked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class MaterialNeed(models.Model):
    class ItemType(models.TextChoices):
        STANDARD = "standard", "Standard item"
        NON_STANDARD = "non_standard", "Non-standard item"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        CONVERTED = "converted", "Converted to PR"
        PARTIALLY_ISSUED = "partially_issued", "Partially Issued"
        ISSUED = "issued", "Issued"
        CLOSED = "closed", "Closed"
        CANCELLED = "cancelled", "Cancelled"

    reference = models.CharField(max_length=30, unique=True, db_index=True)
    item_type = models.CharField(
        max_length=20,
        choices=ItemType.choices,
        default=ItemType.STANDARD,
        db_index=True,
    )
    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        related_name="material_needs",
    )
    material = models.ForeignKey(
        Material,
        on_delete=models.PROTECT,
        related_name="needs",
    )
    supersedes = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="superseded_by",
    )
    area = models.CharField(max_length=100, blank=True)
    description = models.TextField(blank=True)
    specification = models.TextField(blank=True)
    unit = models.CharField(max_length=30, blank=True, default="")
    sap_material_code = models.CharField(
        max_length=50,
        blank=True,
        default="",
        help_text="Optional SAP material code. Leave blank for a non-standard item.",
    )
    quantity = models.DecimalField(max_digits=12, decimal_places=2)
    purpose = models.TextField(blank=True)
    needed_by = models.DateField(null=True, blank=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.OPEN,
        db_index=True,
    )
    close_reason = models.TextField(blank=True, default="")
    closed_at = models.DateTimeField(null=True, blank=True)
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="closed_needs",
    )
    cancel_reason = models.TextField(blank=True, default="")
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="cancelled_needs",
    )
    reopened_at = models.DateTimeField(null=True, blank=True)
    reopen_count = models.PositiveIntegerField(default=0)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_needs",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["status", "updated_at"],
                name="need_status_updated_idx",
            ),
            models.Index(
                fields=["created_by", "status"],
                name="need_creator_status_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(quantity__gt=0),
                name="material_need_quantity_positive",
            ),
            models.CheckConstraint(
                condition=(
                    ~models.Q(item_type="standard")
                    | models.Q(material__isnull=False)
                ),
                name="standard_need_requires_material",
            ),
            models.CheckConstraint(
                condition=(
                    ~models.Q(item_type="non_standard")
                    | (~models.Q(description="") & ~models.Q(unit=""))
                ),
                name="non_standard_need_requires_description_unit",
            ),
        ]

    def __str__(self):
        return self.reference

    @property
    def item_type_label(self):
        if self.item_type == self.ItemType.NON_STANDARD:
            return "Non-standard material"
        return "Standard material"


class PurchaseRequest(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PENDING_ODM = "pending_odm", "Pending ODM Decision"
        APPROVED = "approved", "Approved"
        RETURNED = "returned", "Returned for Correction"
        REJECTED = "rejected", "Rejected"
        SUPERSEDED = "superseded", "Superseded by Revision"
        CANCELLED = "cancelled", "Cancelled"

    reference = models.CharField(max_length=30, unique=True, db_index=True)
    material_need = models.ForeignKey(
        MaterialNeed,
        on_delete=models.PROTECT,
        related_name="purchase_requests",
    )
    revision_of = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="revisions",
    )
    revision_number = models.PositiveIntegerField(default=1)
    revision_reason = models.TextField(blank=True, default="")
    quantity_requested = models.DecimalField(
        max_digits=12, decimal_places=2, default=0
    )
    unit = models.CharField(max_length=30, blank=True, default="")
    sap_pr_number = models.CharField(max_length=50, blank=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )
    decision_notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_prs",
    )
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="decided_prs",
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    superseded_at = models.DateTimeField(null=True, blank=True)
    cancel_reason = models.TextField(blank=True, default="")
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="cancelled_prs",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["status", "updated_at"],
                name="pr_status_updated_idx",
            ),
            models.Index(
                fields=["created_by", "status"],
                name="pr_creator_status_idx",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["material_need"],
                condition=~models.Q(status__in=["superseded", "cancelled"]),
                name="one_active_purchase_request_per_need",
            ),
        ]

    def __str__(self):
        return self.reference


class Quotation(models.Model):
    reference = models.CharField(max_length=30, unique=True, db_index=True)
    purchase_request = models.ForeignKey(
        PurchaseRequest,
        on_delete=models.PROTECT,
        related_name="quotations",
    )
    supplier = models.ForeignKey(
        Supplier,
        on_delete=models.PROTECT,
        related_name="quotations",
    )
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    total_amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, default="USD")
    valid_until = models.DateField(null=True, blank=True)
    lead_time_days = models.PositiveIntegerField(null=True, blank=True)
    payment_terms = models.CharField(max_length=150, blank=True)
    warranty = models.CharField(max_length=150, blank=True)
    score = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    is_selected = models.BooleanField(default=False)
    selection_notes = models.TextField(blank=True, default="")
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_quotations",
    )
    selected_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="selected_quotations",
    )
    selected_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(unit_price__gte=0),
                name="quotation_unit_price_non_negative",
            ),
            models.CheckConstraint(
                condition=models.Q(total_amount__gte=0),
                name="quotation_total_amount_non_negative",
            ),
            models.UniqueConstraint(
                fields=["purchase_request"],
                condition=models.Q(is_selected=True),
                name="one_selected_quotation_per_request",
            ),
        ]

    def __str__(self):
        return self.reference


class PurchaseOrder(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SITE_REVIEW = "site_review", "Pending Site Lead Review"
        STRATEGIC_APPROVAL = "strategic_approval", "Pending Strategic Approval"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        PARTIALLY_DELIVERED = "partially_delivered", "Partially Delivered"
        DELIVERED = "delivered", "Delivered"
        CANCELLED = "cancelled", "Cancelled"
        SUPERSEDED = "superseded", "Superseded by Revision"

    reference = models.CharField(max_length=30, unique=True, db_index=True)
    purchase_request = models.ForeignKey(
        PurchaseRequest,
        on_delete=models.PROTECT,
        related_name="purchase_orders",
    )
    quotation = models.ForeignKey(
        Quotation,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="purchase_orders",
    )
    revision_of = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="revisions",
    )
    revision_number = models.PositiveIntegerField(default=1)
    revision_reason = models.TextField(blank=True, default="")
    supplier = models.ForeignKey(
        Supplier,
        on_delete=models.PROTECT,
        related_name="purchase_orders",
    )
    sap_po_number = models.CharField(max_length=50, blank=True)
    quantity_ordered = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    currency = models.CharField(max_length=3, default="USD")
    total_amount = models.DecimalField(max_digits=12, decimal_places=2)
    expected_delivery_date = models.DateField(null=True, blank=True)
    status = models.CharField(
        max_length=25,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_pos",
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reviewed_pos",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="approved_pos",
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    review_notes = models.TextField(blank=True, default="")
    approval_notes = models.TextField(blank=True, default="")
    delivered_at = models.DateTimeField(null=True, blank=True)
    superseded_at = models.DateTimeField(null=True, blank=True)
    cancel_reason = models.TextField(blank=True, default="")
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="cancelled_pos",
    )
    dispatch_status = models.CharField(
        max_length=20,
        choices=[
            ("not_sent", "Not sent"),
            ("sent", "Sent"),
            ("acknowledged", "Supplier acknowledged"),
            ("failed", "Dispatch failed"),
        ],
        default="not_sent",
        db_index=True,
    )
    sent_at = models.DateTimeField(null=True, blank=True)
    sent_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="sent_pos",
    )
    dispatch_method = models.CharField(max_length=20, blank=True, default="")
    dispatch_reference = models.CharField(max_length=80, blank=True, default="")
    supplier_acknowledged_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["status", "updated_at"],
                name="po_status_updated_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(total_amount__gte=0),
                name="purchase_order_total_amount_non_negative",
            ),
            models.UniqueConstraint(
                fields=["purchase_request"],
                condition=~models.Q(status__in=["cancelled", "superseded"]),
                name="one_active_purchase_order_per_request",
            ),
        ]

    def __str__(self):
        return self.reference


class Delivery(models.Model):
    class Status(models.TextChoices):
        PENDING_INSPECTION = "pending_inspection", "Pending Inspection"
        ACCEPTED = "accepted", "Accepted"
        PARTIALLY_ACCEPTED = "partially_accepted", "Partially Accepted"
        REJECTED = "rejected", "Rejected"
        RETURNED = "returned", "Returned to Supplier"

    class RejectionDisposition(models.TextChoices):
        RETURN = "return", "Return to supplier"
        SCRAP = "scrap", "Scrap"
        REWORK = "rework", "Rework"
        REPLACEMENT = "replacement", "Replacement requested"

    reference = models.CharField(max_length=30, unique=True, db_index=True)
    purchase_order = models.ForeignKey(
        PurchaseOrder,
        on_delete=models.PROTECT,
        related_name="deliveries",
    )
    status = models.CharField(
        max_length=25,
        choices=Status.choices,
        default=Status.PENDING_INSPECTION,
        db_index=True,
    )
    quantity_received = models.DecimalField(max_digits=12, decimal_places=2)
    quantity_accepted = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    quantity_rejected = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    quantity_returned = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    delivery_date = models.DateField()
    sap_gr_number = models.CharField(max_length=50, blank=True)
    gr_deferred = models.BooleanField(default=False)
    batch_number = models.CharField(max_length=60, blank=True, default="")
    expiry_date = models.DateField(null=True, blank=True)
    remarks = models.TextField(blank=True)
    inspection_notes = models.TextField(blank=True, default="")
    rejection_disposition = models.CharField(
        max_length=20,
        choices=RejectionDisposition.choices,
        blank=True,
        default="",
    )
    rejection_disposition_notes = models.TextField(blank=True, default="")
    rejection_disposition_at = models.DateTimeField(null=True, blank=True)
    rejection_disposition_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="dispositioned_deliveries",
    )
    received_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="received_deliveries",
    )
    inspected_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="inspected_deliveries",
    )
    inspected_at = models.DateTimeField(null=True, blank=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    rejected_at = models.DateTimeField(null=True, blank=True)
    returned_at = models.DateTimeField(null=True, blank=True)
    return_reason = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = "Deliveries"
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["status", "created_at"],
                name="delivery_status_created_idx",
            ),
            models.Index(
                fields=["status", "quantity_rejected"],
                name="delivery_rejected_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(quantity_received__gt=0),
                name="delivery_quantity_positive",
            ),
            models.CheckConstraint(
                condition=models.Q(quantity_accepted__gte=0),
                name="delivery_accepted_non_negative",
            ),
            models.CheckConstraint(
                condition=models.Q(quantity_rejected__gte=0),
                name="delivery_rejected_non_negative",
            ),
        ]

    def __str__(self):
        return self.reference


class IssueSlip(models.Model):
    class Status(models.TextChoices):
        ISSUED = "issued", "Issued (Awaiting Acknowledgement)"
        ACKNOWLEDGED = "acknowledged", "Acknowledged"
        DISPUTED = "disputed", "Disputed by Requester"
        RESOLVED = "resolved", "Dispute Resolved"
        CANCELLED = "cancelled", "Cancelled"

    reference = models.CharField(max_length=30, unique=True, db_index=True)
    material_need = models.ForeignKey(
        MaterialNeed,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="issue_slips",
    )
    material = models.ForeignKey(
        Material,
        on_delete=models.PROTECT,
        related_name="issue_slips",
    )
    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="issue_slips",
    )
    quantity_issued = models.DecimalField(max_digits=12, decimal_places=2)
    quantity_disputed = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ISSUED,
        db_index=True,
    )
    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="issued_slips",
    )
    issued_at = models.DateTimeField(auto_now_add=True)
    acknowledged_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="acknowledged_slips",
    )
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    condition_notes = models.TextField(blank=True, default="")
    resolution = models.CharField(
        max_length=20,
        choices=[
            ("restocked", "Returned to stock"),
            ("replaced", "Replaced"),
            ("written_off", "Written off"),
            ("accepted", "Accepted as-is"),
        ],
        blank=True,
        default="",
    )
    resolution_notes = models.TextField(blank=True, default="")
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="resolved_issues",
    )
    resolved_at = models.DateTimeField(null=True, blank=True)
    replacement_issue = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="replaces_issue",
    )
    cancel_reason = models.TextField(blank=True, default="")
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="cancelled_issues",
    )
    cancelled_at = models.DateTimeField(null=True, blank=True)
    sap_gi_number = models.CharField(max_length=50, blank=True, default="")

    class Meta:
        ordering = ["-issued_at"]
        indexes = [
            models.Index(
                fields=["status", "issued_at"],
                name="issue_status_issued_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(quantity_issued__gt=0),
                name="issue_slip_quantity_positive",
            ),
        ]

    def __str__(self):
        return self.reference


class Invoice(models.Model):
    class Status(models.TextChoices):
        LOGGED = "logged", "Logged by DCT"
        HANDED_OFF = "handed_off", "Handed Off to Accounting"
        MATCHED = "matched", "Matched and Cleared"
        DISPUTED = "disputed", "Disputed"
        ON_HOLD = "on_hold", "On Hold (No Goods)"
        RETURNED = "returned", "Returned"
        CANCELLED = "cancelled", "Cancelled"

    reference = models.CharField(max_length=30, unique=True, db_index=True)
    purchase_order = models.ForeignKey(
        PurchaseOrder,
        on_delete=models.PROTECT,
        related_name="invoices",
    )
    supplier = models.ForeignKey(
        Supplier,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="invoices",
    )
    delivery = models.ForeignKey(
        Delivery,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="invoices",
    )
    invoice_number = models.CharField(max_length=60)
    invoice_date = models.DateField(null=True, blank=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, default="USD")
    quantity_invoiced = models.DecimalField(
        max_digits=12, decimal_places=2, default=0
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.LOGGED,
        db_index=True,
    )
    match_status = models.CharField(
        max_length=30, blank=True, default="", db_index=True
    )
    payment_status = models.CharField(
        max_length=30,
        choices=[
            ("not_ready", "Not ready"),
            ("awaiting_approval", "Awaiting approval"),
            ("approved", "Approved for payment"),
            ("paid", "Paid"),
            ("cancelled", "Cancelled"),
        ],
        default="not_ready",
        db_index=True,
    )
    remarks = models.TextField(blank=True)
    review_remarks = models.TextField(blank=True, default="")
    logged_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="logged_invoices",
    )
    handed_off_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="handed_off_invoices",
    )
    handed_off_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reviewed_invoices",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    approved_for_payment_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="approved_invoices",
    )
    approved_for_payment_at = models.DateTimeField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    payment_reference = models.CharField(max_length=80, blank=True, default="")
    cancel_reason = models.TextField(blank=True, default="")
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="cancelled_invoices",
    )
    cancelled_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["status", "updated_at"],
                name="invoice_status_updated_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount__gte=0),
                name="invoice_amount_non_negative",
            ),
            models.UniqueConstraint(
                fields=["supplier", "invoice_number"],
                condition=models.Q(supplier__isnull=False),
                name="unique_supplier_invoice_number",
            ),
        ]

    def __str__(self):
        return self.reference


class StockMovement(models.Model):
    class Reason(models.TextChoices):
        DELIVERY_RECEIPT = "delivery_receipt", "Delivery receipt"
        ISSUE = "issue", "Issue to requester"
        ADJUSTMENT = "adjustment", "Stock adjustment"
        RETURN = "return", "Return / reversal"
        RESERVATION_RELEASE = "reservation_release", "Reservation release"

    material = models.ForeignKey(
        Material,
        on_delete=models.PROTECT,
        related_name="stock_movements",
    )
    delta = models.DecimalField(max_digits=12, decimal_places=2)
    reason = models.CharField(
        max_length=30,
        choices=Reason.choices,
        default=Reason.ADJUSTMENT,
        db_index=True,
    )
    note = models.TextField(blank=True, default="")
    delivery = models.ForeignKey(
        Delivery,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="stock_movements",
    )
    issue = models.ForeignKey(
        IssueSlip,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="stock_movements",
    )
    batch = models.ForeignKey(
        "MaterialBatch",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="stock_movements",
    )
    reservation = models.ForeignKey(
        "StockReservation",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="stock_movements",
    )
    adjustment = models.ForeignKey(
        "StockAdjustment",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="stock_movements",
    )
    reversal_of = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reversals",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="stock_movements",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(delta=0),
                name="stock_movement_delta_non_zero",
            ),
        ]

    def __str__(self):
        return f"{self.material} {self.delta:+} ({self.get_reason_display()})"


class ReferenceCounter(models.Model):
    prefix = models.CharField(max_length=10)
    year = models.PositiveIntegerField()
    last_value = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["prefix", "year"],
                name="unique_reference_counter_per_prefix_year",
            ),
            models.CheckConstraint(
                condition=models.Q(last_value__gte=0),
                name="reference_counter_non_negative",
            ),
        ]

    def __str__(self):
        return f"{self.prefix}-{self.year}: {self.last_value}"


class AuditLog(models.Model):
    class Severity(models.TextChoices):
        INFO = "info", "Info"
        WARNING = "warning", "Warning"
        CRITICAL = "critical", "Critical"

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_logs",
    )
    actor_role = models.CharField(max_length=120, blank=True, default="")
    module = models.CharField(max_length=30, db_index=True)
    record_reference = models.CharField(max_length=30, db_index=True)
    event = models.CharField(max_length=80, blank=True, default="", db_index=True)
    object_type = models.CharField(max_length=60, blank=True, default="")
    object_id = models.CharField(max_length=40, blank=True, default="")
    action = models.CharField(max_length=100)
    old_status = models.CharField(max_length=30, blank=True)
    new_status = models.CharField(max_length=30, blank=True)
    details = models.TextField(blank=True)
    severity = models.CharField(
        max_length=20,
        choices=Severity.choices,
        default=Severity.INFO,
        db_index=True,
    )
    before = models.JSONField(default=dict, blank=True)
    after = models.JSONField(default=dict, blank=True)
    correlation_id = models.UUIDField(null=True, blank=True, db_index=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=300, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["module", "created_at"]),
            models.Index(fields=["object_type", "object_id"]),
            models.Index(fields=["event", "created_at"]),
            models.Index(fields=["created_at"], name="audit_created_idx"),
            GinIndex(
                fields=["record_reference"],
                name="audit_reference_trgm",
                opclasses=["gin_trgm_ops"],
            ),
            GinIndex(
                fields=["details"],
                name="audit_details_trgm",
                opclasses=["gin_trgm_ops"],
            ),
        ]

    def __str__(self):
        return f"{self.module} {self.record_reference}: {self.action}"


class IdempotencyKey(models.Model):
    """A replay guard for state-changing form submissions."""

    key = models.CharField(max_length=64, unique=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="idempotency_keys",
    )
    action = models.CharField(max_length=80, db_index=True)
    request_hash = models.CharField(max_length=64, blank=True, default="")
    object_type = models.CharField(max_length=60, blank=True, default="")
    object_id = models.CharField(max_length=40, blank=True, default="")
    response_status = models.PositiveIntegerField(null=True, blank=True)
    response_reference = models.CharField(max_length=80, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.action}:{self.key}"


class SapPosting(models.Model):
    class Kind(models.TextChoices):
        PR = "pr", "Purchase request"
        PO = "po", "Purchase order"
        GR = "gr", "Goods receipt"
        GI = "gi", "Goods issue"
        INVOICE = "invoice", "Invoice"
        PAYMENT = "payment", "Payment"
        REVERSAL = "reversal", "Reversal"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        DEFERRED = "deferred", "Deferred"
        SENT = "sent", "Sent"
        CONFIRMED = "confirmed", "Confirmed"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"
        RECONCILED = "reconciled", "Reconciled"

    kind = models.CharField(max_length=20, choices=Kind.choices, db_index=True)
    object_type = models.CharField(max_length=60)
    object_id = models.CharField(max_length=40)
    object_reference = models.CharField(max_length=40, db_index=True)
    idempotency_key = models.CharField(max_length=64, unique=True)
    payload = models.JSONField(default=dict, blank=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    attempts = models.PositiveIntegerField(default=0)
    max_attempts = models.PositiveIntegerField(default=5)
    last_error = models.TextField(blank=True, default="")
    next_attempt_at = models.DateTimeField(null=True, blank=True, db_index=True)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="requested_sap_postings",
    )
    requested_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    sap_document_number = models.CharField(max_length=60, blank=True, default="")
    reconciliation_status = models.CharField(max_length=20, blank=True, default="")
    reconciled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reconciled_sap_postings",
    )
    reconciled_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True, default="")
    correlation_id = models.UUIDField(null=True, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-requested_at"]
        indexes = [
            models.Index(fields=["status", "next_attempt_at"]),
            models.Index(fields=["kind", "status"]),
        ]

    def __str__(self):
        return f"{self.get_kind_display()} {self.object_reference} ({self.status})"


class InvoiceMatch(models.Model):
    invoice = models.ForeignKey(
        Invoice, on_delete=models.CASCADE, related_name="matches"
    )
    ordered_quantity = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    ordered_value = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    accepted_quantity = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    accepted_value = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    invoiced_quantity = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    invoiced_value = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    price_variance = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    quantity_variance = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    tolerance = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    result = models.CharField(max_length=30, default="", db_index=True)
    evidence = models.JSONField(default=dict, blank=True)
    computed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="computed_invoice_matches",
    )
    computed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-computed_at"]

    def __str__(self):
        return f"{self.invoice.reference}: {self.result}"


class Payment(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="payments")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, default="USD")
    reference = models.CharField(max_length=80)
    method = models.CharField(max_length=30, blank=True, default="")
    paid_at = models.DateTimeField()
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="recorded_payments"
    )
    status = models.CharField(
        max_length=20,
        choices=[("recorded", "Recorded"), ("reversed", "Reversed")],
        default="recorded",
    )
    reversal_of = models.ForeignKey(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="reversals"
    )
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-paid_at"]

    def __str__(self):
        return f"{self.invoice.reference} {self.amount}"


class CreditNote(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="credit_notes")
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="credit_notes")
    reference = models.CharField(max_length=80)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, default="USD")
    reason = models.TextField()
    status = models.CharField(
        max_length=20,
        choices=[("open", "Open"), ("applied", "Applied"), ("cancelled", "Cancelled")],
        default="open",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_credit_notes"
    )
    applied_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.reference} {self.amount}"


class MaterialBatch(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        DEPLETED = "depleted", "Depleted"
        EXPIRED = "expired", "Expired"
        QUARANTINED = "quarantined", "Quarantined"

    material = models.ForeignKey(
        Material, on_delete=models.PROTECT, related_name="batches"
    )
    batch_number = models.CharField(max_length=60)
    expiry_date = models.DateField(null=True, blank=True, db_index=True)
    quantity_on_hand = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    delivery = models.ForeignKey(
        Delivery,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="batches",
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.ACTIVE, db_index=True
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["expiry_date", "created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["material", "batch_number"],
                condition=~models.Q(batch_number=""),
                name="unique_material_batch_number",
            ),
        ]

    def __str__(self):
        return f"{self.material.code}/{self.batch_number}"


class StockReservation(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        FULFILLED = "fulfilled", "Fulfilled"
        RELEASED = "released", "Released"
        EXPIRED = "expired", "Expired"

    material = models.ForeignKey(
        Material, on_delete=models.PROTECT, related_name="reservations"
    )
    material_need = models.ForeignKey(
        MaterialNeed, on_delete=models.PROTECT, related_name="reservations"
    )
    quantity = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.ACTIVE, db_index=True
    )
    expires_at = models.DateTimeField(null=True, blank=True, db_index=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_reservations"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["status", "expires_at"],
                name="reservation_status_expiry_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(quantity__gt=0),
                name="reservation_quantity_positive",
            ),
        ]

    def __str__(self):
        return f"{self.material.code}: {self.quantity}"


class StockAllocation(models.Model):
    delivery = models.ForeignKey(
        Delivery, on_delete=models.PROTECT, related_name="allocations"
    )
    material_need = models.ForeignKey(
        MaterialNeed, on_delete=models.PROTECT, related_name="allocations"
    )
    quantity = models.DecimalField(max_digits=12, decimal_places=2)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_allocations"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.delivery.reference} -> {self.material_need.reference}"


class StockAdjustment(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending approval"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        POSTED = "posted", "Posted"
        CANCELLED = "cancelled", "Cancelled"

    material = models.ForeignKey(
        Material, on_delete=models.PROTECT, related_name="adjustments"
    )
    batch = models.ForeignKey(
        MaterialBatch,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="adjustments",
    )
    delta = models.DecimalField(max_digits=12, decimal_places=2)

    reason_code = models.CharField(max_length=40)
    note = models.TextField(blank=True, default="")
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    threshold_snapshot = models.DecimalField(
        max_digits=12, decimal_places=2, default=0
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="requested_adjustments"
    )
    requested_at = models.DateTimeField(auto_now_add=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="decided_adjustments",
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_notes = models.TextField(blank=True, default="")
    posted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="posted_adjustments",
    )
    posted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-requested_at"]
        indexes = [
            models.Index(
                fields=["status", "requested_at"],
                name="adj_status_requested_idx",
            ),
        ]

    def __str__(self):
        return f"{self.material.code} {self.delta:+}"


class Notification(models.Model):
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="notifications",
    )
    role = models.CharField(max_length=80, blank=True, default="", db_index=True)
    title = models.CharField(max_length=200)
    body = models.TextField(blank=True, default="")
    url = models.CharField(max_length=300, blank=True, default="")
    severity = models.CharField(
        max_length=20,
        choices=[("info", "Info"), ("warning", "Warning"), ("critical", "Critical")],
        default="info",
    )
    dedupe_key = models.CharField(max_length=120, blank=True, default="", db_index=True)
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["recipient", "read_at"],
                name="notif_recipient_unread_idx",
            ),
        ]

    def __str__(self):
        return self.title


class Attachment(models.Model):
    object_type = models.CharField(max_length=60)
    object_id = models.CharField(max_length=40)
    file = models.FileField(upload_to="attachments/%Y/%m/")
    original_name = models.CharField(max_length=255)
    content_type = models.CharField(max_length=100)
    size_bytes = models.PositiveIntegerField(default=0)
    sha256 = models.CharField(max_length=64, blank=True, default="")
    description = models.CharField(max_length=200, blank=True, default="")
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="uploaded_attachments"
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-uploaded_at"]
        indexes = [models.Index(fields=["object_type", "object_id"])]

    def __str__(self):
        return self.original_name


class ClientDecision(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        CONFIRMED = "confirmed", "Confirmed"
        REJECTED = "rejected", "Rejected"
        DEFERRED = "deferred", "Deferred"

    key = models.CharField(max_length=80, unique=True)
    label = models.CharField(max_length=200)
    description = models.TextField()
    owner = models.CharField(max_length=120)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.OPEN, db_index=True
    )
    decision = models.TextField(blank=True, default="")
    evidence = models.JSONField(default=dict, blank=True)
    affected_paths = models.JSONField(default=list, blank=True)
    due_at = models.DateTimeField(null=True, blank=True)
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="confirmed_decisions",
    )
    confirmed_at = models.DateTimeField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["key"]

    def __str__(self):
        return self.label


class ComplianceRule(models.Model):
    key = models.CharField(max_length=80, unique=True)
    label = models.CharField(max_length=200)
    stage = models.CharField(max_length=40, db_index=True)
    severity = models.CharField(
        max_length=20,
        choices=[("blocking", "Blocking"), ("warning", "Warning"), ("info", "Info")],
        default="warning",
    )
    version = models.PositiveIntegerField(default=1)
    config = models.JSONField(default=dict, blank=True)
    is_active = models.BooleanField(default=True, db_index=True)
    message = models.CharField(max_length=300)

    class Meta:
        ordering = ["stage", "key"]

    def __str__(self):
        return f"{self.key} v{self.version}"


class ComplianceCheck(models.Model):
    object_type = models.CharField(max_length=60)
    object_id = models.CharField(max_length=40)
    stage = models.CharField(max_length=40, db_index=True)
    rule_key = models.CharField(max_length=80)
    rule_version = models.PositiveIntegerField(default=1)
    result = models.CharField(
        max_length=20,
        choices=[
            ("pass", "Pass"),
            ("warn", "Warn"),
            ("fail", "Fail"),
            ("na", "Not applicable"),
        ],
        default="pass",
    )
    message = models.CharField(max_length=300, blank=True, default="")
    evidence = models.JSONField(default=dict, blank=True)
    checked_at = models.DateTimeField(auto_now_add=True)
    checked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="compliance_checks",
    )

    class Meta:
        ordering = ["-checked_at"]
        indexes = [models.Index(fields=["object_type", "object_id", "stage"])]

    def __str__(self):
        return f"{self.rule_key}: {self.result}"


class AIReview(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"
        STALE = "stale", "Stale"
        DECIDED = "decided", "Decided"

    object_type = models.CharField(max_length=60)
    object_id = models.CharField(max_length=40)
    stage = models.CharField(max_length=40, db_index=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    recommendation = models.CharField(max_length=40, blank=True, default="")
    confidence = models.DecimalField(
        max_digits=4, decimal_places=3, null=True, blank=True
    )
    summary = models.TextField(blank=True, default="")
    findings = models.JSONField(default=list, blank=True)
    evidence = models.JSONField(default=dict, blank=True)
    model_name = models.CharField(max_length=80, blank=True, default="")
    model_version = models.CharField(max_length=40, blank=True, default="")
    prompt_version = models.CharField(max_length=40, blank=True, default="")
    inputs_hash = models.CharField(max_length=64, blank=True, default="")
    input_snapshot = models.JSONField(default=dict, blank=True)
    output_raw = models.JSONField(default=dict, blank=True)
    error = models.TextField(blank=True, default="")
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="requested_ai_reviews"
    )
    requested_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    latency_ms = models.PositiveIntegerField(null=True, blank=True)
    token_usage = models.JSONField(default=dict, blank=True)
    human_decision = models.CharField(max_length=40, blank=True, default="")
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="decided_ai_reviews",
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    override_reason = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["-requested_at"]
        indexes = [models.Index(fields=["object_type", "object_id", "stage"])]

    def __str__(self):
        return f"{self.stage} {self.object_type}:{self.object_id}"


class SapPostingAttempt(models.Model):
    posting = models.ForeignKey(
        SapPosting, on_delete=models.CASCADE, related_name="attempts_log"
    )
    attempt_number = models.PositiveIntegerField()
    started_at = models.DateTimeField()
    finished_at = models.DateTimeField(null=True, blank=True)
    request_hash = models.CharField(max_length=64, blank=True, default="")
    response_code = models.PositiveIntegerField(null=True, blank=True)
    response_excerpt = models.TextField(blank=True, default="")
    error = models.TextField(blank=True, default="")
    retryable = models.BooleanField(default=True)

    class Meta:
        ordering = ["-attempt_number"]

    def __str__(self):
        return f"{self.posting_id} #{self.attempt_number}"
