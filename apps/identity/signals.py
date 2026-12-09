from django.contrib.auth import get_user_model
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import Tenant, UserProfile


def ensure_profile(user):
    tenants = list(Tenant.objects.order_by("id")[:2])
    if len(tenants) != 1:
        return None
    tenant = tenants[0]
    return UserProfile.objects.get_or_create(
        user=user,
        defaults={"tenant": tenant, "site": tenant.sites.first()},
    )[0]


@receiver(post_save, sender=get_user_model())
def create_profile_for_new_user(sender, instance, created, **kwargs):
    if created:
        ensure_profile(instance)
