"""Requisition state machine and side effects."""

from datetime import datetime, time
from decimal import Decimal
import logging

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.audit.services import record_event
from apps.integrations.models import OutboxEvent
from apps.workflow.services import complete_entity_tasks, create_task
from common.permissions import has_any_role

from .models import Requisition, RequisitionEvent, RequisitionLine

logger = logging.getLogger(__name__)

APPROVER_ROLES = {
    "procurement-odm",
    "procurement-site-lead",
    "procurement-strategic-lead",
}


def record_transition(requisition, actor, action, note=""):
    RequisitionEvent.objects.create(
        requisition=requisition,
        actor=actor if getattr(actor, "is_authenticated", False) else None,
        action=action,
        from_status=requisition._old_status,
        to_status=requisition.status,
        note=note,
    )


def _draft_correspondence(requisition, action, note="", actor=None):
    """Queue or create an AI-reviewed draft after a business transition.

    The external model call must not run inside the approval transaction. In
    production the transactional outbox is used; tests and explicit sync mode
    call the service directly.
    """

    if getattr(settings, "AI_CORRESPONDENCE_ASYNC", True):
        OutboxEvent.objects.create(
            tenant=requisition.tenant,
            aggregate_type="requisition",
            aggregate_id=str(requisition.id),
            event_type="correspondence.requisition_action",
            payload={
                "requisition_id": requisition.id,
                "action": action,
                "note": note,
                "actor_id": getattr(actor, "pk", None),
            },
        )
        return
    try:
        from apps.correspondence.services import compose_for_requisition

        compose_for_requisition(
            requisition=requisition,
            actor=actor or requisition.requester,
            action=action,
            note=note,
        )
    except Exception:  # pragma: no cover - defensive integration boundary
        logger.exception(
            "Could not create correspondence draft for %s", requisition.reference
        )


STOCKROOM_ROLES = {
    "stockroom-lead",
    "storekeeper",
    "system-administrator",
}


@transaction.atomic
def create_stockroom_urgency_request(
    *, actor, material, quantity, note="", urgent=True
):
    """Stockroom Lead/SIC replenishment request with a simple Yes/No urgency."""

    if not (
        has_any_role(actor, STOCKROOM_ROLES)
        or getattr(actor, "is_staff", False)
        or getattr(actor, "is_superuser", False)
    ):
        raise ValidationError("Stockroom access is required.")
    profile = getattr(actor, "profile", None)
    if profile is None or profile.tenant_id is None:
        raise ValidationError("Your account is not assigned to a tenant.")
    quantity = Decimal(str(quantity))
    if quantity <= 0:
        raise ValidationError("Quantity must be greater than zero.")
    if material.tenant_id != profile.tenant_id:
        raise ValidationError("The material does not belong to this tenant.")

    requisition = Requisition.objects.create(
        tenant=profile.tenant,
        requester=actor,
        site=profile.site,
        department=profile.department or "Stockroom",
        justification=note,
        priority=(
            Requisition.Priority.URGENT
            if urgent
            else Requisition.Priority.NORMAL
        ),
        is_urgent=urgent,
        urgency_source=(
            Requisition.UrgencySource.STOCKROOM_LEAD if urgent else ""
        ),
        needed_by=timezone.localdate(),
    )
    RequisitionLine.objects.create(
        requisition=requisition,
        line_no=1,
        item_type=RequisitionLine.ItemType.STANDARD,
        material=material,
        description=material.name,
        specification=note,
        quantity=quantity,
        unit=material.unit,
        estimated_unit_price=Decimal("0"),
    )
    record_event(
        actor=actor,
        tenant=profile.tenant,
        action="requisition.stockroom_created",
        entity_type="requisition",
        entity_id=requisition.reference,
        summary=(
            "Urgent stockroom request"
            if urgent
            else "Stockroom replenishment request"
        ),
        after={"is_urgent": urgent, "material": material.code},
    )
    submit_requisition(requisition, actor, note)
    return requisition


@transaction.atomic
def submit_requisition(requisition, actor, note=""):
    if requisition.status not in {
        Requisition.Status.DRAFT,
        Requisition.Status.RETURNED,
    }:
        raise ValidationError("Only a draft or returned requisition can be submitted.")
    requisition._old_status = requisition.status
    if requisition.is_urgent:
        requisition.status = Requisition.Status.URGENT
        requisition.priority = Requisition.Priority.URGENT
        requisition.approval_bypassed = True
        requisition.submitted_at = timezone.now()
        requisition.save(
            update_fields=[
                "status",
                "priority",
                "approval_bypassed",
                "submitted_at",
                "updated_at",
            ]
        )
        record_transition(requisition, actor, "urgent_submitted", note)
        due_at = None
        if requisition.needed_by:
            needed_by = requisition.needed_by
            if isinstance(needed_by, str):
                from django.utils.dateparse import parse_date

                needed_by = parse_date(needed_by)
            if needed_by is not None:
                due_at = timezone.make_aware(datetime.combine(needed_by, time.max))
        create_task(
            tenant=requisition.tenant,
            entity_type="requisition",
            entity_id=requisition.id,
            task_type="urgent_requisition",
            title=f"Urgent: source {requisition.reference}",
            role_name="procurement-specialist",
            priority="urgent",
            due_at=due_at or timezone.now(),
            payload={
                "reference": requisition.reference,
                "public_id": str(requisition.public_id),
                "urgency_source": requisition.urgency_source,
            },
        )
        record_event(
            actor=actor,
            tenant=requisition.tenant,
            action="requisition.urgent_submitted",
            entity_type="requisition",
            entity_id=requisition.reference,
            summary=f"Urgent requisition routed to Purchasing: {requisition.reference}",
            after={
                "status": requisition.status,
                "urgency_source": requisition.urgency_source,
                "approval_bypassed": True,
            },
        )
        return requisition
    requisition.status = Requisition.Status.SUBMITTED
    requisition.submitted_at = timezone.now()
    requisition.save(update_fields=["status", "submitted_at", "updated_at"])
    record_transition(requisition, actor, "submitted", note)
    due_at = None
    if requisition.needed_by:
        needed_by = requisition.needed_by
        if isinstance(needed_by, str):
            from django.utils.dateparse import parse_date

            needed_by = parse_date(needed_by)
        if needed_by is not None:
            due_at = timezone.make_aware(datetime.combine(needed_by, time.max))
    create_task(
        tenant=requisition.tenant,
        entity_type="requisition",
        entity_id=requisition.id,
        task_type="requisition_review",
        title=f"Review {requisition.reference}",
        role_name="procurement-odm",
        due_at=due_at,
        payload={
            "reference": requisition.reference,
            "public_id": str(requisition.public_id),
        },
    )
    record_event(
        actor=actor,
        tenant=requisition.tenant,
        action="requisition.submitted",
        entity_type="requisition",
        entity_id=requisition.reference,
        summary=f"Submitted {requisition.reference}",
        after={"status": requisition.status},
    )
    return requisition


@transaction.atomic
def approve_requisition(requisition, actor, note=""):
    if requisition.status not in {
        Requisition.Status.SUBMITTED,
        Requisition.Status.IN_REVIEW,
    }:
        raise ValidationError("This requisition is not awaiting approval.")
    requisition._old_status = requisition.status
    requisition.status = Requisition.Status.APPROVED
    requisition.decided_at = timezone.now()
    requisition.decision_note = note
    requisition.save(
        update_fields=["status", "decided_at", "decision_note", "updated_at"]
    )
    record_transition(requisition, actor, "approved", note)
    complete_entity_tasks(
        tenant=requisition.tenant,
        entity_type="requisition",
        entity_id=requisition.id,
        actor=actor,
    )
    record_event(
        actor=actor,
        tenant=requisition.tenant,
        action="requisition.approved",
        entity_type="requisition",
        entity_id=requisition.reference,
        summary=f"Approved {requisition.reference}",
        after={"status": requisition.status},
    )
    _draft_correspondence(requisition, "approved", note, actor)
    return requisition


@transaction.atomic
def return_requisition(requisition, actor, note):
    if not note:
        raise ValidationError("A reason is required when returning a requisition.")
    if requisition.status not in {
        Requisition.Status.SUBMITTED,
        Requisition.Status.IN_REVIEW,
    }:
        raise ValidationError("This requisition is not awaiting review.")
    requisition._old_status = requisition.status
    requisition.status = Requisition.Status.RETURNED
    requisition.decided_at = timezone.now()
    requisition.decision_note = note
    requisition.save(
        update_fields=["status", "decided_at", "decision_note", "updated_at"]
    )
    record_transition(requisition, actor, "returned", note)
    complete_entity_tasks(
        tenant=requisition.tenant,
        entity_type="requisition",
        entity_id=requisition.id,
        actor=actor,
    )
    create_task(
        tenant=requisition.tenant,
        entity_type="requisition",
        entity_id=requisition.id,
        task_type="requisition_correction",
        title=f"Correct and resubmit {requisition.reference}",
        role_name="requestor",
        payload={"reference": requisition.reference, "reason": note},
    )
    record_event(
        actor=actor,
        tenant=requisition.tenant,
        action="requisition.returned",
        entity_type="requisition",
        entity_id=requisition.reference,
        summary=f"Returned {requisition.reference}",
        after={"status": requisition.status, "reason": note},
    )
    _draft_correspondence(requisition, "returned", note, actor)
    return requisition


@transaction.atomic
def reject_requisition(requisition, actor, note):
    if not note:
        raise ValidationError("A reason is required when rejecting a requisition.")
    if requisition.status not in {
        Requisition.Status.SUBMITTED,
        Requisition.Status.IN_REVIEW,
    }:
        raise ValidationError("This requisition is not awaiting review.")
    requisition._old_status = requisition.status
    requisition.status = Requisition.Status.REJECTED
    requisition.decided_at = timezone.now()
    requisition.decision_note = note
    requisition.save(
        update_fields=["status", "decided_at", "decision_note", "updated_at"]
    )
    record_transition(requisition, actor, "rejected", note)
    complete_entity_tasks(
        tenant=requisition.tenant,
        entity_type="requisition",
        entity_id=requisition.id,
        actor=actor,
    )
    record_event(
        actor=actor,
        tenant=requisition.tenant,
        action="requisition.rejected",
        entity_type="requisition",
        entity_id=requisition.reference,
        summary=f"Rejected {requisition.reference}",
        after={"status": requisition.status, "reason": note},
    )
    _draft_correspondence(requisition, "rejected", note, actor)
    return requisition


@transaction.atomic
def cancel_requisition(requisition, actor, note=""):
    if requisition.status in {
        Requisition.Status.APPROVED,
        Requisition.Status.CANCELLED,
    }:
        raise ValidationError("This requisition can no longer be cancelled.")
    requisition._old_status = requisition.status
    requisition.status = Requisition.Status.CANCELLED
    requisition.save(update_fields=["status", "updated_at"])
    record_transition(requisition, actor, "cancelled", note)
    complete_entity_tasks(
        tenant=requisition.tenant,
        entity_type="requisition",
        entity_id=requisition.id,
        actor=actor,
    )
    record_event(
        actor=actor,
        tenant=requisition.tenant,
        action="requisition.cancelled",
        entity_type="requisition",
        entity_id=requisition.reference,
        summary=f"Cancelled {requisition.reference}",
        after={"status": requisition.status},
    )
    return requisition
