from django.conf import settings
from django.db import models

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
