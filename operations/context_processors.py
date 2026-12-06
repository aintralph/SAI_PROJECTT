from uuid import uuid4

from django.core.cache import cache

from .modules import default_module_for_user
from .policies import user_capabilities


UNREAD_NOTIFICATIONS_CACHE_KEY = "sia:notifications:unread:{user_id}"


def unread_notification_count(user_id):
    key = UNREAD_NOTIFICATIONS_CACHE_KEY.format(user_id=user_id)
    count = cache.get(key)
    if count is None:
        from .models import Notification

        count = Notification.objects.filter(
            recipient_id=user_id, read_at__isnull=True
        ).count()
        cache.set(key, count, 30)
    return count


def invalidate_unread_notification_count(user_id):
    cache.delete(UNREAD_NOTIFICATIONS_CACHE_KEY.format(user_id=user_id))


def idempotency_key(request):
    return {"idempotency_key": uuid4().hex}


def control_access(request):
    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return {}

    match = getattr(request, "resolver_match", None)
    route_name = (match.url_name if match is not None else "") or ""
    admin_active = bool(
        match is not None and match.namespace is None and route_name.startswith("system_admin_")
    )
    records_module = default_module_for_user(request.user)
    capabilities = user_capabilities(request.user)
    return {
        "can_view_audit": "view_audit" in capabilities,
        "can_view_sap": "view_sap_queue" in capabilities,
        "can_view_exceptions": "view_exceptions" in capabilities,
        "can_manage_decisions": "manage_client_decisions" in capabilities,
        "notifications_unread": unread_notification_count(request.user.pk),
        "records_home_url": records_module["url"] if records_module else "",
        "my_work_active": route_name in {"dashboard", "notifications"},
        "records_active": route_name in {"records", "need_detail", "form_page"},
        "operations_active": route_name
        in {"exceptions", "sap_queue", "client_decisions", "audit_log"},
        "admin_active": admin_active,
        "settings_active": route_name
        in {"settings", "profile", "password_change", "account_health"},
    }
