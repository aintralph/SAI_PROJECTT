"""Sourcing state changes: RFQ, quotation capture, and award."""

from datetime import datetime, time
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import logging

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.audit.services import record_event
from apps.workflow.services import create_task
from common.access import can_manage_sourcing

from .models import Award, Quotation, QuotationLine, RFQ

logger = logging.getLogger(__name__)


def require_procurement(actor):
    if not can_manage_sourcing(actor):
        raise ValidationError("Procurement Specialist sourcing access is required.")


@transaction.atomic
def create_rfq(*, actor, requisition, due_at=None, notes="", comparison_criteria=""):
    require_procurement(actor)
    requisition = requisition.__class__.objects.select_for_update().get(pk=requisition.pk)
    if requisition.tenant_id != actor.profile.tenant_id:
        raise ValidationError("This requisition is outside your workspace.")
    if requisition.status not in {
        requisition.Status.APPROVED,
        requisition.Status.URGENT,
        requisition.Status.SOURCING,
    }:
        raise ValidationError("Only an approved or urgent requisition can be sourced.")
    if RFQ.objects.filter(
        requisition=requisition,
        status__in=[
            RFQ.Status.DRAFT,
            RFQ.Status.ISSUED,
            RFQ.Status.QUOTES_RECEIVED,
        ],
    ).exists():
        raise ValidationError("An active RFQ already exists for this requisition.")

    rfq = RFQ.objects.create(
        tenant=requisition.tenant,
        requisition=requisition,
        buyer=actor,
        status=RFQ.Status.ISSUED,
        issued_at=timezone.now(),
        due_at=due_at,
        notes=notes,
        comparison_criteria=comparison_criteria,
        created_by=actor,
    )
    requisition.status = requisition.Status.SOURCING
    requisition.save(update_fields=["status", "updated_at"])
    create_task(
        tenant=requisition.tenant,
        entity_type="rfq",
        entity_id=rfq.id,
        task_type="collect_quotations",
        title=f"Collect quotations for {rfq.reference}",
        role_name="procurement-specialist",
        due_at=(
            timezone.make_aware(datetime.combine(due_at, time.max))
            if due_at
            else None
        ),
        payload={"reference": rfq.reference, "public_id": str(rfq.public_id)},
    )
    record_event(
        actor=actor,
        tenant=requisition.tenant,
        action="rfq.created",
        entity_type="rfq",
        entity_id=rfq.reference,
        summary=f"RFQ issued for {requisition.reference}",
        after={"requisition": requisition.reference, "due_at": str(due_at or "")},
    )
    return rfq


@transaction.atomic
def update_rfq_criteria(*, actor, rfq, comparison_criteria):
    require_procurement(actor)
    rfq = RFQ.objects.select_for_update().get(pk=rfq.pk)
    if rfq.tenant_id != actor.profile.tenant_id:
        raise ValidationError("This RFQ is outside your workspace.")
    if not rfq.is_open:
        raise ValidationError("Only an open RFQ's comparison criteria can be updated.")
    previous = rfq.comparison_criteria
    if previous == comparison_criteria:
        return
    rfq.comparison_criteria = comparison_criteria
    rfq.save(update_fields=["comparison_criteria", "updated_at"])
    record_event(
        actor=actor,
        tenant=rfq.tenant,
        action="rfq.criteria_updated",
        entity_type="rfq",
        entity_id=rfq.reference,
        summary=f"Updated comparison criteria for {rfq.reference}",
        before={"comparison_criteria": previous},
        after={"comparison_criteria": comparison_criteria},
    )


@transaction.atomic
def record_rfq_outreach(*, actor, rfq, reference):
    require_procurement(actor)
    rfq = RFQ.objects.select_for_update().get(pk=rfq.pk)
    if rfq.tenant_id != actor.profile.tenant_id:
        raise ValidationError("This RFQ is outside your workspace.")
    if not rfq.is_open:
        raise ValidationError("Only an open RFQ can be marked as sent.")
    reference = reference.strip()
    if not reference or len(reference) > 255:
        raise ValidationError("Enter the authorized channel reference, up to 255 characters.")
    rfq.outreach_reference = reference
    rfq.save(update_fields=["outreach_reference", "updated_at"])
    record_event(
        actor=actor, tenant=rfq.tenant, action="rfq.outreach_recorded",
        entity_type="rfq", entity_id=rfq.reference, summary=f"Recorded supplier outreach for {rfq.reference}",
        after={"outreach_reference": reference},
    )


@transaction.atomic
def record_quotation(
    *,
    actor,
    rfq,
    supplier,
    reference,
    currency="PHP",
    valid_until=None,
    notes="",
    evidence_reference="",
    line_data=None,
):
    require_procurement(actor)
    if not rfq.is_open:
        raise ValidationError("This RFQ is not accepting quotations.")
    if supplier.tenant_id != rfq.tenant_id:
        raise ValidationError("The supplier does not belong to this tenant.")
    line_data = line_data or {}
    requisition_lines = list(
        rfq.requisition.lines.select_related("material").all()
    )
    if not requisition_lines:
        raise ValidationError("The requisition has no lines to quote.")
    quotation, created = Quotation.objects.get_or_create(
        rfq=rfq,
        supplier=supplier,
        reference=reference,
        defaults={
            "tenant": rfq.tenant,
            "currency": currency,
            "valid_until": valid_until,
            "evidence_reference": evidence_reference,
            "notes": notes,
            "created_by": actor,
        },
    )
    if not created:
        raise ValidationError("This supplier quotation reference already exists.")

    total = Decimal("0")
    for line in requisition_lines:
        data = line_data.get(line.id, {})
        try:
            unit_price = Decimal(str(data["unit_price"]))
        except (InvalidOperation, KeyError, TypeError, ValueError) as exc:
            raise ValidationError("Enter a valid unit price for every line.") from exc
        if not unit_price.is_finite():
            raise ValidationError("Enter a valid unit price for every line.")
        if unit_price < 0:
            raise ValidationError("Unit prices cannot be negative.")
        quantity = line.quantity
        QuotationLine.objects.create(
            quotation=quotation,
            requisition_line=line,
            quantity=quantity,
            unit_price=unit_price,
            lead_time_days=int(data["lead_time_days"]) if data.get("lead_time_days") not in (None, "") else None,
            warranty=str(data.get("warranty") or "")[:160],
            is_compliant=bool(data.get("is_compliant", True)),
            notes=str(data.get("notes") or "")[:255],
        )
        total += quantity * unit_price
    try:
        total = total.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
        Quotation._meta.get_field("total_amount").run_validators(total)
    except (InvalidOperation, ValidationError) as exc:
        raise ValidationError("The quotation total exceeds the supported amount.") from exc
    quotation.total_amount = total
    quotation.save(update_fields=["total_amount", "updated_at"])
    rfq.status = RFQ.Status.QUOTES_RECEIVED
    rfq.save(update_fields=["status", "updated_at"])
    record_event(
        actor=actor,
        tenant=rfq.tenant,
        action="quotation.recorded",
        entity_type="quotation",
        entity_id=quotation.reference,
        summary=f"Quotation recorded for {rfq.reference}",
        after={
            "supplier_id": supplier.id,
            "total_amount": str(total),
            "currency": currency,
        },
    )
    return quotation


@transaction.atomic
def award_quotation(*, actor, rfq, quotation, rationale=""):
    require_procurement(actor)
    if not rationale.strip():
        raise ValidationError("Enter the rationale for selecting this supplier.")
    rfq = RFQ.objects.select_for_update().get(pk=rfq.pk)
    if quotation.rfq_id != rfq.id:
        raise ValidationError("The quotation does not belong to this RFQ.")
    if rfq.status not in {RFQ.Status.QUOTES_RECEIVED, RFQ.Status.ISSUED}:
        raise ValidationError("This RFQ cannot be awarded in its current state.")
    if hasattr(rfq, "award"):
        raise ValidationError("This RFQ has already been awarded.")

    award = Award.objects.create(
        tenant=rfq.tenant,
        rfq=rfq,
        quotation=quotation,
        awarded_by=actor,
        rationale=rationale,
        status=Award.Status.AWARDED,
    )
    quotation.status = Quotation.Status.SELECTED
    quotation.save(update_fields=["status", "updated_at"])
    Quotation.objects.filter(rfq=rfq).exclude(pk=quotation.pk).update(
        status=Quotation.Status.REJECTED
    )
    rfq.status = RFQ.Status.AWARDED
    rfq.save(update_fields=["status", "updated_at"])
    record_event(
        actor=actor,
        tenant=rfq.tenant,
        action="rfq.awarded",
        entity_type="rfq",
        entity_id=rfq.reference,
        summary=f"Awarded {rfq.reference} to {quotation.supplier}",
        after={
            "quotation": quotation.reference,
            "total_amount": str(quotation.total_amount),
        },
    )

    from apps.purchasing.services import create_po_from_award

    po = create_po_from_award(actor=actor, award=award)
    return award, po
