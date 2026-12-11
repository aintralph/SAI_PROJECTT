"""Receiving: record a pending delivery, then inspect and post accepted stock."""

from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.audit.services import record_event
from apps.integrations.supplier_demo import INVOICE_DRAFT, queue_supplier_demo
from apps.inventory.models import StockMovement
from apps.inventory.services import post_movement
from apps.purchasing.models import PurchaseOrder
from common.access import (
    can_acknowledge_delivery,
    can_inspect_delivery,
    can_record_delivery,
)
from common.templatetags.formatting import clean_number

from .models import Delivery, DeliveryLine, Inspection, NonConformance, uses_piece_counts

# Retained for imports/tests; authorization itself lives in common.access.
RECEIVING_ROLES = {"stockroom"}
INSPECTION_ROLES = {"stockroom"}
RECORDABLE_PO_STATUSES = (*PurchaseOrder.RECEIVING_STATUSES, PurchaseOrder.Status.APPROVED)
QUANTITY_PRECISION = Decimal("0.0001")
MAX_QUANTITY = Decimal("99999999999999.9999")


def require_receiving(actor):
    if not can_record_delivery(actor):
        raise ValidationError("Stockroom delivery-recording access is required.")


def require_inspection(actor):
    if not can_inspect_delivery(actor):
        raise ValidationError("Stockroom inspection access is required.")


def _decimal(value, label):
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValidationError(f"Enter a valid quantity for {label}.") from exc
    if not number.is_finite():
        raise ValidationError(f"Enter a valid quantity for {label}.")
    if number < 0:
        raise ValidationError(f"{label} cannot be negative.")
    if number > MAX_QUANTITY:
        raise ValidationError(f"{label} exceeds the maximum supported quantity.")
    if number != number.quantize(QUANTITY_PRECISION):
        raise ValidationError(f"Use at most four decimal places for {label}.")
    return number


def remaining_po_quantity(po_line):
    return max(po_line.quantity - po_line.received_quantity, Decimal("0"))


def _validate_receiving_warehouse(warehouse, po):
    if warehouse.tenant_id != po.tenant_id or warehouse.site_id != po.site_id or not warehouse.is_active:
        raise ValidationError("Choose an active warehouse at the purchase order site.")


@transaction.atomic
def record_delivery(*, actor, purchase_order, warehouse, lines_data, notes="", evidence_reference=""):
    """SIC records the physical delivery. Stock is not available yet."""

    require_receiving(actor)
    if purchase_order.tenant_id != actor.profile.tenant_id:
        raise ValidationError("This purchase order is outside your workspace.")
    po = PurchaseOrder.objects.select_for_update().get(
        pk=purchase_order.pk, tenant_id=actor.profile.tenant_id
    )
    if po.status not in RECORDABLE_PO_STATUSES:
        raise ValidationError("This purchase order is not ready for receiving.")
    _validate_receiving_warehouse(warehouse, po)

    delivery = Delivery.objects.create(
        tenant=po.tenant,
        purchase_order=po,
        supplier=po.supplier,
        site=po.site,
        warehouse=warehouse,
        status=Delivery.Status.PENDING_INSPECTION,
        received_at=timezone.now(),
        notes=notes,
        evidence_reference=evidence_reference,
        created_by=actor,
    )
    created = 0
    for po_line in po.lines.select_related("material").all():
        data = lines_data.get(po_line.id, {})
        received = _decimal(
            data.get("received") or "0", f"PO line {po_line.line_no} received quantity"
        )
        if received == 0:
            continue
        if uses_piece_counts(po_line.unit) and received != received.to_integral_value():
            raise ValidationError(f"Use whole numbers for PO line {po_line.line_no} piece quantities.")
        DeliveryLine.objects.create(
            delivery=delivery,
            purchase_order_line=po_line,
            quantity_expected=remaining_po_quantity(po_line),
            quantity_received=received,
            quantity_accepted=0,
            quantity_rejected=0,
            notes=str(data.get("notes") or "")[:255],
        )
        created += 1
    if created == 0:
        raise ValidationError("Enter a received quantity for at least one line.")
    record_event(
        actor=actor,
        tenant=po.tenant,
        action="delivery.recorded",
        entity_type="delivery",
        entity_id=delivery.reference,
        summary=f"Recorded delivery for {po.reference} pending inspection",
        after={"status": delivery.status, "warehouse": warehouse.code},
    )
    return delivery


def inspection_quantities(line, data):
    if not line.quantity_received.is_finite() or line.quantity_received <= 0:
        raise ValidationError("This delivery line needs a positive received quantity before it can be inspected.")
    if any(data.get(field) is None or not str(data[field]).strip() for field in ("accepted", "rejected")):
        raise ValidationError("Enter both accepted and rejected quantities. Use 0 when none apply.")
    accepted = _decimal(data["accepted"], "accepted quantity")
    rejected = _decimal(data["rejected"], "rejected quantity")
    if accepted + rejected > line.quantity_received:
        raise ValidationError("Accepted plus rejected exceeds the received quantity.")
    if line.whole_inspection_units and any(
        value != value.to_integral_value() for value in (accepted, rejected)
    ):
        raise ValidationError("Use whole numbers for accepted and rejected piece quantities.")
    return accepted, rejected


@transaction.atomic
def inspect_delivery(*, actor, delivery, lines_data, notes=""):
    """Stockroom accepts/rejects lines; accepted stock is posted here."""

    require_inspection(actor)
    if delivery.tenant_id != actor.profile.tenant_id:
        raise ValidationError("This delivery is outside your workspace.")
    # Receipts for the same PO must check and update the outstanding quantity in order.
    po = PurchaseOrder.objects.select_for_update().get(
        pk=delivery.purchase_order_id, tenant_id=delivery.tenant_id
    )
    delivery = Delivery.objects.select_for_update().get(
        pk=delivery.pk, purchase_order=po, tenant_id=po.tenant_id
    )
    if delivery.status != Delivery.Status.PENDING_INSPECTION:
        raise ValidationError("This delivery has already been inspected.")
    if po.status not in (*RECORDABLE_PO_STATUSES, po.Status.RECEIVED):
        raise ValidationError("This purchase order is not available for inspection.")
    _validate_receiving_warehouse(delivery.warehouse, po)

    po_lines = {
        line.pk: line
        for line in po.lines.select_for_update(of=("self",)).select_related("material")
    }
    inspections = []
    errors = {}
    for line in delivery.lines.all():
        po_line = po_lines.get(line.purchase_order_line_id)
        if po_line is None:
            raise ValidationError("A delivery line does not belong to this purchase order.")
        line.purchase_order_line = po_line
        data = lines_data.get(line.id, {})
        reason = str(data.get("reason") or "").strip()
        try:
            accepted, rejected = inspection_quantities(line, data)
            if accepted + rejected != line.quantity_received:
                raise ValidationError("Accepted plus rejected must equal the received quantity.")
            remaining = remaining_po_quantity(po_line)
            if accepted > remaining:
                raise ValidationError(
                    f"You can accept at most {clean_number(remaining)} {po_line.unit} remaining on the purchase order."
                )
            if accepted and (po_line.material_id is None or po_line.material.tenant_id != po.tenant_id):
                raise ValidationError("This purchase order line needs a catalog material from this workspace before stock can be posted.")
            if rejected and not reason:
                raise ValidationError("Enter a rejection reason for the rejected quantity.")
        except ValidationError as exc:
            errors[str(line.pk)] = exc.messages
        else:
            inspections.append((line, accepted, rejected, reason, str(data.get("notes") or "").strip()))
    if errors:
        raise ValidationError(errors)
    if not inspections:
        raise ValidationError("There are no received lines to inspect.")

    any_accepted = False
    any_rejected = False
    for line, accepted, rejected, reason, line_notes in inspections:
        line.quantity_accepted = accepted
        line.quantity_rejected = rejected
        line.save(
            update_fields=[
                "quantity_accepted",
                "quantity_rejected",
            ]
        )
        po_line = line.purchase_order_line
        if accepted:
            any_accepted = True
            post_movement(
                actor=actor,
                warehouse=delivery.warehouse,
                material=po_line.material,
                movement_type=StockMovement.Type.RECEIPT,
                quantity=accepted,
                unit_cost=po_line.unit_price,
                reference=delivery.reference,
                note=f"Receipt for {po.reference}",
                source_type="delivery",
                source_id=delivery.id,
            )
            po_line.received_quantity = po_line.received_quantity + accepted
            po_line.save(update_fields=["received_quantity"])
        if rejected:
            any_rejected = True
            NonConformance.objects.create(
                tenant=delivery.tenant,
                delivery_line=line,
                reason=reason,
                created_by=actor,
            )
        result = (
            Inspection.Result.ACCEPTED
            if rejected == 0
            else (
                Inspection.Result.REJECTED
                if accepted == 0
                else Inspection.Result.PARTIALLY_ACCEPTED
            )
        )
        Inspection.objects.create(
            delivery_line=line,
            inspector=actor,
            result=result,
            notes=line_notes if rejected else "",
        )
    delivery.status = (
        Delivery.Status.PARTIALLY_ACCEPTED
        if any_accepted and any_rejected
        else (Delivery.Status.REJECTED if any_rejected else Delivery.Status.ACCEPTED)
    )
    delivery.inspected_at = timezone.now()
    if notes:
        delivery.notes = f"{delivery.notes}\n{notes}".strip()
    delivery.save(
        update_fields=["status", "inspected_at", "notes", "updated_at"]
    )

    if any_accepted:
        queue_supplier_demo(
            delivery.tenant, INVOICE_DRAFT, delivery, aggregate="delivery",
            data={"order": po.reference, "receipt": delivery.reference},
        )
    if any_accepted:
        remaining = any(remaining_po_quantity(line) > 0 for line in po_lines.values())
        po.status = po.Status.PARTIALLY_RECEIVED if remaining else po.Status.RECEIVED
        po.save(update_fields=["status", "updated_at"])
    record_event(
        actor=actor,
        tenant=po.tenant,
        action="delivery.inspected",
        entity_type="delivery",
        entity_id=delivery.reference,
        summary=f"Inspected delivery for {po.reference}",
        after={
            "status": delivery.status,
            "po_status": po.status,
            "warehouse": delivery.warehouse.code,
        },
    )
    return delivery


@transaction.atomic
def acknowledge_delivery_end_user(*, actor, delivery, decision, note=""):
    """Requester accepts the inspected delivery or raises a condition dispute."""

    if not can_acknowledge_delivery(actor, delivery):
        raise ValidationError("Only the requisition owner can acknowledge this delivery.")
    delivery = Delivery.objects.select_for_update().get(pk=delivery.pk)
    if delivery.status == Delivery.Status.PENDING_INSPECTION:
        raise ValidationError("This delivery is still awaiting Stockroom inspection.")
    if decision not in {
        Delivery.EndUserStatus.ACCEPTED,
        Delivery.EndUserStatus.DISPUTED,
    }:
        raise ValidationError("Choose whether to accept or dispute the delivery.")
    if decision == Delivery.EndUserStatus.DISPUTED and not note.strip():
        raise ValidationError("A reason is required when disputing a delivery.")
    if delivery.end_user_status == decision:
        raise ValidationError("This delivery has already been recorded with that decision.")

    delivery.end_user_status = decision
    delivery.end_user_checked_by = actor
    delivery.end_user_checked_at = timezone.now()
    delivery.end_user_notes = note.strip()
    delivery.save(
        update_fields=[
            "end_user_status",
            "end_user_checked_by",
            "end_user_checked_at",
            "end_user_notes",
            "updated_at",
        ]
    )
    if decision == Delivery.EndUserStatus.DISPUTED:
        reason = f"End-user dispute: {note.strip()}"
        for line in delivery.lines.all():
            NonConformance.objects.create(
                tenant=delivery.tenant,
                delivery_line=line,
                reason=reason,
                created_by=actor,
            )
    record_event(
        actor=actor,
        tenant=delivery.tenant,
        action=f"delivery.end_user_{decision}",
        entity_type="delivery",
        entity_id=delivery.reference,
        summary=f"End user recorded {decision} for {delivery.reference}",
        after={"decision": decision, "note": note},
    )
    return delivery


def receive_delivery(*, actor, purchase_order, warehouse, lines_data, notes=""):
    """Require an explicit inspection after the delivery has been recorded."""
    raise ValidationError("Record the delivery and complete inspection as separate steps.")
