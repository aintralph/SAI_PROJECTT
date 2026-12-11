from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.audit.services import record_event
from apps.workflow.services import complete_entity_tasks, create_task
from common.access import (
    can_approve_payment,
    can_manage_invoice,
    can_record_payment,
    can_review_finance,
)

from .models import Invoice, InvoiceMatch, Payment

TOLERANCE_RATE = Decimal("0.01")
TOLERANCE_MINIMUM = Decimal("1.00")


def _require(actor, predicate, message):
    if not predicate(actor):
        raise ValidationError(message)


@transaction.atomic
def log_invoice(
    *,
    actor,
    purchase_order,
    invoice_number,
    invoice_date,
    amount,
    quantity_invoiced=Decimal("0"),
    currency="PHP",
    delivery=None,
    remarks="",
    evidence_reference="",
):
    _require(actor, can_manage_invoice, "Invoice Intake access is required.")
    profile = getattr(actor, "profile", None)
    if profile is None or profile.tenant_id is None:
        raise ValidationError("Your account is not assigned to a tenant.")
    if purchase_order.tenant_id != profile.tenant_id:
        raise ValidationError("The purchase order does not belong to this tenant.")
    if delivery is not None and delivery.purchase_order_id != purchase_order.id:
        raise ValidationError(
            "The delivery does not belong to the selected purchase order."
        )
    if purchase_order.status not in purchase_order.APPROVED_STATUSES:
        raise ValidationError("Choose an approved purchase order.")
    if delivery is not None and delivery.status not in delivery.ACCEPTED_STATUSES:
        raise ValidationError("Choose an accepted receipt.")
    if not invoice_number.strip():
        raise ValidationError("An invoice number is required.")
    amount = Decimal(str(amount))
    quantity_invoiced = Decimal(str(quantity_invoiced or 0))
    if amount <= 0:
        raise ValidationError("The invoice amount must be greater than zero.")
    if quantity_invoiced < 0:
        raise ValidationError("The invoiced quantity cannot be negative.")

    invoice, created = Invoice.objects.get_or_create(
        tenant=profile.tenant,
        invoice_number=invoice_number.strip(),
        supplier=purchase_order.supplier,
        defaults=dict(
            purchase_order=purchase_order,
            delivery=delivery,
            invoice_date=invoice_date,
            currency=currency or purchase_order.currency,
            amount=amount,
            quantity_invoiced=quantity_invoiced,
            remarks=remarks,
            evidence_reference=evidence_reference,
            logged_by=actor,
            status=Invoice.Status.LOGGED,
        ),
    )
    if not created:
        raise ValidationError("This supplier invoice is already logged.")
    create_task(
        tenant=profile.tenant,
        entity_type="invoice",
        entity_id=invoice.id,
        task_type="invoice_handoff",
        title=f"Hand off invoice {invoice.reference}",
        role_name="invoice-intake-coordinator",
        payload={
            "reference": invoice.reference,
            "public_id": str(invoice.public_id),
        },
    )
    record_event(
        actor=actor,
        tenant=profile.tenant,
        action="invoice.logged",
        entity_type="invoice",
        entity_id=invoice.reference,
        summary=f"Logged invoice {invoice.invoice_number} for {purchase_order.reference}",
        after={"amount": str(amount), "status": invoice.status},
    )
    return invoice


@transaction.atomic
def hand_off_invoice(*, actor, invoice, note=""):
    _require(actor, can_manage_invoice, "Invoice Intake access is required.")
    invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
    if invoice.status != Invoice.Status.LOGGED:
        raise ValidationError("Only a logged invoice can be handed off.")
    invoice.status = Invoice.Status.HANDED_OFF
    invoice.handed_off_by = actor
    invoice.handed_off_at = timezone.now()
    invoice.remarks = (invoice.remarks + "\n" + note).strip()
    invoice.save(
        update_fields=[
            "status",
            "handed_off_by",
            "handed_off_at",
            "remarks",
            "updated_at",
        ]
    )
    complete_entity_tasks(
        tenant=invoice.tenant,
        entity_type="invoice",
        entity_id=invoice.id,
        actor=actor,
    )
    create_task(
        tenant=invoice.tenant,
        entity_type="invoice",
        entity_id=invoice.id,
        task_type="invoice_review",
        title=f"Review invoice {invoice.reference}",
        role_name="finance",
        payload={
            "reference": invoice.reference,
            "public_id": str(invoice.public_id),
        },
    )
    record_event(
        actor=actor,
        tenant=invoice.tenant,
        action="invoice.handed_off",
        entity_type="invoice",
        entity_id=invoice.reference,
        summary=f"Handed off {invoice.reference} to Accounting",
    )
    return invoice


@transaction.atomic
def start_review(*, actor, invoice):
    _require(actor, can_review_finance, "Finance review access is required.")
    invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
    if invoice.status != Invoice.Status.HANDED_OFF:
        raise ValidationError("Only a handed-off invoice can enter review.")
    invoice.status = Invoice.Status.UNDER_REVIEW
    invoice.reviewed_by = actor
    invoice.reviewed_at = timezone.now()
    invoice.save(
        update_fields=["status", "reviewed_by", "reviewed_at", "updated_at"]
    )
    record_event(
        actor=actor,
        tenant=invoice.tenant,
        action="invoice.review_started",
        entity_type="invoice",
        entity_id=invoice.reference,
        summary=f"Started finance review for {invoice.reference}",
    )
    return invoice


def _accepted_quantity(invoice):
    if invoice.delivery_id:
        return sum(
            (line.quantity_accepted for line in invoice.delivery.lines.all()),
            Decimal("0"),
        )
    return sum(
        (line.received_quantity for line in invoice.purchase_order.lines.all()),
        Decimal("0"),
    )


def _accepted_value(invoice):
    if invoice.delivery_id:
        return sum(
            (
                line.quantity_accepted * line.purchase_order_line.unit_price
                for line in invoice.delivery.lines.all()
            ),
            Decimal("0"),
        )
    return sum(
        (line.received_quantity * line.unit_price for line in invoice.purchase_order.lines.all()),
        Decimal("0"),
    )


@transaction.atomic
def match_invoice(*, actor, invoice, notes=""):
    _require(actor, can_review_finance, "Finance review access is required.")
    invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
    if invoice.status not in {
        Invoice.Status.HANDED_OFF,
        Invoice.Status.UNDER_REVIEW,
        Invoice.Status.DISPUTED,
        Invoice.Status.MATCHED,
    }:
        raise ValidationError("This invoice cannot be matched in its current state.")

    po = invoice.purchase_order
    ordered_quantity = sum(
        (line.quantity for line in po.lines.all()), Decimal("0")
    )
    ordered_value = po.total or sum(
        (line.line_total for line in po.lines.all()), Decimal("0")
    )
    accepted_quantity = _accepted_quantity(invoice)
    accepted_value = _accepted_value(invoice)
    invoiced_quantity = invoice.quantity_invoiced or accepted_quantity
    invoiced_value = invoice.amount
    price_variance = invoiced_value - accepted_value
    quantity_variance = invoiced_quantity - accepted_quantity
    tolerance = max(ordered_value * TOLERANCE_RATE, TOLERANCE_MINIMUM)

    if abs(quantity_variance) > Decimal("0.0001"):
        result = InvoiceMatch.Result.QUANTITY_VARIANCE
    elif abs(price_variance) > tolerance:
        result = InvoiceMatch.Result.PRICE_VARIANCE
    else:
        result = InvoiceMatch.Result.MATCHED

    match = InvoiceMatch.objects.create(
        invoice=invoice,
        ordered_quantity=ordered_quantity,
        ordered_value=ordered_value,
        accepted_quantity=accepted_quantity,
        accepted_value=accepted_value,
        invoiced_quantity=invoiced_quantity,
        invoiced_value=invoiced_value,
        price_variance=price_variance,
        quantity_variance=quantity_variance,
        tolerance=tolerance,
        result=result,
        evidence={
            "purchase_order": po.reference,
            "delivery": invoice.delivery.reference if invoice.delivery_id else "",
            "invoice_number": invoice.invoice_number,
        },
        notes=notes,
        computed_by=actor,
    )
    invoice.status = (
        Invoice.Status.MATCHED
        if result == InvoiceMatch.Result.MATCHED
        else Invoice.Status.DISPUTED
    )
    invoice.reviewed_by = actor
    invoice.reviewed_at = timezone.now()
    invoice.save(
        update_fields=["status", "reviewed_by", "reviewed_at", "updated_at"]
    )
    if invoice.status == Invoice.Status.DISPUTED:
        invoice.correction_owner = invoice.logged_by
        invoice.save(update_fields=["correction_owner", "updated_at"])
        create_task(
            tenant=invoice.tenant,
            entity_type="invoice",
            entity_id=invoice.id,
            task_type="invoice_correction",
            title=f"Resolve invoice variance {invoice.reference}",
            owner=invoice.logged_by,
            payload={
                "reference": invoice.reference,
                "result": result,
                "public_id": str(invoice.public_id),
            },
        )
    else:
        complete_entity_tasks(
            tenant=invoice.tenant,
            entity_type="invoice",
            entity_id=invoice.id,
            actor=actor,
        )
    record_event(
        actor=actor,
        tenant=invoice.tenant,
        action="invoice.matched",
        entity_type="invoice",
        entity_id=invoice.reference,
        summary=f"Three-way match for {invoice.reference}: {result}",
        after={
            "result": result,
            "price_variance": str(price_variance),
            "quantity_variance": str(quantity_variance),
        },
    )
    return match


@transaction.atomic
def approve_invoice_for_payment(*, actor, invoice, note=""):
    _require(actor, can_approve_payment, "Finance payment approval is required.")
    invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
    if invoice.status != Invoice.Status.MATCHED:
        raise ValidationError("Only a matched invoice can be approved for payment.")
    invoice.status = Invoice.Status.APPROVED_FOR_PAYMENT
    invoice.approved_for_payment_by = actor
    invoice.approved_for_payment_at = timezone.now()
    if note:
        invoice.remarks = (invoice.remarks + "\n" + note).strip()
    invoice.save(
        update_fields=[
            "status",
            "approved_for_payment_by",
            "approved_for_payment_at",
            "remarks",
            "updated_at",
        ]
    )
    complete_entity_tasks(
        tenant=invoice.tenant,
        entity_type="invoice",
        entity_id=invoice.id,
        actor=actor,
    )
    create_task(
        tenant=invoice.tenant,
        entity_type="invoice",
        entity_id=invoice.id,
        task_type="payment_recording",
        title=f"Record payment for {invoice.reference}",
        role_name="finance",
        payload={
            "reference": invoice.reference,
            "public_id": str(invoice.public_id),
        },
    )
    record_event(
        actor=actor,
        tenant=invoice.tenant,
        action="invoice.approved_for_payment",
        entity_type="invoice",
        entity_id=invoice.reference,
        summary=f"Approved {invoice.reference} for payment",
    )
    return invoice


@transaction.atomic
def record_payment(*, actor, invoice, amount, reference, method="", notes=""):
    _require(actor, can_record_payment, "Payment recording access is required.")
    invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
    if invoice.status != Invoice.Status.APPROVED_FOR_PAYMENT:
        raise ValidationError("Only an approved invoice can be paid.")
    amount = Decimal(str(amount))
    if amount <= 0:
        raise ValidationError("The payment amount must be greater than zero.")
    if amount > invoice.amount:
        raise ValidationError("The payment cannot exceed the invoice amount.")
    if not reference.strip():
        raise ValidationError("A payment reference is required.")
    payment = Payment.objects.create(
        invoice=invoice,
        amount=amount,
        currency=invoice.currency,
        reference=reference.strip(),
        method=method,
        recorded_by=actor,
        notes=notes,
    )
    invoice.status = Invoice.Status.PAID
    invoice.paid_at = payment.paid_at
    invoice.payment_reference = payment.reference
    invoice.save(
        update_fields=["status", "paid_at", "payment_reference", "updated_at"]
    )
    complete_entity_tasks(
        tenant=invoice.tenant,
        entity_type="invoice",
        entity_id=invoice.id,
        actor=actor,
    )
    # Invoice/payment changes never close the purchase order.
    record_event(
        actor=actor,
        tenant=invoice.tenant,
        action="invoice.paid",
        entity_type="invoice",
        entity_id=invoice.reference,
        summary=f"Recorded payment {payment.reference} for {invoice.reference}",
        after={"amount": str(amount), "status": invoice.status},
    )
    return payment


@transaction.atomic
def dispute_invoice(*, actor, invoice, note):
    _require(actor, can_review_finance, "Finance review access is required.")
    if not note.strip():
        raise ValidationError("Describe the dispute.")
    invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
    if invoice.status in {
        Invoice.Status.PAID,
        Invoice.Status.CANCELLED,
    }:
        raise ValidationError("A paid or cancelled invoice cannot be disputed.")
    invoice.status = Invoice.Status.DISPUTED
    invoice.correction_owner = invoice.logged_by
    invoice.remarks = (invoice.remarks + "\nDispute: " + note).strip()
    invoice.save(
        update_fields=["status", "correction_owner", "remarks", "updated_at"]
    )
    create_task(
        tenant=invoice.tenant,
        entity_type="invoice",
        entity_id=invoice.id,
        task_type="invoice_correction",
        title=f"Resolve invoice dispute {invoice.reference}",
        owner=invoice.logged_by,
        payload={"reference": invoice.reference, "reason": note},
    )
    record_event(
        actor=actor,
        tenant=invoice.tenant,
        action="invoice.disputed",
        entity_type="invoice",
        entity_id=invoice.reference,
        summary=f"Disputed {invoice.reference}",
        after={"note": note},
    )
    return invoice


@transaction.atomic
def hold_invoice(*, actor, invoice, note):
    _require(actor, can_review_finance, "Finance review access is required.")
    if not note.strip():
        raise ValidationError("A reason is required to place an invoice on hold.")
    invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
    if invoice.status in {Invoice.Status.PAID, Invoice.Status.CANCELLED}:
        raise ValidationError("A paid or cancelled invoice cannot be put on hold.")
    invoice.status = Invoice.Status.ON_HOLD
    invoice.remarks = (invoice.remarks + "\nHold: " + note).strip()
    invoice.save(update_fields=["status", "remarks", "updated_at"])
    record_event(
        actor=actor,
        tenant=invoice.tenant,
        action="invoice.on_hold",
        entity_type="invoice",
        entity_id=invoice.reference,
        summary=f"Placed {invoice.reference} on hold",
        after={"note": note},
    )
    return invoice


@transaction.atomic
def release_invoice(*, actor, invoice, note=""):
    _require(actor, can_review_finance, "Finance review access is required.")
    invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
    if invoice.status != Invoice.Status.ON_HOLD:
        raise ValidationError("This invoice is not on hold.")
    invoice.status = Invoice.Status.UNDER_REVIEW
    if note:
        invoice.remarks = (invoice.remarks + "\n" + note).strip()
    invoice.save(update_fields=["status", "remarks", "updated_at"])
    record_event(
        actor=actor,
        tenant=invoice.tenant,
        action="invoice.released",
        entity_type="invoice",
        entity_id=invoice.reference,
        summary=f"Released {invoice.reference} from hold",
    )
    return invoice


@transaction.atomic
def cancel_invoice(*, actor, invoice, note=""):
    _require(actor, can_manage_invoice, "Invoice Intake access is required.")
    invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
    if invoice.status != Invoice.Status.LOGGED:
        raise ValidationError("Only an invoice awaiting handoff can be cancelled.")
    invoice.status = Invoice.Status.CANCELLED
    invoice.remarks = (invoice.remarks + "\nCancelled: " + note).strip()
    invoice.save(update_fields=["status", "remarks", "updated_at"])
    complete_entity_tasks(
        tenant=invoice.tenant,
        entity_type="invoice",
        entity_id=invoice.id,
        actor=actor,
    )
    record_event(
        actor=actor,
        tenant=invoice.tenant,
        action="invoice.cancelled",
        entity_type="invoice",
        entity_id=invoice.reference,
        summary=f"Cancelled {invoice.reference}",
        after={"note": note},
    )
    return invoice
