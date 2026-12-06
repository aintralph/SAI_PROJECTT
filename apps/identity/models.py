import uuid

from django.conf import settings
from django.db import models

from common.models import BaseModel


class Tenant(BaseModel):
    code = models.SlugField(max_length=40, unique=True)
    name = models.CharField(max_length=160)
    default_currency = models.CharField(max_length=3, default="PHP")
    timezone = models.CharField(max_length=64, default="Asia/Manila")
    is_active = models.BooleanField(default=True)

    class Meta(BaseModel.Meta):
        ordering = ["name"]

    def __str__(self):
        return self.name


class Site(BaseModel):
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name="sites")
    code = models.SlugField(max_length=40)
    name = models.CharField(max_length=160)
    timezone = models.CharField(max_length=64, default="Asia/Manila")
    is_active = models.BooleanField(default=True)

    class Meta(BaseModel.Meta):
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "code"], name="unique_site_code_per_tenant"
            )
        ]

    def __str__(self):
        return f"{self.tenant.code}/{self.code}"


class UserProfile(BaseModel):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile",
    )
    tenant = models.ForeignKey(
        Tenant, on_delete=models.PROTECT, related_name="users"
    )
    site = models.ForeignKey(
        Site,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="users",
    )
    employee_id = models.CharField(max_length=40, blank=True)
    department = models.CharField(max_length=120, blank=True)
    phone = models.CharField(max_length=40, blank=True)

    class Meta(BaseModel.Meta):
        ordering = ["user__username"]

    def __str__(self):
        return self.user.get_username()
