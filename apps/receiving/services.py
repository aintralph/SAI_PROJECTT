"""Receiving: record a pending delivery, then inspect and post accepted stock."""

from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.audit.services import record_event
from apps.inventory.models import StockMovement
from apps.inventory.services import post_movement
from common.access import (
    can_acknowledge_delivery,
    can_inspect_delivery,
    can_record_delivery,
)

from .models import Delivery, DeliveryLine, Inspection, NonConformance

# Retained for imports/tests; authorization itself lives in common.access.
RECEIVING_ROLES = {"stockroom"}
INSPECTION_ROLES = {"stockroom-lead"}


def require_receiving(actor):
    if not can_record_delivery(actor):
        raise ValidationError("Stockroom delivery-recording access is required.")


def require_inspection(actor):
    if not can_inspect_delivery(actor):
        raise ValidationError("Stockroom Lead inspection access is required.")


def _decimal(value, label):
    try:
        number = Decimal(str(value or "0"))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValidationError(f"Enter a valid quantity for {label}.") from exc
    if number < 0:
        raise ValidationError(f"{label} cannot be negative.")
    return number


@transaction.atomic
def record_delivery(*, actor, purchase_order, warehouse, lines_data, notes=""):
    """SIC records the physical delivery. Stock is not available yet."""

    require_receiving(actor)
    po = purchase_order.__class__.objects.select_for_update().get(
        pk=purchase_order.pk
    )
    if po.status not in {
        po.Status.SENT,
        po.Status.CONFIRMED,
        po.Status.PARTIALLY_RECEIVED,
        po.Status.APPROVED,
    }:
        raise ValidationError("This purchase order is not ready for receiving.")
    if warehouse.tenant_id != po.tenant_id:
        raise ValidationError("The warehouse does not belong to this tenant.")

    delivery = Delivery.objects.create(
        tenant=po.tenant,
        purchase_order=po,
        supplier=po.supplier,
        site=po.site,
        warehouse=warehouse,
        status=Delivery.Status.PENDING_INSPECTION,
        received_at=timezone.now(),
        notes=notes,
        created_by=actor,
    )
    created = 0
    for po_line in po.lines.select_related("material").all():
        data = lines_data.get(po_line.id, {})
        received = _decimal(
            data.get("received"), f"PO line {po_line.line_no} received"
        )
        if received == 0:
            continue
        expected = max(po_line.quantity - po_line.received_quantity, Decimal("0"))
        DeliveryLine.objects.create(
            delivery=delivery,
            purchase_order_line=po_line,
            quantity_expected=expected,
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


@transaction.atomic
def inspect_delivery(*, actor, delivery, lines_data, notes=""):
    """Stockroom Lead accepts/rejects lines; accepted stock is posted here."""

    require_inspection(actor)
    delivery = Delivery.objects.select_for_update().get(pk=delivery.pk)
    if delivery.status != Delivery.Status.PENDING_INSPECTION:
        raise ValidationError("This delivery has already been inspected.")
    po = delivery.purchase_order
    any_accepted = False
    any_rejected = False
    inspected = 0
    for line in delivery.lines.select_related(
        "purchase_order_line__material"
    ).all():
        data = lines_data.get(line.id, {})
        accepted = _decimal(
            data.get("accepted", line.quantity_received),
            f"delivery line {line.id} accepted",
        )
        rejected = _decimal(
            data.get("rejected", line.quantity_received - accepted),
            f"delivery line {line.id} rejected",
        )
        if accepted + rejected > line.quantity_received:
            raise ValidationError(
                "Accepted plus rejected exceeds the received quantity."
            )
        if accepted == 0 and rejected == 0:
            continue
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
                reason=str(data.get("reason") or "Rejected at inspection"),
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
            notes=str(data.get("notes") or ""),
        )
        inspected += 1
    if inspected == 0:
        raise ValidationError("Enter accepted or rejected quantities.")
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

    po.refresh_from_db()
    remaining = any(
        line.received_quantity < line.quantity for line in po.lines.all()
    )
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
        raise ValidationError("This delivery is still awaiting Stockroom Lead inspection.")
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


@transaction.atomic
def receive_delivery(*, actor, purchase_order, warehouse, lines_data, notes=""):
    """Legacy convenience wrapper.

    This now intentionally requires two capabilities because recording and
    inspection are separated by role. Production code uses ``record_delivery``
    followed by Stockroom Lead ``inspect_delivery``.
    """

    if not can_record_delivery(actor) or not can_inspect_delivery(actor):
        raise ValidationError(
            "Recording and inspection require separate Stockroom and "
            "Stockroom Lead users."
        )
    delivery = record_delivery(
        actor=actor,
        purchase_order=purchase_order,
        warehouse=warehouse,
        lines_data=lines_data,
        notes=notes,
    )
    inspection_data = {}
    for line in delivery.lines.all():
        source = lines_data.get(line.purchase_order_line_id, {})
        accepted = _decimal(
            source.get("accepted", line.quantity_received),
            f"delivery line {line.id} accepted",
        )
        rejected = _decimal(
            source.get("rejected", Decimal("0")),
            f"delivery line {line.id} rejected",
        )
        if "rejected" not in source and "accepted" not in source:
            rejected = Decimal("0")
            accepted = line.quantity_received
        inspection_data[line.id] = {
            "accepted": accepted,
            "rejected": rejected,
            "reason": source.get("reason", ""),
            "notes": source.get("notes", ""),
        }
    return inspect_delivery(
        actor=actor, delivery=delivery, lines_data=inspection_data, notes=notes
    )
