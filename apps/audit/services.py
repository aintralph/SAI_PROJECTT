from common.context import current_correlation_id

from .models import AuditEvent


def record_event(
    *,
    actor,
    tenant,
    action,
    entity_type,
    entity_id,
    summary="",
    before=None,
    after=None,
    correlation_id=None,
):
    return AuditEvent.objects.create(
        tenant=tenant,
        actor=actor if getattr(actor, "is_authenticated", False) else None,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        summary=summary[:255],
        before=before or {},
        after=after or {},
        correlation_id=correlation_id or current_correlation_id(),
    )
