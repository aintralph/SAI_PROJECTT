"""Requisition state machine and side effects."""

from datetime import datetime, time
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from apps.audit.services import record_event
from apps.workflow.models import WorkflowTask
from apps.workflow.services import complete_entity_tasks, create_task
from common.access import (
    can_approve_requisition,
    ROLE_STOCKROOM_LEAD,
    has_role,
    can_cancel_requisition,
    can_submit_requisition,
)

from .models import Requisition, RequisitionEvent, RequisitionLine


def record_transition(requisition, actor, action, note=""):
    RequisitionEvent.objects.create(
        requisition=requisition,
        actor=actor if getattr(actor, "is_authenticated", False) else None,
        action=action,
        from_status=requisition._old_status,
        to_status=requisition.status,
        note=note,
    )


def _due_at_for(requisition):
    if not requisition.needed_by:
        return None
    needed_by = requisition.needed_by
    if isinstance(needed_by, str):
        from django.utils.dateparse import parse_date

        needed_by = parse_date(needed_by)
    if needed_by is None:
        return None
    return timezone.make_aware(datetime.combine(needed_by, time.max))


def _refresh_locked_requisition(requisition, actor):
    tenant_id = getattr(getattr(actor, "profile", None), "tenant_id", None)
    if tenant_id is None or requisition.tenant_id != tenant_id:
        raise ValidationError("This requisition is outside your workspace.")
    try:
        requisition.refresh_from_db(
            from_queryset=Requisition.objects.select_for_update().filter(tenant_id=tenant_id)
        )
    except Requisition.DoesNotExist as exc:
        raise ValidationError("This requisition is outside your workspace.") from exc


def odm_approved_requisitions():
    recorded_approval = RequisitionEvent.objects.filter(
        requisition_id=OuterRef("pk"),
        action="approved",
        to_status=Requisition.Status.APPROVED,
    )
    return Requisition.objects.filter(
        status__in=[
            Requisition.Status.APPROVED, Requisition.Status.SOURCING, Requisition.Status.CONVERTED,
        ],
        approval_bypassed=False,
    ).filter(Q(is_urgent=False) | Exists(recorded_approval))


def lock_requisition_for_sourcing(requisition_id, tenant_id):
    requisition = odm_approved_requisitions().select_for_update().filter(
        pk=requisition_id,
        tenant_id=tenant_id,
        status__in=[Requisition.Status.APPROVED, Requisition.Status.SOURCING],
    ).first()
    if requisition is None:
        raise ValidationError("ODM approval is required before sourcing this requisition.")
    return requisition


@transaction.atomic
def create_stockroom_urgency_request(
    *, actor, material, quantity, note="", urgent=True
):
    """Create the requisition for an approved Stockroom Lead replenishment.

    The Stockroom Lead is the approving actor. SIC/stockroom users cannot call
    this service directly; they create a ``ReplenishmentRequest`` first.
    """

    if not has_role(actor, ROLE_STOCKROOM_LEAD):
        raise ValidationError("Stockroom Lead approval is required.")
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
        justification=note,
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
    # Replenishment priority never skips ODM review.
    requisition.status = Requisition.Status.SUBMITTED
    requisition.submitted_at = timezone.now()
    requisition.save(
        update_fields=["status", "submitted_at", "updated_at"]
    )
    create_task(
        tenant=requisition.tenant,
        entity_type="requisition",
        entity_id=requisition.id,
        task_type="requisition_review",
        title=f"Review {requisition.reference}",
        role_name="procurement-odm",
        payload={
            "reference": requisition.reference,
            "public_id": str(requisition.public_id),
        },
    )
    return requisition


@transaction.atomic
def submit_requisition(requisition, actor, note=""):
    _refresh_locked_requisition(requisition, actor)
    if not can_submit_requisition(actor, requisition):
        raise ValidationError(
            "Only the requester or assigned PR owner can submit this requisition."
        )
    from apps.inventory.replenishment import validate_proposal_submission

    validate_proposal_submission(requisition, actor)
    requisition._old_status = requisition.status
    requisition.status = Requisition.Status.SUBMITTED
    requisition.submitted_at = timezone.now()
    requisition.save(update_fields=["status", "submitted_at", "updated_at"])
    record_transition(requisition, actor, "submitted", note)
    create_task(
        tenant=requisition.tenant,
        entity_type="requisition",
        entity_id=requisition.id,
        task_type="requisition_review",
        title=f"Review {requisition.reference}",
        role_name="procurement-odm",
        priority=WorkflowTask.Priority.URGENT if requisition.is_urgent else WorkflowTask.Priority.NORMAL,
        due_at=_due_at_for(requisition),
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
        after={"status": requisition.status, "is_urgent": requisition.is_urgent},
    )
    return requisition


@transaction.atomic
def approve_requisition(requisition, actor, note=""):
    if not can_approve_requisition(actor):
        raise ValidationError("ODM approval role is required.")
    _refresh_locked_requisition(requisition, actor)
    if requisition.status not in {
        Requisition.Status.SUBMITTED,
        Requisition.Status.IN_REVIEW,
    }:
        raise ValidationError("This requisition is not awaiting approval.")
    requisition._old_status = requisition.status
    requisition.status = Requisition.Status.APPROVED
    requisition.approval_bypassed = False
    requisition.decided_at = timezone.now()
    requisition.decision_note = note
    requisition.save(
        update_fields=["status", "approval_bypassed", "decided_at", "decision_note", "updated_at"]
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
    return requisition


@transaction.atomic
def return_requisition(requisition, actor, note):
    if not can_approve_requisition(actor):
        raise ValidationError("ODM review role is required.")
    if not note:
        raise ValidationError("A reason is required when returning a requisition.")
    _refresh_locked_requisition(requisition, actor)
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
        owner=requisition.requester,
        role_name="",
        payload={
            "reference": requisition.reference,
            "reason": note,
            "public_id": str(requisition.public_id),
        },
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
    return requisition


@transaction.atomic
def reject_requisition(requisition, actor, note):
    if not can_approve_requisition(actor):
        raise ValidationError("ODM review role is required.")
    if not note:
        raise ValidationError("A reason is required when rejecting a requisition.")
    _refresh_locked_requisition(requisition, actor)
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
    return requisition


@transaction.atomic
def cancel_requisition(requisition, actor, note=""):
    _refresh_locked_requisition(requisition, actor)
    if not can_cancel_requisition(actor, requisition):
        raise ValidationError(
            "Only the requester can cancel this requisition."
        )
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
