from django.db import models

from common.models import BaseModel


class Supplier(BaseModel):
    tenant = models.ForeignKey(
        "identity.Tenant", on_delete=models.CASCADE, related_name="suppliers"
    )
    code = models.SlugField(max_length=40)
    name = models.CharField(max_length=200)
    contact_name = models.CharField(max_length=160, blank=True)
    contact_email = models.EmailField(blank=True)
    contact_phone = models.CharField(max_length=40, blank=True)
    payment_terms = models.CharField(max_length=80, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta(BaseModel.Meta):
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "code"], name="unique_supplier_code_per_tenant"
            )
        ]

    def __str__(self):
        return self.name


class Material(BaseModel):
    tenant = models.ForeignKey(
        "identity.Tenant", on_delete=models.CASCADE, related_name="materials"
    )
    code = models.CharField(max_length=60)
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    unit = models.CharField(max_length=24, default="pc")
    is_non_standard = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    class Meta(BaseModel.Meta):
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "code"], name="unique_material_code_per_tenant"
            )
        ]

    def __str__(self):
        return f"{self.code} - {self.name}"
