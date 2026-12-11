"""Purchase order creation and the confirmed two-step approval chain."""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.audit.services import record_event
from apps.integrations.supplier_demo import EXPECTED_DELIVERY, REVISED_QUOTE, queue_supplier_demo
from apps.requisitions.services import lock_requisition_for_sourcing
from apps.workflow.services import complete_entity_tasks, create_task
from common.access import (
    can_approve_po as access_can_approve_po,
    can_manage_po,
    can_manage_sourcing,
    ROLE_PROCUREMENT,
)

from .models import POApproval, PurchaseOrder, PurchaseOrderLine

SITE_LEAD = "procurement-site-lead"
STRATEGIC_LEAD = "procurement-strategic-lead"


def _require_step_role(actor, po, role_name):
    if not access_can_approve_po(actor, po):
        label = "Procurement Site Lead" if role_name == SITE_LEAD else "Procurement Strategic Lead"
        raise ValidationError(f"{label} approval is required.")


def _require_po_management(actor):
    if not can_manage_po(actor):
        raise ValidationError("Procurement Specialist purchasing access is required.")


@transaction.atomic
def create_po_from_award(*, actor, award):
    if not can_manage_sourcing(actor):
        raise ValidationError("Procurement Specialist sourcing access is required.")
    if award.status != award.Status.AWARDED:
        raise ValidationError("Only an awarded RFQ can create a purchase order.")
    tenant_id = actor.profile.tenant_id
    if award.tenant_id != tenant_id or award.rfq.tenant_id != tenant_id:
        raise ValidationError("This award is outside your workspace.")
    requisition = lock_requisition_for_sourcing(award.rfq.requisition_id, tenant_id)
    if PurchaseOrder.objects.filter(
        requisition=requisition,
        status__in=[
            PurchaseOrder.Status.PENDING_SITE_LEAD,
            PurchaseOrder.Status.PENDING_STRATEGIC_LEAD,
            PurchaseOrder.Status.APPROVED,
            PurchaseOrder.Status.SENT,
            PurchaseOrder.Status.CONFIRMED,
            PurchaseOrder.Status.PARTIALLY_RECEIVED,
            PurchaseOrder.Status.RECEIVED,
            PurchaseOrder.Status.CLOSED,
        ],
    ).exists():
        raise ValidationError("An active purchase order already exists.")

    quotation = award.quotation
    quotation_lines = list(
        quotation.lines.select_related("requisition_line__material")
    )
    total = sum(
        (line.quantity * line.unit_price for line in quotation_lines),
        start=0,
    )
    po = PurchaseOrder.objects.create(
        tenant=requisition.tenant,
        requisition=requisition,
        award=award,
        supplier=quotation.supplier,
        site=getattr(getattr(requisition.requester, "profile", None), "site", None),
        currency=quotation.currency,
        subtotal=total,
        tax_total=0,
        total=total,
        payment_terms=quotation.supplier.payment_terms,
        notes=f"Created from {quotation.reference}",
        created_by=actor,
    )
    for index, quote_line in enumerate(quotation_lines, start=1):
        source = quote_line.requisition_line
        PurchaseOrderLine.objects.create(
            purchase_order=po,
            line_no=index,
            requisition_line=source,
            material=source.material,
            description=source.display_description,
            quantity=quote_line.quantity,
            unit=source.unit,
            unit_price=quote_line.unit_price,
            line_total=quote_line.quantity * quote_line.unit_price,
        )
    POApproval.objects.create(
        purchase_order=po, step=1, role_name=SITE_LEAD
    )
    POApproval.objects.create(
        purchase_order=po, step=2, role_name=STRATEGIC_LEAD
    )
    for returned_id in PurchaseOrder.objects.filter(
        requisition=requisition, status=PurchaseOrder.Status.RETURNED
    ).values_list("pk", flat=True):
        complete_entity_tasks(
            tenant=po.tenant, entity_type="purchase_order", entity_id=returned_id, actor=actor
        )
    requisition.status = requisition.Status.CONVERTED
    requisition.save(update_fields=["status", "updated_at"])
    create_task(
        tenant=po.tenant,
        entity_type="purchase_order",
        entity_id=po.id,
        task_type="po_approval",
        title=f"Approve PO {po.reference}",
        role_name=SITE_LEAD,
        payload={
            "reference": po.reference,
            "public_id": str(po.public_id),
            "step": 1,
        },
    )
    record_event(
        actor=actor,
        tenant=po.tenant,
        action="po.created",
        entity_type="purchase_order",
        entity_id=po.reference,
        summary=f"PO created from {quotation.reference}",
        after={
            "supplier_id": po.supplier_id,
            "total": str(po.total),
            "status": po.status,
        },
    )
    return po


@transaction.atomic
def approve_po(*, actor, purchase_order, note=""):
    po = PurchaseOrder.objects.select_for_update().get(pk=purchase_order.pk)
    if po.status == PurchaseOrder.Status.PENDING_SITE_LEAD:
        _require_step_role(actor, po, SITE_LEAD)
        step = po.approvals.get(step=1)
        step.status = POApproval.Status.APPROVED
        step.approver = actor
        step.note = note
        step.decided_at = timezone.now()
        step.save(
            update_fields=["status", "approver", "note", "decided_at"]
        )
        po.status = PurchaseOrder.Status.PENDING_STRATEGIC_LEAD
        po.save(update_fields=["status", "updated_at"])
        complete_entity_tasks(
            tenant=po.tenant,
            entity_type="purchase_order",
            entity_id=po.id,
            actor=actor,
        )
        create_task(
            tenant=po.tenant,
            entity_type="purchase_order",
            entity_id=po.id,
            task_type="po_approval",
            title=f"Approve PO {po.reference}",
            role_name=STRATEGIC_LEAD,
            payload={
                "reference": po.reference,
                "public_id": str(po.public_id),
                "step": 2,
            },
        )
        record_event(
            actor=actor,
            tenant=po.tenant,
            action="po.site_lead_approved",
            entity_type="purchase_order",
            entity_id=po.reference,
            summary=f"Site Lead approved {po.reference}",
            after={"status": po.status, "note": note},
        )
        return po
    if po.status == PurchaseOrder.Status.PENDING_STRATEGIC_LEAD:
        _require_step_role(actor, po, STRATEGIC_LEAD)
        step = po.approvals.get(step=2)
        step.status = POApproval.Status.APPROVED
        step.approver = actor
        step.note = note
        step.decided_at = timezone.now()
        step.save(
            update_fields=["status", "approver", "note", "decided_at"]
        )
        po.status = PurchaseOrder.Status.APPROVED
        po.approved_at = timezone.now()
        queue_supplier_demo(
            po.tenant, EXPECTED_DELIVERY, po, aggregate="purchase_order",
            data={"order": po.reference},
        )
        po.save(update_fields=["status", "approved_at", "updated_at"])
        complete_entity_tasks(
            tenant=po.tenant,
            entity_type="purchase_order",
            entity_id=po.id,
            actor=actor,
        )
        record_event(
            actor=actor,
            tenant=po.tenant,
            action="po.approved",
            entity_type="purchase_order",
            entity_id=po.reference,
            summary=f"Strategic Lead approved {po.reference}",
            after={"status": po.status, "note": note},
        )
        return po
    raise ValidationError("This purchase order is not awaiting approval.")


@transaction.atomic
def reject_po(*, actor, purchase_order, note):
    if not note:
        raise ValidationError("A rejection reason is required.")
    po = PurchaseOrder.objects.select_for_update().get(pk=purchase_order.pk)
    if po.status == PurchaseOrder.Status.PENDING_SITE_LEAD:
        _require_step_role(actor, po, SITE_LEAD)
        step = po.approvals.get(step=1)
    elif po.status == PurchaseOrder.Status.PENDING_STRATEGIC_LEAD:
        _require_step_role(actor, po, STRATEGIC_LEAD)
        step = po.approvals.get(step=2)
    else:
        raise ValidationError("This purchase order is not awaiting approval.")
    step.status = POApproval.Status.REJECTED
    step.approver = actor
    step.note = note
    step.decided_at = timezone.now()
    step.save(update_fields=["status", "approver", "note", "decided_at"])
    po.status = PurchaseOrder.Status.REJECTED
    po.save(update_fields=["status", "updated_at"])
    complete_entity_tasks(
        tenant=po.tenant,
        entity_type="purchase_order",
        entity_id=po.id,
        actor=actor,
    )
    record_event(
        actor=actor,
        tenant=po.tenant,
        action="po.rejected",
        entity_type="purchase_order",
        entity_id=po.reference,
        summary=f"Rejected {po.reference}",
        after={"status": po.status, "reason": note},
    )
    return po


@transaction.atomic
def return_po(*, actor, purchase_order, note):
    if not note.strip():
        raise ValidationError("A return reason is required.")
    po = PurchaseOrder.objects.select_for_update().get(pk=purchase_order.pk)
    if not access_can_approve_po(actor, po):
        raise ValidationError("This purchase order is outside your current review authority.")
    step_number = 1 if po.status == PurchaseOrder.Status.PENDING_SITE_LEAD else 2
    step = po.approvals.get(step=step_number)
    step.status = POApproval.Status.RETURNED
    step.approver = actor
    step.note = note
    step.decided_at = timezone.now()
    step.save(update_fields=["status", "approver", "note", "decided_at"])
    po.status = PurchaseOrder.Status.RETURNED
    po.save(update_fields=["status", "updated_at"])
    requisition = po.requisition
    requisition.status = requisition.Status.APPROVED
    requisition.save(update_fields=["status", "updated_at"])
    complete_entity_tasks(
        tenant=po.tenant, entity_type="purchase_order", entity_id=po.pk, actor=actor
    )
    create_task(
        tenant=po.tenant,
        entity_type="purchase_order",
        entity_id=po.pk,
        task_type="po_revision",
        role_name=ROLE_PROCUREMENT,
        title=f"Revise supplier quotation for {po.reference}",
    )
    record_event(
        actor=actor,
        tenant=po.tenant,
        action="po.returned",
        entity_type="purchase_order",
        entity_id=po.reference,
        summary=f"Returned {po.reference} for revision",
        after={"step": step_number, "reason": note},
    )
    queue_supplier_demo(
        po.tenant, REVISED_QUOTE, po, aggregate="purchase_order",
        data={"order": po.reference, "return_reason": note},
    )
    return po


@transaction.atomic
def acknowledge_po(*, actor, purchase_order, note=""):
    _require_po_management(actor)
    po = PurchaseOrder.objects.select_for_update().get(pk=purchase_order.pk)
    if po.status != PurchaseOrder.Status.SENT:
        raise ValidationError("Only a sent purchase order can be acknowledged.")
    po.status = PurchaseOrder.Status.CONFIRMED
    po.supplier_acknowledged_at = timezone.now()
    po.save(
        update_fields=["status", "supplier_acknowledged_at", "updated_at"]
    )
    record_event(
        actor=actor,
        tenant=po.tenant,
        action="po.supplier_acknowledged",
        entity_type="purchase_order",
        entity_id=po.reference,
        summary=f"Supplier acknowledged {po.reference}",
        after={"status": po.status, "note": note},
    )
    return po


@transaction.atomic
def send_po(*, actor, purchase_order):
    _require_po_management(actor)
    po = PurchaseOrder.objects.select_for_update().get(pk=purchase_order.pk)
    if po.status != PurchaseOrder.Status.APPROVED:
        raise ValidationError("Only an approved purchase order can be sent.")
    po.status = PurchaseOrder.Status.SENT
    po.sent_at = timezone.now()
    po.save(update_fields=["status", "sent_at", "updated_at"])
    record_event(
        actor=actor,
        tenant=po.tenant,
        action="po.sent",
        entity_type="purchase_order",
        entity_id=po.reference,
        summary=f"Sent {po.reference} to supplier",
        after={"status": po.status},
    )
    return po
