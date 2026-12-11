from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.audit.services import record_event
from apps.workflow.services import complete_entity_tasks, create_task
from common.access import (
    ROLE_STOCKROOM_LEAD,
    has_role,
    can_acknowledge_issue,
    can_approve_adjustment,
    can_approve_replenishment,
    can_post_stock,
    can_record_issue,
    can_request_adjustment,
    can_request_issue,
    can_request_replenishment,
    can_resolve_issue_dispute,
)

from .models import (
    IssueRequest,
    ReplenishmentRequest,
    StockAdjustment,
    StockBalance,
    StockMovement,
    Warehouse,
)


@transaction.atomic
def post_movement(
    *,
    actor,
    warehouse,
    material,
    movement_type,
    quantity,
    unit_cost=Decimal("0"),
    reference="",
    note="",
    source_type="",
    source_id="",
):
    if not can_post_stock(actor):
        raise ValidationError("Stockroom stock-posting access is required.")
    quantity = Decimal(str(quantity))
    if quantity == 0:
        raise ValidationError("Movement quantity cannot be zero.")
    if movement_type in {
        StockMovement.Type.ISSUE,
    } and quantity > 0:
        quantity = -quantity
    if movement_type in {
        StockMovement.Type.RECEIPT,
        StockMovement.Type.RETURN,
    } and quantity < 0:
        quantity = -quantity

    balance, _ = StockBalance.objects.select_for_update().get_or_create(
        tenant=warehouse.tenant,
        warehouse=warehouse,
        material=material,
        defaults={"quantity_on_hand": 0},
    )
    new_quantity = balance.quantity_on_hand + quantity
    if new_quantity < 0:
        raise ValidationError(
            f"Insufficient stock for {material}. On hand: {balance.quantity_on_hand}."
        )
    if quantity < 0 and new_quantity < balance.quantity_reserved:
        raise ValidationError(
            f"Insufficient available stock for {material}. "
            f"Available: {balance.available}. Reserved: {balance.quantity_reserved}."
        )
    balance.quantity_on_hand = new_quantity
    balance.last_movement_at = timezone.now()
    balance.save(
        update_fields=["quantity_on_hand", "last_movement_at", "updated_at"]
    )
    movement = StockMovement.objects.create(
        tenant=warehouse.tenant,
        warehouse=warehouse,
        material=material,
        movement_type=movement_type,
        quantity=quantity,
        unit_cost=unit_cost,
        reference=reference[:80],
        note=note,
        source_type=source_type[:60],
        source_id=str(source_id)[:80],
        created_by=actor,
    )
    record_event(
        actor=actor,
        tenant=warehouse.tenant,
        action=f"stock.{movement_type}",
        entity_type="material",
        entity_id=material.code,
        summary=f"{movement.get_movement_type_display()} {quantity} {material.unit}",
        after={
            "warehouse": warehouse.code,
            "quantity": str(quantity),
            "balance": str(new_quantity),
            "reference": reference,
        },
    )
    return movement


# ---------------------------------------------------------------------------
# End-user issue requests
# ---------------------------------------------------------------------------


@transaction.atomic
def create_issue_request(*, actor, material, quantity, requisition=None, note=""):
    if not can_request_issue(actor):
        raise ValidationError("Requestor stock-issue access is required.")
    profile = getattr(actor, "profile", None)
    if profile is None or profile.tenant_id is None:
        raise ValidationError("Your account is not assigned to a tenant.")
    quantity = Decimal(str(quantity))
    if quantity <= 0:
        raise ValidationError("Quantity must be greater than zero.")
    if material.tenant_id != profile.tenant_id:
        raise ValidationError("The material does not belong to this tenant.")
    if requisition is not None:
        if requisition.tenant_id != profile.tenant_id:
            raise ValidationError("The requisition does not belong to this tenant.")
        if requisition.requester_id != actor.id:
            raise ValidationError("You can only link your own requisition.")
    issue = IssueRequest.objects.create(
        tenant=profile.tenant,
        requester=actor,
        requisition=requisition,
        material=material,
        quantity=quantity,
        unit=material.unit,
        note=note,
    )
    create_task(
        tenant=profile.tenant,
        entity_type="issue_request",
        entity_id=issue.id,
        task_type="issue_request",
        title=f"Issue stock for {issue.reference}",
        role_name="stockroom",
        payload={"reference": issue.reference, "public_id": str(issue.public_id)},
    )
    record_event(
        actor=actor,
        tenant=profile.tenant,
        action="issue.requested",
        entity_type="issue_request",
        entity_id=issue.reference,
        summary=f"Requested issue of {quantity} {material.unit} {material.code}",
    )
    return issue


@transaction.atomic
def issue_requested_stock(*, actor, issue_request, warehouse):
    if not can_record_issue(actor):
        raise ValidationError("Stockroom issue access is required.")
    issue = IssueRequest.objects.select_for_update().get(pk=issue_request.pk)
    if issue.status != IssueRequest.Status.PENDING:
        raise ValidationError("This issue request is no longer pending.")
    if warehouse.tenant_id != issue.tenant_id or actor.profile.tenant_id != issue.tenant_id:
        raise ValidationError("The warehouse or issue is outside your workspace.")
    if not Warehouse.objects.select_for_update(no_key=True).filter(
        pk=warehouse.pk, tenant_id=issue.tenant_id, is_active=True,
    ).exists():
        raise ValidationError("Choose an active warehouse to issue stock.")
    if issue.requisition and issue.requisition.status not in {
        issue.requisition.Status.APPROVED, issue.requisition.Status.SOURCING,
        issue.requisition.Status.CONVERTED,
    }:
        raise ValidationError("The linked requisition must be approved before stock can be issued.")
    post_movement(
        actor=actor,
        warehouse=warehouse,
        material=issue.material,
        movement_type=StockMovement.Type.ISSUE,
        quantity=issue.quantity,
        reference=issue.reference,
        note=issue.note,
        source_type="issue_request",
        source_id=issue.id,
    )
    issue.status = IssueRequest.Status.ISSUED
    issue.warehouse = warehouse
    issue.issued_quantity = issue.quantity
    issue.issued_by = actor
    issue.issued_at = timezone.now()
    issue.save(
        update_fields=[
            "status",
            "warehouse",
            "issued_quantity",
            "issued_by",
            "issued_at",
            "updated_at",
        ]
    )
    complete_entity_tasks(
        tenant=issue.tenant,
        entity_type="issue_request",
        entity_id=issue.id,
        actor=actor,
    )
    create_task(
        tenant=issue.tenant,
        entity_type="issue_request",
        entity_id=issue.id,
        task_type="issue_acknowledgement",
        title=f"Acknowledge issued stock {issue.reference}",
        owner=issue.requester,
        payload={"reference": issue.reference, "public_id": str(issue.public_id)},
    )
    record_event(
        actor=actor,
        tenant=issue.tenant,
        action="issue.issued",
        entity_type="issue_request",
        entity_id=issue.reference,
        summary=f"Issued {issue.issued_quantity} {issue.unit} {issue.material.code}",
    )
    return issue


@transaction.atomic
def acknowledge_issue_request(*, actor, issue_request, note=""):
    if not can_acknowledge_issue(actor):
        raise ValidationError("Issue acknowledgement access is required.")
    issue = IssueRequest.objects.select_for_update().get(pk=issue_request.pk)
    if issue.requester_id != actor.id:
        raise ValidationError("Only the requester can acknowledge this issue.")
    if issue.status != IssueRequest.Status.ISSUED:
        raise ValidationError("This issue is not awaiting acknowledgement.")
    issue.status = IssueRequest.Status.ACKNOWLEDGED
    issue.acknowledged_at = timezone.now()
    issue.decision_note = note
    issue.save(
        update_fields=["status", "acknowledged_at", "decision_note", "updated_at"]
    )
    complete_entity_tasks(
        tenant=issue.tenant,
        entity_type="issue_request",
        entity_id=issue.id,
        actor=actor,
    )
    record_event(
        actor=actor,
        tenant=issue.tenant,
        action="issue.acknowledged",
        entity_type="issue_request",
        entity_id=issue.reference,
        summary=f"Acknowledged {issue.reference}",
        after={"note": note},
    )
    return issue


@transaction.atomic
def dispute_issue_request(*, actor, issue_request, note="", reason="", evidence=""):
    if reason and (reason not in IssueRequest.DisputeReason.values or not evidence.strip()):
        raise ValidationError("Choose a dispute reason and enter the evidence.")
    if not (note or reason):
        raise ValidationError("Describe the condition dispute.")
    if not can_acknowledge_issue(actor):
        raise ValidationError("Issue acknowledgement access is required.")
    issue = IssueRequest.objects.select_for_update().get(pk=issue_request.pk)
    if issue.requester_id != actor.id:
        raise ValidationError("Only the requester can dispute this issue.")
    if issue.status != IssueRequest.Status.ISSUED:
        raise ValidationError("This issue is not awaiting acknowledgement.")
    issue.status = IssueRequest.Status.DISPUTED
    issue.dispute_note = note
    issue.dispute_reason = reason
    issue.dispute_evidence = evidence
    issue.save(update_fields=["status", "dispute_note", "dispute_reason", "dispute_evidence", "updated_at"])
    complete_entity_tasks(
        tenant=issue.tenant,
        entity_type="issue_request",
        entity_id=issue.id,
        actor=actor,
    )
    create_task(
        tenant=issue.tenant,
        entity_type="issue_request",
        entity_id=issue.id,
        task_type="issue_dispute",
        title=f"Resolve issue dispute {issue.reference}",
        role_name="stockroom-lead",
        payload={"reference": issue.reference, "public_id": str(issue.public_id)},
    )
    record_event(
        actor=actor,
        tenant=issue.tenant,
        action="issue.disputed",
        entity_type="issue_request",
        entity_id=issue.reference,
        summary=f"Disputed condition of {issue.reference}",
        after={"note": note, "reason": reason, "evidence": evidence},
    )
    return issue


@transaction.atomic
def resolve_issue_request(*, actor, issue_request, note):
    if not note:
        raise ValidationError("Record the dispute resolution.")
    if not can_resolve_issue_dispute(actor):
        raise ValidationError("Stockroom Lead dispute resolution access is required.")
    issue = IssueRequest.objects.select_for_update().get(pk=issue_request.pk)
    if issue.status != IssueRequest.Status.DISPUTED:
        raise ValidationError("This issue is not disputed.")
    issue.status = IssueRequest.Status.RESOLVED
    issue.resolution_note = note
    issue.resolved_by = actor
    issue.resolved_at = timezone.now()
    issue.save(
        update_fields=[
            "status",
            "resolution_note",
            "resolved_by",
            "resolved_at",
            "updated_at",
        ]
    )
    complete_entity_tasks(
        tenant=issue.tenant,
        entity_type="issue_request",
        entity_id=issue.id,
        actor=actor,
    )
    record_event(
        actor=actor,
        tenant=issue.tenant,
        action="issue.resolved",
        entity_type="issue_request",
        entity_id=issue.reference,
        summary=f"Resolved dispute for {issue.reference}",
        after={"note": note},
    )
    return issue


@transaction.atomic
def request_missing_stock_review(*, actor, issue_request, note):
    if not can_resolve_issue_dispute(actor) or not note.strip():
        raise ValidationError("Stockroom Lead must enter a review reason.")
    issue = IssueRequest.objects.select_for_update().get(
        pk=issue_request.pk, tenant_id=actor.profile.tenant_id
    )
    if issue.status != IssueRequest.Status.DISPUTED or issue.dispute_reason != IssueRequest.DisputeReason.MISSING:
        raise ValidationError("Only open missing-quantity disputes can be referred.")
    if issue.replenishment_review_requested_at:
        raise ValidationError("This dispute was already referred.")
    issue.replenishment_review_requested_at = timezone.now()
    issue.save(update_fields=["replenishment_review_requested_at", "updated_at"])
    create_task(
        tenant=issue.tenant, entity_type="issue_request", entity_id=issue.pk,
        task_type="issue_replenishment_review", role_name="stockroom",
        title=f"Review missing stock for {issue.reference}", payload={"note": note},
    )
    record_event(
        actor=actor, tenant=issue.tenant, action="issue.replenishment_review_requested",
        entity_type="issue_request", entity_id=issue.reference,
        summary=f"Referred missing stock for {issue.reference}", after={"note": note},
    )
    return issue


@transaction.atomic
def update_minimum_stock(*, actor, balance, minimum_stock):
    if not has_role(actor, ROLE_STOCKROOM_LEAD):
        raise ValidationError("Stockroom Lead access is required.")
    balance = StockBalance.objects.select_for_update().get(
        pk=balance.pk, tenant_id=actor.profile.tenant_id
    )
    previous = balance.minimum_stock
    balance.minimum_stock = minimum_stock
    balance.save(update_fields=["minimum_stock", "updated_at"])
    record_event(
        actor=actor, tenant=balance.tenant, action="inventory.minimum_updated",
        entity_type="material", entity_id=balance.material.code,
        summary=f"Updated minimum stock for {balance.material.code}",
        before={"minimum_stock": str(previous)}, after={"minimum_stock": str(minimum_stock)},
    )
    return balance


# ---------------------------------------------------------------------------
# Replenishment requests (Stockroom -> Stockroom Lead -> Purchasing)
# ---------------------------------------------------------------------------


@transaction.atomic
def create_replenishment_request(*, actor, material, quantity, note=""):
    if not can_request_replenishment(actor):
        raise ValidationError("Stockroom replenishment access is required.")
    profile = getattr(actor, "profile", None)
    if profile is None or profile.tenant_id is None:
        raise ValidationError("Your account is not assigned to a tenant.")
    quantity = Decimal(str(quantity))
    if quantity <= 0:
        raise ValidationError("Quantity must be greater than zero.")
    if material.tenant_id != profile.tenant_id:
        raise ValidationError("The material does not belong to this tenant.")
    request = ReplenishmentRequest.objects.create(
        tenant=profile.tenant,
        material=material,
        quantity=quantity,
        note=note,
        requested_by=actor,
        status=ReplenishmentRequest.Status.PENDING,
    )
    create_task(
        tenant=profile.tenant,
        entity_type="replenishment_request",
        entity_id=request.id,
        task_type="replenishment_approval",
        title=f"Approve replenishment {request.reference}",
        role_name="stockroom-lead",
        payload={"reference": request.reference},
    )
    record_event(
        actor=actor,
        tenant=profile.tenant,
        action="replenishment.requested",
        entity_type="replenishment_request",
        entity_id=request.reference,
        summary=f"Requested replenishment of {quantity} {material.unit} {material.code}",
    )
    return request


@transaction.atomic
def decide_replenishment(*, actor, request, decision, note=""):
    if not can_approve_replenishment(actor):
        raise ValidationError("Stockroom Lead approval is required.")
    decision = str(decision or "").lower()
    if decision not in {
        "approve",
        "hold",
        "reject",
    }:
        raise ValidationError("Choose approve, hold, or reject.")
    if decision in {"hold", "reject"} and not note:
        raise ValidationError("A reason is required to hold or reject.")
    request = ReplenishmentRequest.objects.select_for_update().get(pk=request.pk)
    if request.status != ReplenishmentRequest.Status.PENDING:
        raise ValidationError("This replenishment request has already been decided.")
    request.decided_by = actor
    request.decided_at = timezone.now()
    request.decision_note = note
    if decision == "approve":
        from apps.requisitions.services import create_stockroom_urgency_request

        requisition = create_stockroom_urgency_request(
            actor=actor,
            material=request.material,
            quantity=request.quantity,
            note=note or request.note,
            urgent=True,
        )
        request.status = ReplenishmentRequest.Status.CONVERTED
        request.requisition = requisition
    elif decision == "hold":
        request.status = ReplenishmentRequest.Status.HELD
    else:
        request.status = ReplenishmentRequest.Status.REJECTED
    request.save(
        update_fields=[
            "status",
            "decided_by",
            "decided_at",
            "decision_note",
            "requisition",
            "updated_at",
        ]
    )
    complete_entity_tasks(
        tenant=request.tenant,
        entity_type="replenishment_request",
        entity_id=request.id,
        actor=actor,
    )
    if decision != "approve":
        create_task(
            tenant=request.tenant,
            entity_type="replenishment_request",
            entity_id=request.id,
            task_type="replenishment_correction",
            title=f"Review replenishment decision {request.reference}",
            owner=request.requested_by,
            payload={"reference": request.reference, "reason": note},
        )
    record_event(
        actor=actor,
        tenant=request.tenant,
        action=f"replenishment.{decision}",
        entity_type="replenishment_request",
        entity_id=request.reference,
        summary=f"Replenishment {request.reference}: {decision}",
        after={"decision": decision, "note": note},
    )
    return request


# ---------------------------------------------------------------------------
# Stock adjustments (SIC requests, Stockroom Lead approves)
# ---------------------------------------------------------------------------


@transaction.atomic
def create_stock_adjustment(
    *, actor, warehouse, material, quantity_delta, reason
):
    if not can_request_adjustment(actor):
        raise ValidationError("Stockroom adjustment access is required.")
    if not reason.strip():
        raise ValidationError("A reason is required for a stock adjustment.")
    if warehouse.tenant_id != material.tenant_id:
        raise ValidationError("Warehouse and material tenants do not match.")
    delta = Decimal(str(quantity_delta))
    if delta == 0:
        raise ValidationError("Adjustment quantity cannot be zero.")
    adjustment = StockAdjustment.objects.create(
        tenant=warehouse.tenant,
        warehouse=warehouse,
        material=material,
        quantity_delta=delta,
        reason=reason,
        requested_by=actor,
    )
    create_task(
        tenant=warehouse.tenant,
        entity_type="stock_adjustment",
        entity_id=adjustment.id,
        task_type="stock_adjustment_approval",
        title=f"Approve stock adjustment {adjustment.reference}",
        role_name="stockroom-lead",
        payload={"reference": adjustment.reference},
    )
    record_event(
        actor=actor,
        tenant=warehouse.tenant,
        action="stock_adjustment.requested",
        entity_type="stock_adjustment",
        entity_id=adjustment.reference,
        summary=f"Requested adjustment {delta} {material.unit} {material.code}",
    )
    return adjustment


@transaction.atomic
def decide_stock_adjustment(*, actor, adjustment, decision, note=""):
    if not can_approve_adjustment(actor):
        raise ValidationError("Stockroom Lead adjustment approval is required.")
    decision = str(decision or "").lower()
    if decision not in {"approve", "reject"}:
        raise ValidationError("Choose approve or reject.")
    if decision == "reject" and not note:
        raise ValidationError("A reason is required to reject an adjustment.")
    adjustment = StockAdjustment.objects.select_for_update().get(pk=adjustment.pk)
    if adjustment.status != StockAdjustment.Status.PENDING:
        raise ValidationError("This adjustment has already been decided.")
    adjustment.decided_by = actor
    adjustment.decided_at = timezone.now()
    adjustment.decision_note = note
    if decision == "approve":
        post_movement(
            actor=actor,
            warehouse=adjustment.warehouse,
            material=adjustment.material,
            movement_type=StockMovement.Type.ADJUSTMENT,
            quantity=adjustment.quantity_delta,
            reference=adjustment.reference,
            note=adjustment.reason,
            source_type="stock_adjustment",
            source_id=adjustment.id,
        )
        adjustment.status = StockAdjustment.Status.APPROVED
    else:
        adjustment.status = StockAdjustment.Status.REJECTED
    adjustment.save(
        update_fields=[
            "status",
            "decided_by",
            "decided_at",
            "decision_note",
            "updated_at",
        ]
    )
    complete_entity_tasks(
        tenant=adjustment.tenant,
        entity_type="stock_adjustment",
        entity_id=adjustment.id,
        actor=actor,
    )
    record_event(
        actor=actor,
        tenant=adjustment.tenant,
        action=f"stock_adjustment.{decision}",
        entity_type="stock_adjustment",
        entity_id=adjustment.reference,
        summary=f"Stock adjustment {adjustment.reference}: {decision}",
        after={"decision": decision, "note": note},
    )
    return adjustment
