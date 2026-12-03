"""In-app notifications for queue owners and exception handlers."""

from django.contrib.auth import get_user_model

from .models import Notification


def notify(
    *,
    recipient=None,
    role="",
    title,
    body="",
    url="",
    severity="info",
    dedupe_key="",
):
    if recipient is None and not role:
        return None
    if dedupe_key and Notification.objects.filter(
        recipient=recipient, role=role, dedupe_key=dedupe_key
    ).exists():
        return None
    return Notification.objects.create(
        recipient=recipient,
        role=role,
        title=title,
        body=body,
        url=url,
        severity=severity,
        dedupe_key=dedupe_key,
    )


def notify_roles(role_slugs, *, title, body="", url="", severity="info", dedupe_key=""):
    User = get_user_model()
    users = User.objects.filter(groups__name__in=list(role_slugs)).distinct()
    created = []
    for user in users:
        item = notify(
            recipient=user,
            title=title,
            body=body,
            url=url,
            severity=severity,
            dedupe_key=dedupe_key,
        )
        if item:
            created.append(item)
    return created
