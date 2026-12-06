from django.contrib.auth import get_user_model
from django.contrib.auth.signals import user_logged_in
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import Tenant, UserProfile


def ensure_profile(user):
    tenant = Tenant.objects.order_by("id").first()
    if tenant is None:
        tenant = Tenant.objects.create(code="default", name="Default tenant")
    return UserProfile.objects.get_or_create(
        user=user,
        defaults={"tenant": tenant, "site": tenant.sites.first()},
    )[0]


@receiver(post_save, sender=get_user_model())
def create_profile_for_new_user(sender, instance, created, **kwargs):
    if created:
        ensure_profile(instance)


@receiver(user_logged_in)
def create_profile_for_existing_user(sender, request, user, **kwargs):
    ensure_profile(user)
