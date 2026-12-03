"""Audit helpers shared by operational services and views."""

from django.utils.text import slugify

from .context import current_correlation_id, current_request_ip, current_user_agent
from .models import AuditLog


def _actor_role(actor):
    if actor is None or not getattr(actor, "is_authenticated", False):
        return ""
    try:
        names = list(actor.groups.values_list("name", flat=True))
    except Exception:
        return ""
    return ",".join(sorted(names))[:120]


def record_audit(
    actor,
    module,
    record_reference,
    action,
    old_status="",
    new_status="",
    details="",
    *,
    event="",
    object_type="",
    object_id="",
    severity="info",
    before=None,
    after=None,
):
    """Write an immutable audit event.

    Callers are responsible for invoking this inside the same transaction as
    the business change so a rollback removes both rows together.
    """

    event = (event or slugify(action).replace("-", "."))[:80]
    return AuditLog.objects.create(
        actor=actor,
        actor_role=_actor_role(actor),
        module=module,
        record_reference=record_reference,
        event=event,
        object_type=object_type,
        object_id=str(object_id or ""),
        action=action,
        old_status=str(old_status or ""),
        new_status=str(new_status or ""),
        details=str(details or ""),
        severity=severity,
        before=before or {},
        after=after or {},
        correlation_id=current_correlation_id(),
        ip_address=current_request_ip(),
        user_agent=current_user_agent(),
    )
