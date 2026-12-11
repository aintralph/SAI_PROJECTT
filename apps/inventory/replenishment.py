"""Stockroom Lead replenishment proposals and Requestor draft handoff."""

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.validators import DecimalValidator
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from apps.audit.services import record_event
from apps.purchasing.models import PurchaseOrder, PurchaseOrderLine
from apps.requisitions.models import Requisition, RequisitionLine
from apps.workflow.models import WorkflowTask
from apps.workflow.services import complete_entity_tasks, create_task
from common.access import can_create_requisition, has_role
from common.permissions import ROLE_REQUESTOR, ROLE_STOCKROOM, ROLE_STOCKROOM_LEAD

from .models import ReplenishmentRequest, StockBalance
from .replenishment_estimates import quantity_estimate

PROPOSAL_ENTITY = "replenishment_proposal"
DRAFT_TASK = "replenishment_pr_draft"
INACTIVE_PR_STATUSES = (Requisition.Status.REJECTED, Requisition.Status.CANCELLED)
OPEN_REQUEST_STATUSES = (
    ReplenishmentRequest.Status.PENDING,
    ReplenishmentRequest.Status.HELD,
    ReplenishmentRequest.Status.APPROVED,
    ReplenishmentRequest.Status.DRAFT_READY,
)
BALANCE_RELATIONS = ("warehouse__site", "material")


def candidate_balances(tenant_id):
    return StockBalance.objects.filter(
        tenant_id=tenant_id,
        warehouse__tenant_id=tenant_id,
        warehouse__is_active=True,
        warehouse__site__tenant_id=tenant_id,
        warehouse__site__is_active=True,
        material__tenant_id=tenant_id,
        material__is_active=True,
        material__is_non_standard=False,
    ).select_related(*BALANCE_RELATIONS).order_by("material__name", "warehouse__name", "pk")


def eligible_requestors(tenant_id, site_id):
    users = get_user_model().objects.filter(
        is_active=True,
        profile__tenant_id=tenant_id,
        profile__site_id=site_id,
        groups__name=ROLE_REQUESTOR,
    ).select_related("profile__tenant").order_by("username")
    return get_user_model().objects.filter(
        pk__in=[user.pk for user in users if can_create_requisition(user)]
    ).order_by("username")


def _decimal(value, label, *, minimum):
    if not isinstance(value, Decimal) or not value.is_finite() or value < minimum:
        raise ValidationError(f"Enter a valid {label}.")
    DecimalValidator(18, 4)(value)
    return value


def _check_duplicate_coverage(balance, *, proposal=None):
    requests = ReplenishmentRequest.objects.filter(
        tenant_id=balance.tenant_id,
        material_id=balance.material_id,
        status__in=OPEN_REQUEST_STATUSES,
    ).filter(Q(stock_balance=balance) | Q(stock_balance__isnull=True))
    if proposal is not None:
        requests = requests.exclude(pk=proposal.pk)
    if requests.exists():
        raise ValidationError("This material and location already have an open replenishment proposal or request.")

    active_lines = RequisitionLine.objects.filter(
        requisition__tenant_id=balance.tenant_id,
        material_id=balance.material_id,
    ).filter(
        Q(requisition__replenishment_requests__stock_balance__isnull=True)
        | Q(requisition__replenishment_requests__stock_balance=balance)
    ).exclude(requisition__status__in=[Requisition.Status.CONVERTED, *INACTIVE_PR_STATUSES]).exists()
    if active_lines:
        raise ValidationError("An open PR may already cover this material. Review existing coverage first.")

    po_lines = PurchaseOrderLine.objects.filter(
        purchase_order__tenant_id=balance.tenant_id,
        material_id=balance.material_id,
        received_quantity__lt=F("quantity"),
    ).exclude(purchase_order__status__in=[
        PurchaseOrder.Status.REJECTED,
        PurchaseOrder.Status.CANCELLED,
        PurchaseOrder.Status.RETURNED,
        PurchaseOrder.Status.CLOSED,
        PurchaseOrder.Status.RECEIVED,
    ])
    if po_lines.filter(
        Q(purchase_order__site_id=balance.warehouse.site_id)
        | Q(purchase_order__site_id__isnull=True)
    ).exists():
        raise ValidationError("An open PO may already cover this material. Review existing coverage first.")


def _event(proposal, actor, action, summary, **details):
    record_event(
        actor=actor,
        tenant=proposal.tenant,
        action=f"replenishment_proposal.{action}",
        entity_type=PROPOSAL_ENTITY,
        entity_id=proposal.public_id,
        summary=summary,
        after=details,
    )


def _lock_proposal(proposal, actor):
    row = ReplenishmentRequest.objects.select_for_update().filter(
        pk=proposal.pk,
        tenant_id=actor.profile.tenant_id,
        is_lead_proposal=True,
    ).first()
    if row is None:
        raise ValidationError("This proposal is outside your workspace.")
    return row


def _balance(proposal, *, lock=False):
    queryset = StockBalance.objects.select_related(*BALANCE_RELATIONS)
    if lock:
        queryset = queryset.select_for_update(of=("self",))
    balance = queryset.filter(
        pk=proposal.stock_balance_id,
        tenant_id=proposal.tenant_id,
        warehouse__tenant_id=proposal.tenant_id,
        material_id=proposal.material_id,
        material__tenant_id=proposal.tenant_id,
        warehouse__site_id=proposal.assignment_context.get("site_id"),
        warehouse__site__tenant_id=proposal.tenant_id,
        warehouse__site__is_active=True,
        warehouse__is_active=True,
        material__is_active=True,
        material__is_non_standard=False,
    ).first()
    if balance is None:
        raise ValidationError("The proposal location or material changed. Review the proposal with Stockroom.")
    return balance


def _require_requestor(proposal, actor):
    if (
        actor.pk != proposal.assigned_requestor_id
        or not can_create_requisition(actor)
        or actor.profile.tenant_id != proposal.tenant_id
        or actor.profile.site_id != proposal.assignment_context.get("site_id")
    ):
        raise ValidationError("Only the assigned Requestor at the proposal site can prepare or submit its PR.")


def _require_stockroom(proposal, actor):
    if (
        not has_role(actor, ROLE_STOCKROOM)
        or actor.profile.tenant_id != proposal.tenant_id
        or actor.profile.site_id != proposal.assignment_context.get("site_id")
    ):
        raise ValidationError("Only Stockroom staff at the proposal site can verify this count.")


def _verified_count(proposal):
    verification = proposal.site_verification
    return verification.get("verified_count") or verification.get("observed_count")


def _require_current_count(proposal, balance):
    if proposal.needs_verification:
        raise ValidationError("Stockroom must verify the physical count before a draft can be prepared.")
    if _verified_count(proposal) is None or Decimal(_verified_count(proposal)) != balance.quantity_on_hand:
        proposal.site_verification = {**proposal.site_verification, "required": True}
        proposal.save(update_fields=["site_verification", "updated_at"])
        raise ValidationError("The recorded stock changed. Stockroom must verify a fresh physical count.")


@transaction.atomic
def create_proposal(
    *,
    actor,
    balance,
    requestor,
    quantity,
    needed_by,
    reason,
    is_urgent,
    observed_count,
):
    if not has_role(actor, ROLE_STOCKROOM_LEAD):
        raise ValidationError("Only a Stockroom Lead can create a replenishment proposal.")
    tenant_id = actor.profile.tenant_id
    _decimal(quantity, "proposed quantity", minimum=Decimal("0.0001"))
    _decimal(observed_count, "physical count", minimum=Decimal("0"))
    reason = reason.strip()
    if not reason or len(reason) > 2000:
        raise ValidationError("Enter a proposal reason of up to 2,000 characters.")
    if not needed_by or needed_by < timezone.localdate():
        raise ValidationError("Enter a current or future need date.")

    balances = candidate_balances(tenant_id)
    balance = balances.select_for_update(of=("self",)).filter(pk=balance.pk).first()
    if balance is None:
        raise ValidationError("Select a location at or below its configured minimum.")
    site_id = balance.warehouse.site_id
    if not eligible_requestors(tenant_id, site_id).filter(pk=requestor.pk).exists():
        raise ValidationError("Select an active Requestor from the same tenant and warehouse site.")
    _check_duplicate_coverage(balance)

    now = timezone.now()
    needs_verification = observed_count != balance.quantity_on_hand
    estimate = quantity_estimate(balance, observed_count, now=now)
    proposal = ReplenishmentRequest.objects.create(
        tenant_id=tenant_id,
        material_id=balance.material_id,
        stock_balance=balance,
        requested_by=actor,
        assigned_by=actor,
        assigned_requestor=requestor,
        assigned_at=now,
        assignment_context={"site_id": site_id},
        quantity=quantity,
        needed_by=needed_by,
        note=reason,
        is_urgent=is_urgent,
        is_lead_proposal=True,
        status=ReplenishmentRequest.Status.DRAFT_READY,
        stock_snapshot={
            "recorded_on_hand": str(balance.quantity_on_hand),
            "estimate": estimate,
            "final_quantity": str(quantity),
            "quantity_entered_by": actor.pk,
            "quantity_entered_at": now.isoformat(),
        },
        site_verification={"required": needs_verification, "observed_count": str(observed_count)},
    )
    create_task(
        tenant=proposal.tenant,
        entity_type=PROPOSAL_ENTITY,
        entity_id=proposal.pk,
        task_type=DRAFT_TASK,
        title=f"Review replenishment proposal {proposal.reference}",
        role_name=ROLE_REQUESTOR,
        owner=requestor,
        priority=WorkflowTask.Priority.URGENT if is_urgent else WorkflowTask.Priority.NORMAL,
    )
    _event(
        proposal,
        actor,
        "created",
        f"Proposed replenishment {proposal.reference}",
        material_id=balance.material_id,
        warehouse_id=balance.warehouse_id,
        site_id=site_id,
        configured_minimum=str(balance.minimum_stock),
        available=str(balance.available),
        suggested_quantity=estimate["suggested_quantity"],
        estimate_calculated_at=estimate["calculated_at"],
        final_quantity=str(quantity),
        final_quantity_entered_at=now.isoformat(),
        requestor_id=requestor.pk,
        observed_count=str(observed_count),
        recorded_on_hand=str(balance.quantity_on_hand),
        needs_verification=proposal.needs_verification,
        estimate=estimate,
    )
    return proposal


@transaction.atomic
def verify_count(*, actor, proposal, observed_count, evidence):
    if not has_role(actor, ROLE_STOCKROOM):
        raise ValidationError("Stockroom verification access is required.")
    proposal = _lock_proposal(proposal, actor)
    _require_stockroom(proposal, actor)
    if not proposal.needs_verification or proposal.requisition_id:
        raise ValidationError("This proposal is not awaiting count verification.")
    _decimal(observed_count, "physical count", minimum=Decimal("0"))
    evidence = evidence.strip()
    if not evidence or len(evidence) > 255:
        raise ValidationError("Enter a source evidence reference of up to 255 characters.")
    balance = _balance(proposal, lock=True)
    matches = observed_count == balance.quantity_on_hand
    estimate = None
    if matches:
        now = timezone.now()
        estimate = quantity_estimate(balance, observed_count, now=now)
        proposal.site_verification = {
            **proposal.site_verification,
            "required": False,
            "verified_count": str(observed_count),
            "evidence": evidence,
            "verified_by": actor.pk,
            "verified_at": now.isoformat(),
        }
        proposal.stock_snapshot = {**proposal.stock_snapshot, "estimate": estimate}
        proposal.save(update_fields=["site_verification", "stock_snapshot", "updated_at"])
    _event(
        proposal,
        actor,
        "count_checked",
        f"Checked physical count for {proposal.reference}",
        observed_count=str(observed_count),
        recorded_on_hand=str(balance.quantity_on_hand),
        evidence=evidence,
        matched=matches,
        site_id=proposal.assignment_context.get("site_id"),
        estimate=estimate,
        final_quantity=str(proposal.quantity),
    )
    return matches


@transaction.atomic
def update_proposed_quantity(*, actor, proposal, quantity):
    if not has_role(actor, ROLE_STOCKROOM_LEAD):
        raise ValidationError("Only the proposing Stockroom Lead can edit the quantity.")
    proposal = _lock_proposal(proposal, actor)
    if proposal.requested_by_id != actor.pk or proposal.requisition_id:
        raise ValidationError("Only the proposing Lead can edit the quantity before PR drafting.")
    _balance(proposal)
    _decimal(quantity, "proposed quantity", minimum=Decimal("0.0001"))
    previous = proposal.quantity
    now = timezone.now()
    proposal.quantity = quantity
    proposal.stock_snapshot = {
        **proposal.stock_snapshot,
        "final_quantity": str(quantity),
        "quantity_entered_by": actor.pk,
        "quantity_entered_at": now.isoformat(),
    }
    proposal.save(update_fields=["quantity", "stock_snapshot", "updated_at"])
    _event(
        proposal,
        actor,
        "quantity_updated",
        f"Updated proposed quantity for {proposal.reference}",
        previous_quantity=str(previous),
        final_quantity=str(quantity),
        final_quantity_entered_at=now.isoformat(),
        estimate=proposal.stock_snapshot.get("estimate"),
    )
    return proposal


def prepare_draft(*, actor, proposal):
    if not can_create_requisition(actor):
        raise ValidationError("Requestor access is required to prepare a PR draft.")
    proposal = _lock_proposal(proposal, actor)
    _require_requestor(proposal, actor)
    if proposal.requisition_id:
        return proposal.requisition
    balance = _balance(proposal)
    _require_current_count(proposal, balance)

    with transaction.atomic():
        proposal = _lock_proposal(proposal, actor)
        _require_requestor(proposal, actor)
        balance = _balance(proposal, lock=True)
        _require_current_count(proposal, balance)
        _check_duplicate_coverage(balance, proposal=proposal)
        if proposal.needed_by < timezone.localdate():
            raise ValidationError("The need date has passed. Ask the Lead to review this proposal.")

        requisition = Requisition.objects.create(
            tenant=proposal.tenant,
            requester=actor,
            justification=proposal.note,
            needed_by=proposal.needed_by,
            is_urgent=proposal.is_urgent,
            urgency_source=Requisition.UrgencySource.STOCKROOM_LEAD if proposal.is_urgent else "",
        )
        RequisitionLine.objects.create(
            requisition=requisition,
            line_no=1,
            material=balance.material,
            description=balance.material.name,
            quantity=proposal.quantity,
            unit=balance.material.unit,
        )
        proposal.requisition = requisition
        proposal.status = ReplenishmentRequest.Status.CONVERTED
        proposal.save(update_fields=["requisition", "status", "updated_at"])
        complete_entity_tasks(
            tenant=proposal.tenant,
            entity_type=PROPOSAL_ENTITY,
            entity_id=proposal.pk,
            actor=actor,
        )
        _event(
            proposal,
            actor,
            "draft_prepared",
            f"Prepared PR draft {requisition.reference}",
            requisition=requisition.reference,
        )
        return requisition


def validate_proposal_submission(requisition, actor):
    proposal = ReplenishmentRequest.objects.filter(
        requisition=requisition,
        is_lead_proposal=True,
    ).first()
    if proposal:
        _require_requestor(proposal, actor)
        _require_current_count(proposal, _balance(proposal))
