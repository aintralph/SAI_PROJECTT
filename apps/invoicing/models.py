import uuid

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from common.models import BaseModel


class Invoice(BaseModel):
    class Status(models.TextChoices):
        LOGGED = "logged", "Logged by Invoice Intake"
        HANDED_OFF = "handed_off", "Handed off to Accounting"
        UNDER_REVIEW = "under_review", "Under finance review"
        MATCHED = "matched", "Matched"
        DISPUTED = "disputed", "Disputed"
        ON_HOLD = "on_hold", "On hold"
        APPROVED_FOR_PAYMENT = "approved_for_payment", "Approved for payment"
        PAID = "paid", "Paid"
        CANCELLED = "cancelled", "Cancelled"

    REVIEW_STATUSES = (Status.HANDED_OFF, Status.UNDER_REVIEW, Status.DISPUTED, Status.ON_HOLD)

    tenant = models.ForeignKey(
        "identity.Tenant",
        on_delete=models.CASCADE,
        related_name="invoices",
    )
    reference = models.CharField(max_length=30, unique=True, blank=True)
    invoice_number = models.CharField(max_length=80)
    supplier = models.ForeignKey(
        "catalog.Supplier",
        on_delete=models.PROTECT,
        related_name="invoices",
    )
    purchase_order = models.ForeignKey(
        "purchasing.PurchaseOrder",
        on_delete=models.PROTECT,
        related_name="invoices",
    )
    delivery = models.ForeignKey(
        "receiving.Delivery",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="invoices",
    )
    invoice_date = models.DateField(null=True, blank=True)
    currency = models.CharField(max_length=3, default="PHP")
    amount = models.DecimalField(max_digits=18, decimal_places=4)
    quantity_invoiced = models.DecimalField(
        max_digits=18, decimal_places=4, default=0
    )
    status = models.CharField(
        max_length=30,
        choices=Status.choices,
        default=Status.LOGGED,
        db_index=True,
    )
    evidence_reference = models.CharField(max_length=255, blank=True)
    remarks = models.TextField(blank=True)
    logged_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="invoices_logged",
    )
    handed_off_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="invoices_handed_off",
    )
    handed_off_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="invoices_reviewed",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    approved_for_payment_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="invoices_approved_for_payment",
    )
    approved_for_payment_at = models.DateTimeField(null=True, blank=True)
    correction_owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="invoices_to_correct",
    )
    paid_at = models.DateTimeField(null=True, blank=True)
    payment_reference = models.CharField(max_length=80, blank=True)

    class Meta(BaseModel.Meta):
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["tenant", "status", "created_at"]),
            models.Index(fields=["tenant", "purchase_order"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "supplier", "invoice_number"],
                name="unique_invoice_number_per_supplier_tenant",
            )
        ]

    def __str__(self):
        return self.reference or f"Invoice {self.pk}"

    def save(self, *args, **kwargs):
        if not self.reference:
            self.reference = (
                f"INV-{timezone.now().year}-{uuid.uuid4().hex[:6].upper()}"
            )
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("invoicing:detail", args=[self.public_id])

    @property
    def accepted_quantity(self):
        if self.delivery_id:
            return sum(
                (line.quantity_accepted for line in self.delivery.lines.all()),
                start=0,
            )
        return sum(
            (line.received_quantity for line in self.purchase_order.lines.all()),
            start=0,
        )


class InvoiceMatch(BaseModel):
    class Result(models.TextChoices):
        MATCHED = "matched", "Matched"
        PRICE_VARIANCE = "price_variance", "Price variance"
        QUANTITY_VARIANCE = "quantity_variance", "Quantity variance"
        DISPUTED = "disputed", "Disputed"
        ON_HOLD = "on_hold", "On hold"

    invoice = models.ForeignKey(
        Invoice, on_delete=models.CASCADE, related_name="matches"
    )
    ordered_quantity = models.DecimalField(
        max_digits=18, decimal_places=4, default=0
    )
    ordered_value = models.DecimalField(
        max_digits=18, decimal_places=4, default=0
    )
    accepted_quantity = models.DecimalField(
        max_digits=18, decimal_places=4, default=0
    )
    accepted_value = models.DecimalField(
        max_digits=18, decimal_places=4, default=0
    )
    invoiced_quantity = models.DecimalField(
        max_digits=18, decimal_places=4, default=0
    )
    invoiced_value = models.DecimalField(
        max_digits=18, decimal_places=4, default=0
    )
    price_variance = models.DecimalField(
        max_digits=18, decimal_places=4, default=0
    )
    quantity_variance = models.DecimalField(
        max_digits=18, decimal_places=4, default=0
    )
    tolerance = models.DecimalField(
        max_digits=18, decimal_places=4, default=0
    )
    result = models.CharField(max_length=30, choices=Result.choices)
    evidence = models.JSONField(default=dict, blank=True)
    notes = models.TextField(blank=True)
    computed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="invoice_matches_computed",
    )
    computed_at = models.DateTimeField(default=timezone.now)

    class Meta(BaseModel.Meta):
        ordering = ["-computed_at"]

    def __str__(self):
        return f"{self.invoice.reference}: {self.get_result_display()}"


class Payment(BaseModel):
    class Status(models.TextChoices):
        RECORDED = "recorded", "Recorded"
        REVERSED = "reversed", "Reversed"

    invoice = models.ForeignKey(
        Invoice, on_delete=models.PROTECT, related_name="payments"
    )
    amount = models.DecimalField(max_digits=18, decimal_places=4)
    currency = models.CharField(max_length=3, default="PHP")
    reference = models.CharField(max_length=80)
    method = models.CharField(max_length=40, blank=True)
    paid_at = models.DateTimeField(default=timezone.now)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.RECORDED
    )
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="payments_recorded",
    )
    notes = models.TextField(blank=True)

    class Meta(BaseModel.Meta):
        ordering = ["-paid_at"]

    def __str__(self):
        return f"{self.invoice.reference} {self.amount}"
