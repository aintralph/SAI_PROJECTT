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


def _severity(value):
    allowed = {choice for choice, _label in AuditLog.Severity.choices}
    return value if value in allowed else AuditLog.Severity.INFO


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
    severity=AuditLog.Severity.INFO,
    before=None,
    after=None,
    actor_role=None,
    correlation_id=None,
    ip_address=None,
    user_agent="",
):
    """Write an immutable audit event.

    Callers are responsible for invoking this inside the same transaction as
    the business change so a rollback removes both rows together.
    """

    event = (event or slugify(action).replace("-", "."))[:80]
    role = _actor_role(actor) if actor_role is None else str(actor_role)[:120]
    return AuditLog.objects.create(
        actor=actor,
        actor_role=role,
        module=module,
        record_reference=str(record_reference or "")[:30],
        event=event,
        object_type=str(object_type or "")[:60],
        object_id=str(object_id or "")[:40],
        action=action,
        old_status=str(old_status or "")[:30],
        new_status=str(new_status or "")[:30],
        details=str(details or ""),
        severity=_severity(severity),
        before=before or {},
        after=after or {},
        correlation_id=(
            correlation_id if correlation_id is not None else current_correlation_id()
        ),
        ip_address=ip_address if ip_address is not None else current_request_ip(),
        user_agent=str(user_agent or current_user_agent() or "")[:300],
    )
