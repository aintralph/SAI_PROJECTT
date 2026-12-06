"""Transactional workflow services for the operational modules.

Every state-changing business action is performed here so views can stay thin
and the same rules apply to browser forms and any future API surface. Each
service writes its audit event in the same transaction as the business change.
"""

from datetime import timedelta
from decimal import Decimal
from dataclasses import dataclass
from functools import wraps
import hashlib
import json
from threading import Lock
from time import sleep

from django.conf import settings
from django.db import OperationalError, connection, transaction
from django.db.models import F, Q, Sum
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date


from .audit import record_audit
from .conf import setting
from . import compliance

from .models import (
    AIReview,
    Attachment,
    ClientDecision,
    ComplianceCheck,
    ComplianceRule,
    CreditNote,
    Delivery,
    IdempotencyKey,
    Invoice,
    InvoiceMatch,
    IssueSlip,
    Material,
    MaterialBatch,
    MaterialNeed,
    Payment,
    PurchaseOrder,
    PurchaseRequest,
    Quotation,
    SapPosting,
    SapPostingAttempt,
    StockAdjustment,

    StockAllocation,
    StockMovement,
    StockReservation,
    Supplier,
)
from .policies import has_all_capabilities, has_capability
from .notifications import notify_roles
from .units import quantity_precision_error

from .references import next_reference


class WorkflowError(Exception):
    """Raised when a requested workflow transition is not allowed."""


_SQLITE_WRITE_LOCK = Lock()


def retry_on_lock(func):
    """Retry a transaction when SQLite reports a shared-cache table lock."""

    @wraps(func)
    def wrapper(*args, **kwargs):
        if connection.vendor == "sqlite":
            # SQLite has no row-level locks. Serialize the write path in tests
            # and local development so the same semantics are exercised.
            with _SQLITE_WRITE_LOCK:
                return func(*args, **kwargs)
        last_error = None
        for attempt in range(6):
            try:
                return func(*args, **kwargs)
            except OperationalError as error:
                if "locked" not in str(error).lower():
                    raise
                last_error = error
                sleep(0.02 * (attempt + 1))
        raise WorkflowError(
            "Stock is being updated by another transaction. Please retry."
        ) from last_error

    return wrapper



def _require(actor, *capabilities):
    if not has_all_capabilities(actor, *capabilities):
        raise WorkflowError("You do not have permission to perform this action.")


def _quantity(value):
    try:
        quantity = Decimal(str(value))
    except (ArithmeticError, ValueError):
        raise WorkflowError("Enter a valid quantity.") from None
    if quantity <= 0:
        raise WorkflowError("Quantity must be greater than zero.")
    return quantity


def _movement_quantity(value, unit, *, allow_negative=False):
    try:
        quantity = Decimal(str(value))
    except (ArithmeticError, ValueError):
        raise WorkflowError("Enter a valid quantity.") from None
    if quantity == 0:
        raise WorkflowError("Quantity cannot be zero.")
    if not allow_negative and quantity < 0:
        raise WorkflowError("Quantity must be greater than zero.")
    error = quantity_precision_error(quantity, unit)
    if error:
        raise WorkflowError(error)
    return quantity


def _required(value, message):
    value = (value or "").strip()
    if not value:
        raise WorkflowError(message)
    return value


def _active_requests_for_need(need):
    return PurchaseRequest.objects.filter(material_need=need).exclude(
        status__in=[
            PurchaseRequest.Status.CANCELLED,
            PurchaseRequest.Status.SUPERSEDED,
        ]
    )


def _active_orders_for_need(need):
    return PurchaseOrder.objects.filter(purchase_request__material_need=need).exclude(
        status__in=[
            PurchaseOrder.Status.CANCELLED,
            PurchaseOrder.Status.SUPERSEDED,
        ]
    )


# ---------------------------------------------------------------------------
# Material needs
# ---------------------------------------------------------------------------

@transaction.atomic
def create_material_need(
    actor,
    *,
    department,
    quantity,
    item_type=MaterialNeed.ItemType.STANDARD,
    material=None,
    area="",
    description="",
    specification="",
    unit="",
    sap_material_code="",
    needed_by=None,
    purpose="",
    source_reference="",
    supersedes=None,
):
    _require(actor, "create_need")
    if isinstance(needed_by, str):
        needed_by = parse_date(needed_by)
    if needed_by is None:
        raise WorkflowError("A required-by date is required.")
    if needed_by < timezone.localdate():
        raise WorkflowError("The required-by date cannot be in the past.")
    area = _required(area, "Area / machine is required.")
    purpose = _required(purpose, "Purpose is required.")
    quantity = _quantity(quantity)

    if item_type == MaterialNeed.ItemType.STANDARD:
        if material is None:
            raise WorkflowError("Select an existing standard material.")
        unit = material.unit
        sap_material_code = ""
        description = (description or "").strip()
    elif item_type == MaterialNeed.ItemType.NON_STANDARD:
        description = _required(
            description,
            "Describe the non-standard material before submitting.",
        )
        unit = _required(
            unit,
            "Enter the unit of measure for the non-standard material.",
        )
        material = Material.objects.create(
            code=next_reference("NS"),
            name=description[:150],
            unit=unit,
            is_non_standard=True,
        )
        sap_material_code = ""
    else:
        raise WorkflowError("Choose whether the item is standard or non-standard.")

    precision_error = quantity_precision_error(quantity, unit)
    if precision_error:
        raise WorkflowError(precision_error)

    need = MaterialNeed.objects.create(
        reference=next_reference("MR"),
        item_type=item_type,
        department=department,
        material=material,
        supersedes=supersedes,
        area=(area or "").strip(),
        description=description,
        specification=(specification or "").strip(),
        unit=unit,
        sap_material_code=sap_material_code,
        quantity=quantity,
        purpose=(purpose or "").strip(),
        needed_by=needed_by,
        status=MaterialNeed.Status.OPEN,
        created_by=actor,
    )
    record_audit(
        actor,
        "needs",
        need.reference,
        "Need created",
        new_status=need.status,
        details=(
            f"item_type={item_type}; material={material.code}; "
            f"quantity={quantity} {unit}; department={department.code}"
            + (
                f"; corrected_from={source_reference}"
                if source_reference
                else ""
            )
        ),
    )
    if item_type == MaterialNeed.ItemType.NON_STANDARD:
        record_audit(
            actor,
            "stock",
            material.code,
            "Non-standard material created",
            details=f"source_need={need.reference}; unit={unit}",
        )
    return need


# ---------------------------------------------------------------------------
# Purchase requests and ODM decision
# ---------------------------------------------------------------------------

@transaction.atomic
def create_purchase_request(
    actor,
    *,
    material_need,
    sap_pr_number="",
    notes="",
    revision_of=None,
    revision_reason="",
):
    _require(actor, "prepare_pr", "record_pr_reference")
    need = MaterialNeed.objects.select_for_update().get(pk=material_need.pk)
    if need.status != MaterialNeed.Status.OPEN:
        raise WorkflowError("Only an open material need can be prepared into a request.")

    active_request = _active_requests_for_need(need).first()
    if active_request is not None:
        raise WorkflowError("An active purchase request already exists for this need.")
    if _active_orders_for_need(need).exists():
        raise WorkflowError(
            "An active purchase order already exists for this need. Cancel or close it first."
        )

    if revision_of is not None:
        revision_number = (revision_of.revision_number or 1) + 1
    else:
        revision_number = 1

    purchase_request = PurchaseRequest.objects.create(
        reference=next_reference("PR"),
        material_need=need,
        revision_of=revision_of,
        revision_number=revision_number,
        revision_reason=(revision_reason or "").strip(),
        quantity_requested=need.quantity,
        unit=need.unit or need.material.unit,
        sap_pr_number=(sap_pr_number or "").strip(),
        status=PurchaseRequest.Status.PENDING_ODM,
        decision_notes=(notes or "").strip(),
        created_by=actor,
    )
    need.status = MaterialNeed.Status.CONVERTED
    need.save(update_fields=["status", "updated_at"])
    record_audit(
        actor,
        "requests",
        purchase_request.reference,
        "PR created",
        new_status=PurchaseRequest.Status.PENDING_ODM,
        event="request.created",
        object_type="PurchaseRequest",
        object_id=purchase_request.pk,
        details=f"linked_need={need.reference}; need_status={need.status}",
    )
    notify_roles(
        ["odm"],
        title=f"Request {purchase_request.reference} awaits your decision",
        body=f"Raised from {need.reference}.",
        url=reverse("need_detail", args=["requests", purchase_request.reference]),
        severity="warning",
        dedupe_key=f"pr-pending:{purchase_request.pk}",
    )
    return purchase_request


@transaction.atomic
def decide_purchase_request(actor, *, purchase_request, decision, notes=""):
    _require(actor, "record_pr_decision")
    purchase_request = PurchaseRequest.objects.select_for_update().get(
        pk=purchase_request.pk
    )
    if purchase_request.status != PurchaseRequest.Status.PENDING_ODM:
        raise WorkflowError("This request is not awaiting an ODM decision.")
    if purchase_request.created_by_id == actor.id:
        raise WorkflowError("A requester cannot decide their own purchase request.")

    allowed = {
        PurchaseRequest.Status.APPROVED,
        PurchaseRequest.Status.RETURNED,
        PurchaseRequest.Status.REJECTED,
    }
    if decision not in allowed:
        raise WorkflowError("Unsupported ODM decision.")
    if decision in {PurchaseRequest.Status.RETURNED, PurchaseRequest.Status.REJECTED}:
        notes = _required(notes, "A reason is required for return or rejection.")

    checks = compliance.run_checks(actor, stage="request", obj=purchase_request)
    if decision == PurchaseRequest.Status.APPROVED:
        compliance.assert_clear(checks)

    old_status = purchase_request.status

    purchase_request.status = decision
    purchase_request.decision_notes = (notes or "").strip()
    purchase_request.decided_by = actor
    purchase_request.decided_at = timezone.now()
    purchase_request.save(
        update_fields=["status", "decision_notes", "decided_by", "decided_at", "updated_at"]
    )
    need = MaterialNeed.objects.select_for_update().get(
        pk=purchase_request.material_need_id
    )
    if decision in {
        PurchaseRequest.Status.RETURNED,
        PurchaseRequest.Status.REJECTED,
    }:
        need.status = MaterialNeed.Status.OPEN
        need.reopened_at = timezone.now()
        need.reopen_count = (need.reopen_count or 0) + 1
        need.save(update_fields=["status", "reopened_at", "reopen_count", "updated_at"])
    if decision == PurchaseRequest.Status.APPROVED:
        enqueue_sap_posting(
            actor,
            kind=SapPosting.Kind.PR,
            obj=purchase_request,
            payload={
                "reference": purchase_request.reference,
                "quantity": str(purchase_request.quantity_requested),
                "unit": purchase_request.unit,
            },
        )
    record_audit(
        actor,
        "requests",
        purchase_request.reference,
        "ODM decision",

        old_status=old_status,
        new_status=decision,
        event="request.decided",
        object_type="PurchaseRequest",
        object_id=purchase_request.pk,
        details=(notes or "").strip(),
    )
    notify_roles(
        ["pr-creator", "enduser-maintenance-lead"],
        title=f"Request {purchase_request.reference} {purchase_request.get_status_display().lower()}",
        body=f"Decision by {actor.get_username()}." + (f" {notes}" if notes else ""),
        url=reverse("need_detail", args=["requests", purchase_request.reference]),
        severity="warning" if decision in {
            PurchaseRequest.Status.RETURNED,
            PurchaseRequest.Status.REJECTED,
        } else "info",
        dedupe_key=f"pr-decision:{purchase_request.pk}:{decision}",
    )
    return purchase_request


@transaction.atomic
def revise_purchase_request(actor, *, purchase_request, reason, notes=""):
    _require(actor, "prepare_pr", "record_pr_reference")
    purchase_request = PurchaseRequest.objects.select_for_update().get(
        pk=purchase_request.pk
    )
    if purchase_request.status not in {
        PurchaseRequest.Status.RETURNED,
        PurchaseRequest.Status.REJECTED,
    }:
        raise WorkflowError("Only a returned or rejected request can be revised.")
    reason = _required(reason, "A revision reason is required.")
    need = MaterialNeed.objects.select_for_update().get(
        pk=purchase_request.material_need_id
    )
    if need.status not in {MaterialNeed.Status.OPEN, MaterialNeed.Status.CONVERTED}:
        raise WorkflowError("The linked material need is not open for revision.")
    old_status = purchase_request.status
    purchase_request.status = PurchaseRequest.Status.SUPERSEDED
    purchase_request.superseded_at = timezone.now()
    purchase_request.save(
        update_fields=["status", "superseded_at", "updated_at"]
    )
    need.status = MaterialNeed.Status.OPEN
    need.save(update_fields=["status", "updated_at"])
    replacement = create_purchase_request(
        actor,
        material_need=need,
        sap_pr_number=purchase_request.sap_pr_number,
        notes=notes,
        revision_of=purchase_request,
        revision_reason=reason,
    )
    record_audit(
        actor,
        "requests",
        purchase_request.reference,
        "PR superseded",
        old_status=old_status,
        new_status=PurchaseRequest.Status.SUPERSEDED,
        event="request.superseded",
        object_type="PurchaseRequest",
        object_id=purchase_request.pk,
        details=f"replacement={replacement.reference}; reason={reason}",
    )
    return replacement


@transaction.atomic
def cancel_purchase_request(actor, *, purchase_request, reason):
    _require(actor, "cancel_request")
    purchase_request = PurchaseRequest.objects.select_for_update().get(
        pk=purchase_request.pk
    )
    if purchase_request.status in {
        PurchaseRequest.Status.CANCELLED,
        PurchaseRequest.Status.SUPERSEDED,
    }:
        raise WorkflowError("This request is already closed.")
    if PurchaseOrder.objects.filter(purchase_request=purchase_request).exclude(
        status__in=[
            PurchaseOrder.Status.CANCELLED,
            PurchaseOrder.Status.SUPERSEDED,
        ]
    ).exists():
        raise WorkflowError(
            "A request with an active or delivered order cannot be cancelled. "
            "Cancel or close the order first."
        )
    reason = _required(reason, "A cancellation reason is required.")
    old_status = purchase_request.status
    purchase_request.status = PurchaseRequest.Status.CANCELLED
    purchase_request.cancel_reason = reason
    purchase_request.cancelled_by = actor
    purchase_request.cancelled_at = timezone.now()
    purchase_request.save(
        update_fields=[
            "status",
            "cancel_reason",
            "cancelled_by",
            "cancelled_at",
            "updated_at",
        ]
    )
    need = MaterialNeed.objects.select_for_update().get(
        pk=purchase_request.material_need_id
    )
    if need.status == MaterialNeed.Status.CONVERTED:
        need.status = MaterialNeed.Status.OPEN
        need.reopened_at = timezone.now()
        need.reopen_count = (need.reopen_count or 0) + 1
        need.save(update_fields=["status", "reopened_at", "reopen_count", "updated_at"])
    record_audit(
        actor,
        "requests",
        purchase_request.reference,
        "PR cancelled",
        old_status=old_status,
        new_status=PurchaseRequest.Status.CANCELLED,
        event="request.cancelled",
        object_type="PurchaseRequest",
        object_id=purchase_request.pk,
        details=reason,
    )
    return purchase_request


# ---------------------------------------------------------------------------
# Quotations and selection
# ---------------------------------------------------------------------------

@transaction.atomic
def create_quotation(
    actor,
    *,
    purchase_request,
    supplier,
    unit_price,
    total_amount,
    currency="USD",
    valid_until=None,
    lead_time_days=None,
    payment_terms="",
    warranty="",
    score=None,
    notes="",
):
    _require(actor, "manage_quotations")
    purchase_request = PurchaseRequest.objects.select_for_update().get(
        pk=purchase_request.pk
    )
    if purchase_request.status != PurchaseRequest.Status.APPROVED:
        raise WorkflowError("Quotations can only be recorded for an approved request.")
    if PurchaseOrder.objects.filter(purchase_request=purchase_request).exists():
        raise WorkflowError("A purchase order already exists for this request.")
    if Decimal(str(unit_price)) < 0 or Decimal(str(total_amount)) < 0:
        raise WorkflowError("Quotation amounts cannot be negative.")

    quotation = Quotation.objects.create(
        reference=next_reference("QT"),
        purchase_request=purchase_request,
        supplier=supplier,
        unit_price=unit_price,
        total_amount=total_amount,
        currency=(currency or "USD").upper(),
        valid_until=valid_until,
        lead_time_days=lead_time_days,
        payment_terms=(payment_terms or "").strip(),
        warranty=(warranty or "").strip(),
        score=score,
        notes=(notes or "").strip(),
        created_by=actor,
    )
    record_audit(
        actor,
        "quotations",
        quotation.reference,
        "Quotation recorded",
        details=f"request={purchase_request.reference}; supplier={supplier.code}",
    )
    return quotation


@transaction.atomic
def select_quotation(actor, *, quotation, notes=""):
    _require(actor, "manage_quotations")
    quotation_pk = quotation.pk
    purchase_request_id = Quotation.objects.values_list(
        "purchase_request_id", flat=True
    ).get(pk=quotation_pk)
    purchase_request = PurchaseRequest.objects.select_for_update().get(
        pk=purchase_request_id
    )
    quotation = Quotation.objects.select_for_update().get(pk=quotation_pk)
    if purchase_request.status != PurchaseRequest.Status.APPROVED:
        raise WorkflowError("Only quotations for an approved request can be selected.")
    if PurchaseOrder.objects.filter(purchase_request=purchase_request).exists():
        raise WorkflowError("The quotation cannot change after a purchase order exists.")

    siblings = Quotation.objects.select_for_update().filter(
        purchase_request=purchase_request
    )
    if quotation.valid_until and quotation.valid_until < timezone.localdate():
        raise WorkflowError("An expired quotation cannot be selected.")
    notes = (notes or "").strip()
    lowest = siblings.order_by("total_amount", "created_at").first()
    if (
        lowest is not None
        and lowest.pk != quotation.pk
        and quotation.total_amount > lowest.total_amount
        and not notes
    ):
        raise WorkflowError(
            "Explain why a higher-priced quotation is being selected."
        )
    siblings.exclude(pk=quotation.pk).update(
        is_selected=False,
        selected_by=None,
        selected_at=None,
        selection_notes="",
    )
    quotation.is_selected = True
    quotation.selected_by = actor
    quotation.selected_at = timezone.now()
    quotation.selection_notes = (notes or "").strip()
    quotation.save(
        update_fields=[
            "is_selected",
            "selected_by",
            "selected_at",
            "selection_notes",
        ]
    )
    record_audit(
        actor,
        "quotations",
        quotation.reference,
        "Quotation selected",
        details=f"request={purchase_request.reference}; {quotation.selection_notes}".strip(),
    )
    return quotation


# ---------------------------------------------------------------------------
# Purchase order and two-stage approval
# ---------------------------------------------------------------------------

@transaction.atomic
def create_purchase_order(
    actor,
    *,
    purchase_request,
    quotation,
    sap_po_number="",
    total_amount=None,
    amount_override_reason="",
    revision_of=None,
    revision_reason="",
):
    _require(actor, "record_po_reference")
    purchase_request = PurchaseRequest.objects.select_for_update().get(
        pk=purchase_request.pk
    )
    if purchase_request.status != PurchaseRequest.Status.APPROVED:
        raise WorkflowError("A purchase order requires an approved request.")
    active_order = (
        PurchaseOrder.objects.filter(purchase_request=purchase_request)
        .exclude(status__in=[PurchaseOrder.Status.CANCELLED, PurchaseOrder.Status.SUPERSEDED])
        .first()
    )
    if active_order is not None:
        raise WorkflowError("An active purchase order already exists for this request.")

    quotation = Quotation.objects.select_for_update().select_related("supplier").get(
        pk=quotation.pk
    )
    if quotation.purchase_request_id != purchase_request.id:
        raise WorkflowError("The quotation does not belong to this request.")
    if not quotation.is_selected:
        raise WorkflowError("Select the winning quotation before creating the order.")
    if not quotation.supplier.is_active or quotation.supplier.is_blocked:
        raise WorkflowError("The selected supplier is not eligible for a purchase order.")
    if quotation.valid_until and quotation.valid_until < timezone.localdate():
        raise WorkflowError("The selected quotation has expired.")
    sap_po_number = (sap_po_number or "").strip()
    if (
        revision_of is None
        and sap_po_number
        and PurchaseOrder.objects.filter(
            supplier=quotation.supplier,
            sap_po_number=sap_po_number,
        ).exists()
    ):
        raise WorkflowError("That SAP purchase order number is already recorded.")

    amount = Decimal(
        str(total_amount if total_amount is not None else quotation.total_amount)
    )
    if amount < 0:
        raise WorkflowError("The order amount cannot be negative.")
    if amount != quotation.total_amount and not (amount_override_reason or "").strip():
        raise WorkflowError("A reason is required when overriding the quotation total.")
    need = purchase_request.material_need
    ordered_quantity = purchase_request.quantity_requested or need.quantity

    purchase_order = PurchaseOrder.objects.create(
        reference=next_reference("PO"),
        purchase_request=purchase_request,
        quotation=quotation,
        revision_of=revision_of,
        revision_number=((revision_of.revision_number or 1) + 1) if revision_of else 1,
        revision_reason=(revision_reason or "").strip(),
        supplier=quotation.supplier,
        sap_po_number=(sap_po_number or "").strip(),
        quantity_ordered=ordered_quantity,
        unit_price=quotation.unit_price,
        currency=quotation.currency or "USD",
        total_amount=amount,
        status=PurchaseOrder.Status.SITE_REVIEW,
        created_by=actor,
    )
    record_audit(
        actor,
        "orders",
        purchase_order.reference,
        "PO created and sent for first review",
        new_status=PurchaseOrder.Status.SITE_REVIEW,
        event="order.submitted",
        object_type="PurchaseOrder",
        object_id=purchase_order.pk,
        details=(
            f"request={purchase_request.reference}; quotation={quotation.reference}; "
            f"amount_override={amount != quotation.total_amount}"
        ),
    )
    notify_roles(
        ["procurement-site-lead"],
        title=f"Order {purchase_order.reference} awaits first review",
        body=f"Supplier: {purchase_order.supplier}. Amount: {purchase_order.total_amount} {purchase_order.currency}.",
        url=reverse("need_detail", args=["orders", purchase_order.reference]),
        severity="warning",
        dedupe_key=f"po-review:{purchase_order.pk}",
    )
    return purchase_order


@transaction.atomic
def review_purchase_order(actor, *, purchase_order, decision, notes=""):
    _require(actor, "review_po")
    purchase_order = PurchaseOrder.objects.select_for_update().get(
        pk=purchase_order.pk
    )
    if purchase_order.status != PurchaseOrder.Status.SITE_REVIEW:
        raise WorkflowError("This order is not awaiting first-stage review.")
    if purchase_order.created_by_id == actor.id:
        raise WorkflowError("The order creator cannot perform the first review.")
    if decision not in {"endorse", "return"}:
        raise WorkflowError("Unsupported first-stage review decision.")
    if decision == "return":
        notes = _required(notes, "A reason is required when returning an order.")

    old_status = purchase_order.status
    before = {
        "status": old_status,
        "reviewed_by": purchase_order.reviewed_by_id,
        "review_notes": purchase_order.review_notes,
    }
    purchase_order.reviewed_by = actor
    purchase_order.reviewed_at = timezone.now()
    purchase_order.review_notes = (notes or "").strip()
    if decision == "endorse":
        purchase_order.status = PurchaseOrder.Status.STRATEGIC_APPROVAL
    else:
        purchase_order.status = PurchaseOrder.Status.DRAFT
        # A returned order has no current review attribution. The audit row
        # keeps the history; the record must not look reviewed.
        purchase_order.reviewed_by = None
        purchase_order.reviewed_at = None
    purchase_order.save(
        update_fields=[
            "status",
            "reviewed_by",
            "reviewed_at",
            "review_notes",
            "updated_at",
        ]
    )
    record_audit(
        actor,
        "orders",
        purchase_order.reference,
        "Site Lead review",
        old_status=old_status,
        new_status=purchase_order.status,
        event="order.site_reviewed",
        object_type="PurchaseOrder",
        object_id=purchase_order.pk,
        before=before,
        after={
            "status": purchase_order.status,
            "reviewed_by": purchase_order.reviewed_by_id,
            "review_notes": purchase_order.review_notes,
        },
        details=(notes or "").strip(),
    )
    notify_roles(
        (
            ["procurement-specialist"]
            if decision == "return"
            else ["procurement-strategic-lead"]
        ),
        title=(
            f"Order {purchase_order.reference} returned for revision"
            if decision == "return"
            else f"Order {purchase_order.reference} awaits final approval"
        ),
        body=(notes or "").strip(),
        url=reverse("need_detail", args=["orders", purchase_order.reference]),
        severity="warning" if decision == "return" else "info",
        dedupe_key=f"po-review-decision:{purchase_order.pk}:{decision}",
    )
    return purchase_order


@transaction.atomic
def resubmit_purchase_order(actor, *, purchase_order):
    _require(actor, "record_po_reference")
    purchase_order = PurchaseOrder.objects.select_for_update().get(
        pk=purchase_order.pk
    )
    if purchase_order.status != PurchaseOrder.Status.DRAFT:
        raise WorkflowError("Only a returned draft order can be resubmitted.")
    old_status = purchase_order.status
    purchase_order.status = PurchaseOrder.Status.SITE_REVIEW
    purchase_order.reviewed_by = None
    purchase_order.reviewed_at = None
    purchase_order.review_notes = ""
    purchase_order.save(
        update_fields=[
            "status",
            "reviewed_by",
            "reviewed_at",
            "review_notes",
            "updated_at",
        ]
    )
    record_audit(
        actor,
        "orders",
        purchase_order.reference,
        "PO resubmitted for first review",
        old_status=old_status,
        new_status=purchase_order.status,
        event="order.resubmitted",
        object_type="PurchaseOrder",
        object_id=purchase_order.pk,
    )
    return purchase_order


@transaction.atomic
def approve_purchase_order(actor, *, purchase_order, decision, notes=""):
    _require(actor, "approve_po")
    purchase_order = PurchaseOrder.objects.select_for_update().get(
        pk=purchase_order.pk
    )
    if purchase_order.status != PurchaseOrder.Status.STRATEGIC_APPROVAL:
        raise WorkflowError("This order is not awaiting final approval.")
    if purchase_order.created_by_id == actor.id:
        raise WorkflowError("The order creator cannot give final approval.")
    if purchase_order.reviewed_by_id == actor.id:
        raise WorkflowError("The first reviewer cannot also give final approval.")
    if decision not in {PurchaseOrder.Status.APPROVED, PurchaseOrder.Status.REJECTED}:
        raise WorkflowError("Unsupported final approval decision.")
    if decision == PurchaseOrder.Status.REJECTED:
        notes = _required(notes, "A reason is required when rejecting an order.")

    checks = compliance.run_checks(actor, stage="order", obj=purchase_order)
    if decision == PurchaseOrder.Status.APPROVED:
        compliance.assert_clear(checks)

    old_status = purchase_order.status

    before = {"status": old_status, "approval_notes": purchase_order.approval_notes}
    purchase_order.status = decision
    purchase_order.approved_by = actor
    purchase_order.approved_at = timezone.now()
    purchase_order.approval_notes = (notes or "").strip()
    purchase_order.save(
        update_fields=[
            "status",
            "approved_by",
            "approved_at",
            "approval_notes",
            "updated_at",
        ]
    )
    if decision == PurchaseOrder.Status.APPROVED:
        try:
            _reserve_stock(
                actor,
                material_need=purchase_order.purchase_request.material_need,
                quantity=purchase_order.quantity_ordered
                or purchase_order.purchase_request.material_need.quantity,
            )
        except WorkflowError as error:
            notify_roles(
                ["procurement-specialist"],
                title=f"Stock reservation failed for {purchase_order.reference}",
                body=str(error),
                url=reverse(
                    "need_detail", args=["orders", purchase_order.reference]
                ),
                severity="warning",
                dedupe_key=f"po-reservation-failed:{purchase_order.pk}",
            )
        enqueue_sap_posting(

            actor,
            kind=SapPosting.Kind.PO,
            obj=purchase_order,
            payload={
                "reference": purchase_order.reference,
                "supplier": purchase_order.supplier.code,
                "total_amount": str(purchase_order.total_amount),
                "currency": purchase_order.currency,
            },
        )
    record_audit(
        actor,
        "orders",
        purchase_order.reference,
        "Strategic Lead decision",
        old_status=old_status,
        new_status=decision,
        event="order.strategic_decided",
        object_type="PurchaseOrder",
        object_id=purchase_order.pk,
        before=before,
        after={"status": decision, "approval_notes": purchase_order.approval_notes},
        details=(notes or "").strip(),
    )
    notify_roles(
        ["procurement-specialist", "enduser-maintenance-lead"],
        title=f"Order {purchase_order.reference} {purchase_order.get_status_display().lower()}",
        body=(notes or "").strip(),
        url=reverse("need_detail", args=["orders", purchase_order.reference]),
        severity="info" if decision == PurchaseOrder.Status.APPROVED else "warning",
        dedupe_key=f"po-decision:{purchase_order.pk}:{decision}",
    )
    return purchase_order


# ---------------------------------------------------------------------------
# Deliveries / goods receipts and stock
# ---------------------------------------------------------------------------

def _move_stock(
    actor,
    *,
    material,
    delta,
    reason,
    note="",
    delivery=None,
    issue=None,
    batch=None,
    reservation=None,
    adjustment=None,
    reversal_of=None,
):
    delta = Decimal(str(delta))
    if delta == 0:
        raise WorkflowError("Stock movement cannot be zero.")
    material.stock_on_hand = material.stock_on_hand + delta
    if material.stock_on_hand < 0:
        raise WorkflowError("This movement would make stock negative.")
    material.save(update_fields=["stock_on_hand"])
    return StockMovement.objects.create(
        material=material,
        delta=delta,
        reason=reason,
        note=(note or "").strip(),
        delivery=delivery,
        issue=issue,
        batch=batch,
        reservation=reservation,
        adjustment=adjustment,
        reversal_of=reversal_of,
        actor=actor,
    )



def _nonnegative_quantity(value, unit):
    try:
        quantity = Decimal(str(value))
    except (ArithmeticError, ValueError):
        raise WorkflowError("Enter a valid quantity.") from None
    if quantity < 0:
        raise WorkflowError("Quantity cannot be negative.")
    error = quantity_precision_error(quantity, unit)
    if error:
        raise WorkflowError(error)
    return quantity


def _net_accepted(purchase_order):
    total = Decimal("0")
    for delivery in purchase_order.deliveries.exclude(
        status=Delivery.Status.REJECTED
    ):
        total += delivery.quantity_accepted - delivery.quantity_returned
    return max(total, Decimal("0"))


def _recompute_order_delivery_status(purchase_order):
    ordered = purchase_order.quantity_ordered or purchase_order.purchase_request.material_need.quantity
    accepted = _net_accepted(purchase_order)
    old_status = purchase_order.status
    if ordered > 0 and accepted >= ordered:
        purchase_order.status = PurchaseOrder.Status.DELIVERED
        purchase_order.delivered_at = purchase_order.delivered_at or timezone.now()
    elif accepted > 0:
        purchase_order.status = PurchaseOrder.Status.PARTIALLY_DELIVERED
    elif old_status in {
        PurchaseOrder.Status.DELIVERED,
        PurchaseOrder.Status.PARTIALLY_DELIVERED,
    }:
        purchase_order.status = PurchaseOrder.Status.APPROVED
        purchase_order.delivered_at = None
    purchase_order.save(update_fields=["status", "delivered_at", "updated_at"])
    return old_status


@transaction.atomic
def record_delivery(
    actor,
    *,
    purchase_order,
    quantity_received,
    delivery_date,
    gr_reference="",
    remarks="",
):
    _require(actor, "record_delivery")
    purchase_order = PurchaseOrder.objects.select_for_update().select_related(
        "purchase_request__material_need__material"
    ).get(pk=purchase_order.pk)
    if purchase_order.status not in {
        PurchaseOrder.Status.APPROVED,
        PurchaseOrder.Status.PARTIALLY_DELIVERED,
    }:
        raise WorkflowError("Deliveries can only be recorded against an approved order.")

    need = purchase_order.purchase_request.material_need
    unit = need.unit or need.material.unit
    quantity = _movement_quantity(quantity_received, unit)
    ordered = purchase_order.quantity_ordered or need.quantity
    already = Decimal("0")
    for delivery in purchase_order.deliveries.all():
        if delivery.status == Delivery.Status.PENDING_INSPECTION:
            already += delivery.quantity_received
        elif delivery.status in {
            Delivery.Status.ACCEPTED,
            Delivery.Status.PARTIALLY_ACCEPTED,
            Delivery.Status.RETURNED,
        }:
            already += max(
                delivery.quantity_accepted - delivery.quantity_returned,
                Decimal("0"),
            )
        # Fully rejected deliveries do not occupy ordered quantity, so a
        # replacement delivery can be recorded for the rejected units.
    if already + quantity > ordered:
        raise WorkflowError(
            f"Delivery exceeds the ordered quantity of {ordered} {unit}."
        )
    gr_reference = (gr_reference or "").strip()
    if gr_reference and purchase_order.deliveries.filter(
        sap_gr_number=gr_reference
    ).exists():
        raise WorkflowError("That GR reference has already been recorded for this order.")

    delivery = Delivery.objects.create(
        reference=next_reference("DR"),
        purchase_order=purchase_order,
        quantity_received=quantity,
        delivery_date=delivery_date,
        sap_gr_number=gr_reference,
        gr_deferred=not gr_reference,
        remarks=(remarks or "").strip(),
        received_by=actor,
        status=Delivery.Status.PENDING_INSPECTION,
    )
    record_audit(
        actor,
        "deliveries",
        delivery.reference,
        "Delivery recorded",
        new_status=Delivery.Status.PENDING_INSPECTION,
        event="delivery.recorded",
        object_type="Delivery",
        object_id=delivery.pk,
        details=(
            f"order={purchase_order.reference}; quantity={quantity}; "
            f"stock not posted until acceptance; gr_deferred={delivery.gr_deferred}; "
            f"dispatch_status={purchase_order.dispatch_status}"
        ),
        severity=(
            "warning"
            if purchase_order.dispatch_status not in {"sent", "acknowledged"}
            else "info"
        ),
    )
    notify_roles(
        ["stockroom-lead"],
        title=f"Delivery {delivery.reference} awaits inspection",
        body=f"Received against {purchase_order.reference}. Stock is not posted yet.",
        url=reverse("need_detail", args=["deliveries", delivery.reference]),
        severity="warning",
        dedupe_key=f"delivery-pending:{delivery.pk}",
    )
    return delivery


@transaction.atomic
def accept_delivery(
    actor,
    *,
    delivery,
    quantity_accepted=None,
    quantity_rejected=0,
    gr_reference="",
    batch_number="",
    expiry_date=None,
    notes="",
):
    _require(actor, "inspect_delivery")
    delivery = Delivery.objects.select_for_update().select_related(
        "purchase_order__purchase_request__material_need__material"
    ).get(pk=delivery.pk)
    if delivery.status != Delivery.Status.PENDING_INSPECTION:
        raise WorkflowError("This delivery is not awaiting inspection.")
    if delivery.received_by_id == actor.id:
        raise WorkflowError("The person who recorded the delivery cannot inspect it.")
    need = delivery.purchase_order.purchase_request.material_need
    unit = need.unit or need.material.unit
    received = delivery.quantity_received
    accepted = (
        received
        if quantity_accepted is None
        else _nonnegative_quantity(quantity_accepted, unit)
    )
    rejected = _nonnegative_quantity(quantity_rejected, unit)
    if accepted + rejected != received:
        raise WorkflowError(
            "Accepted plus rejected quantity must equal the received quantity."
        )
    if accepted <= 0:
        raise WorkflowError("Use reject delivery when no quantity is accepted.")

    material = Material.objects.select_for_update().get(pk=need.material_id)
    batch = None
    if material.tracks_batch:
        batch_number = _required(batch_number, "Batch number is required for this material.")
        if material.shelf_life_days and expiry_date is None:
            raise WorkflowError("Expiry date is required for this material.")
    if batch_number:
        batch, _created = MaterialBatch.objects.select_for_update().get_or_create(
            material=material,
            batch_number=batch_number.strip(),
            defaults={
                "expiry_date": expiry_date,
                "delivery": delivery,
                "quantity_on_hand": Decimal("0"),
            },
        )
        if batch.expiry_date is None and expiry_date is not None:
            batch.expiry_date = expiry_date
        batch.quantity_on_hand += accepted
        batch.status = MaterialBatch.Status.ACTIVE
        batch.save(
            update_fields=["quantity_on_hand", "expiry_date", "status"]
        )
    _move_stock(
        actor,
        material=material,
        delta=accepted,
        reason=StockMovement.Reason.DELIVERY_RECEIPT,
        note=f"GR reference: {gr_reference or delivery.sap_gr_number or 'not supplied'}",
        delivery=delivery,
        batch=batch,
    )
    delivery.quantity_accepted = accepted
    delivery.quantity_rejected = rejected
    delivery.status = (
        Delivery.Status.PARTIALLY_ACCEPTED
        if rejected > 0
        else Delivery.Status.ACCEPTED
    )
    delivery.inspected_by = actor
    delivery.inspected_at = timezone.now()
    delivery.accepted_at = timezone.now()
    delivery.inspection_notes = (notes or "").strip()
    if gr_reference:
        delivery.sap_gr_number = gr_reference.strip()
    delivery.gr_deferred = not bool(delivery.sap_gr_number)
    if batch_number:
        delivery.batch_number = batch_number.strip()
    if expiry_date is not None:
        delivery.expiry_date = expiry_date
    delivery.save(
        update_fields=[
            "quantity_accepted",
            "quantity_rejected",
            "status",
            "inspected_by",
            "inspected_at",
            "accepted_at",
            "inspection_notes",
            "sap_gr_number",
            "gr_deferred",
            "batch_number",
            "expiry_date",
        ]
    )
    _recompute_order_delivery_status(delivery.purchase_order)
    enqueue_sap_posting(
        actor,
        kind=SapPosting.Kind.GR,
        obj=delivery,
        payload={
            "reference": delivery.reference,
            "order": delivery.purchase_order.reference,
            "accepted_quantity": str(accepted),
            "gr_reference": delivery.sap_gr_number,
        },
    )
    record_audit(
        actor,
        "deliveries",
        delivery.reference,
        "Delivery accepted",
        new_status=delivery.status,
        event="delivery.accepted",
        object_type="Delivery",
        object_id=delivery.pk,
        details=f"accepted={accepted}; rejected={rejected}; GR={delivery.sap_gr_number or 'deferred'}",
    )
    if accepted > 0:
        StockAllocation.objects.get_or_create(
            delivery=delivery,
            material_need=need,
            defaults={"quantity": accepted, "created_by": actor},
        )
    notify_roles(
        ["procurement-specialist"],
        title=f"Delivery {delivery.reference} accepted",
        body=f"Accepted {accepted}, rejected {rejected} against {delivery.purchase_order.reference}.",
        url=reverse("need_detail", args=["deliveries", delivery.reference]),
        severity="info",
        dedupe_key=f"delivery-accepted:{delivery.pk}",
    )
    notify_roles(
        ["enduser-maintenance-lead", "pr-creator"],
        title=f"Stock received for {delivery.purchase_order.reference}",
        body=f"Accepted {accepted}, rejected {rejected}. The linked need is ready for issue.",
        url=reverse("need_detail", args=["deliveries", delivery.reference]),
        severity="info",
        dedupe_key=f"delivery-ready:{delivery.pk}",
    )
    return delivery


@transaction.atomic
def reject_delivery(actor, *, delivery, reason):
    _require(actor, "inspect_delivery")
    delivery = Delivery.objects.select_for_update().get(pk=delivery.pk)
    if delivery.status != Delivery.Status.PENDING_INSPECTION:
        raise WorkflowError("This delivery is not awaiting inspection.")
    if delivery.received_by_id == actor.id:
        raise WorkflowError("The person who recorded the delivery cannot inspect it.")
    reason = _required(reason, "A rejection reason is required.")
    delivery.status = Delivery.Status.REJECTED
    delivery.quantity_rejected = delivery.quantity_received
    delivery.quantity_accepted = Decimal("0")
    delivery.inspected_by = actor
    delivery.inspected_at = timezone.now()
    delivery.rejected_at = timezone.now()
    delivery.inspection_notes = reason
    delivery.save(
        update_fields=[
            "status",
            "quantity_rejected",
            "quantity_accepted",
            "inspected_by",
            "inspected_at",
            "rejected_at",
            "inspection_notes",
        ]
    )
    record_audit(
        actor,
        "deliveries",
        delivery.reference,
        "Delivery rejected",
        new_status=Delivery.Status.REJECTED,
        event="delivery.rejected",
        object_type="Delivery",
        object_id=delivery.pk,
        details=reason,
    )
    notify_roles(
        ["procurement-specialist"],
        title=f"Delivery {delivery.reference} rejected",
        body=reason,
        url=reverse("need_detail", args=["deliveries", delivery.reference]),
        severity="critical",
        dedupe_key=f"delivery-rejected:{delivery.pk}",
    )
    return delivery


@transaction.atomic
def return_delivery(actor, *, delivery, quantity, reason):
    _require(actor, "return_delivery")
    delivery = Delivery.objects.select_for_update().select_related(
        "purchase_order__purchase_request__material_need__material"
    ).get(pk=delivery.pk)
    if delivery.status not in {
        Delivery.Status.ACCEPTED,
        Delivery.Status.PARTIALLY_ACCEPTED,
    }:
        raise WorkflowError("Only an accepted delivery can be returned.")
    need = delivery.purchase_order.purchase_request.material_need
    unit = need.unit or need.material.unit
    quantity = _movement_quantity(quantity, unit)
    remaining = delivery.quantity_accepted - delivery.quantity_returned
    if quantity > remaining:
        raise WorkflowError("Return quantity exceeds the accepted quantity.")
    reason = _required(reason, "A return reason is required.")
    material = Material.objects.select_for_update().get(pk=need.material_id)
    batch = None
    if delivery.batch_number:
        batch = (
            MaterialBatch.objects.select_for_update()
            .filter(
                material=material,
                batch_number=delivery.batch_number,
                status__in=[
                    MaterialBatch.Status.ACTIVE,
                    MaterialBatch.Status.DEPLETED,
                ],
            )
            .first()
        )
        if batch is not None:
            if batch.quantity_on_hand < quantity:
                raise WorkflowError(
                    "The original batch does not have enough quantity for this return."
                )
            batch.quantity_on_hand -= quantity
            if batch.quantity_on_hand <= 0:
                batch.status = MaterialBatch.Status.DEPLETED
            batch.save(update_fields=["quantity_on_hand", "status"])
    _move_stock(
        actor,
        material=material,
        delta=-quantity,
        reason=StockMovement.Reason.RETURN,
        note=f"Return to supplier: {reason}",
        delivery=delivery,
        batch=batch,
    )
    delivery.quantity_returned += quantity
    delivery.returned_at = timezone.now()
    delivery.return_reason = reason
    if delivery.quantity_returned >= delivery.quantity_accepted:
        delivery.status = Delivery.Status.RETURNED
    delivery.save(
        update_fields=[
            "quantity_returned",
            "returned_at",
            "return_reason",
            "status",
        ]
    )
    _recompute_order_delivery_status(delivery.purchase_order)
    record_audit(
        actor,
        "deliveries",
        delivery.reference,
        "Delivery returned to supplier",
        new_status=delivery.status,
        event="delivery.returned",
        object_type="Delivery",
        object_id=delivery.pk,
        details=f"quantity={quantity}; reason={reason}",
    )
    enqueue_sap_posting(
        actor,
        kind=SapPosting.Kind.REVERSAL,
        obj=delivery,
        payload={
            "reference": delivery.reference,
            "quantity": str(quantity),
            "reason": reason,
        },
    )
    return delivery


@transaction.atomic
def record_rejection_disposition(actor, *, delivery, disposition, notes=""):
    _require(actor, "inspect_delivery")
    delivery = Delivery.objects.select_for_update().get(pk=delivery.pk)
    if delivery.status not in {
        Delivery.Status.PARTIALLY_ACCEPTED,
        Delivery.Status.REJECTED,
    }:
        raise WorkflowError("This delivery has no rejected quantity to disposition.")
    if delivery.quantity_rejected <= 0:
        raise WorkflowError("This delivery has no rejected quantity to disposition.")
    if disposition not in Delivery.RejectionDisposition.values:
        raise WorkflowError("Unsupported rejection disposition.")
    delivery.rejection_disposition = disposition
    delivery.rejection_disposition_notes = (notes or "").strip()
    delivery.rejection_disposition_at = timezone.now()
    delivery.rejection_disposition_by = actor
    delivery.save(
        update_fields=[
            "rejection_disposition",
            "rejection_disposition_notes",
            "rejection_disposition_at",
            "rejection_disposition_by",
        ]
    )
    record_audit(
        actor,
        "deliveries",
        delivery.reference,
        "Rejected quantity disposition recorded",
        event="delivery.rejection_disposition",
        object_type="Delivery",
        object_id=delivery.pk,
        details=(
            f"quantity={delivery.quantity_rejected}; disposition={disposition}; "
            f"{delivery.rejection_disposition_notes}"
        ),
    )
    return delivery


@transaction.atomic
def adjust_stock(actor, *, material, delta, reason, note=""):
    _require(actor, "manage_stock")
    material = Material.objects.select_for_update().get(pk=material.pk)
    delta = _movement_quantity(delta, material.unit, allow_negative=True)
    reason = _required(reason, "A reason is required for a stock adjustment.")
    movement = _move_stock(
        actor,
        material=material,
        delta=delta,
        reason=StockMovement.Reason.ADJUSTMENT,
        note=reason if not note else f"{reason}: {note}",
    )
    record_audit(
        actor,
        "stock",
        material.code,
        "Stock adjusted",
        event="stock.adjusted",
        object_type="Material",
        object_id=material.pk,
        details=f"delta={delta}; reason={reason}",
    )
    return movement


@transaction.atomic
def request_stock_adjustment(actor, *, material, delta, reason_code, note="", batch=None):
    _require(actor, "manage_stock")
    material = Material.objects.select_for_update().get(pk=material.pk)
    delta = _movement_quantity(delta, material.unit, allow_negative=True)
    reason_code = _required(reason_code, "Select a reason code.")
    if material.tracks_batch:
        if batch is None:
            raise WorkflowError("Select the batch for this tracked material.")
        if batch.material_id != material.id:
            raise WorkflowError("The batch does not belong to this material.")
    threshold = Decimal(str(setting("STOCK_ADJUSTMENT_THRESHOLD")))
    adjustment = StockAdjustment.objects.create(
        material=material,
        batch=batch,
        delta=delta,
        reason_code=reason_code,
        note=(note or "").strip(),
        status=StockAdjustment.Status.PENDING,
        threshold_snapshot=threshold,
        requested_by=actor,
    )
    record_audit(
        actor,
        "stock",
        material.code,
        "Stock adjustment requested",
        event="stock.adjustment_requested",
        object_type="StockAdjustment",
        object_id=adjustment.pk,
        details=f"delta={delta}; reason={reason_code}; threshold={threshold}",
    )
    if abs(delta) <= threshold:
        adjustment.status = StockAdjustment.Status.APPROVED
        adjustment.decision_notes = "Auto-approved within the configured threshold."
        adjustment.save(update_fields=["status", "decision_notes"])
        record_audit(
            actor,
            "stock",
            material.code,
            "Stock adjustment auto-approved",
            event="stock.adjustment_auto_approved",
            object_type="StockAdjustment",
            object_id=adjustment.pk,
            details=f"delta={delta}; threshold={threshold}",
        )
        adjustment = post_stock_adjustment(actor, adjustment=adjustment)
    return adjustment


@transaction.atomic
def decide_stock_adjustment(actor, *, adjustment, decision, notes=""):
    _require(actor, "approve_stock_adjustment")
    adjustment = StockAdjustment.objects.select_for_update().get(pk=adjustment.pk)
    if adjustment.status != StockAdjustment.Status.PENDING:
        raise WorkflowError("This adjustment is not awaiting a decision.")
    if adjustment.requested_by_id == actor.id:
        raise WorkflowError("The requester cannot approve their own adjustment.")
    if decision not in {
        StockAdjustment.Status.APPROVED,
        StockAdjustment.Status.REJECTED,
    }:
        raise WorkflowError("Unsupported adjustment decision.")
    if decision == StockAdjustment.Status.REJECTED:
        notes = _required(notes, "A rejection reason is required.")
    adjustment.status = decision
    adjustment.decided_by = actor
    adjustment.decided_at = timezone.now()
    adjustment.decision_notes = (notes or "").strip()
    adjustment.save(
        update_fields=["status", "decided_by", "decided_at", "decision_notes"]
    )
    record_audit(
        actor,
        "stock",
        adjustment.material.code,
        "Stock adjustment decided",
        new_status=decision,
        event="stock.adjustment_approved"
        if decision == StockAdjustment.Status.APPROVED
        else "stock.adjustment_rejected",
        object_type="StockAdjustment",
        object_id=adjustment.pk,
        details=(notes or "").strip(),
    )
    return adjustment


@transaction.atomic
def post_stock_adjustment(actor, *, adjustment):
    _require(actor, "manage_stock")
    adjustment = StockAdjustment.objects.select_for_update().select_related(
        "material", "batch"
    ).get(pk=adjustment.pk)
    if adjustment.status != StockAdjustment.Status.APPROVED:
        raise WorkflowError("Only an approved adjustment can be posted.")
    material = Material.objects.select_for_update().get(pk=adjustment.material_id)
    batch = adjustment.batch
    if batch is not None:
        batch = MaterialBatch.objects.select_for_update().get(pk=batch.pk)
        batch.quantity_on_hand += adjustment.delta
        if batch.quantity_on_hand < 0:
            raise WorkflowError("The batch does not have enough quantity for this adjustment.")
        if batch.quantity_on_hand == 0:
            batch.status = MaterialBatch.Status.DEPLETED
        elif batch.status == MaterialBatch.Status.DEPLETED:
            batch.status = MaterialBatch.Status.ACTIVE
        batch.save(update_fields=["quantity_on_hand", "status"])
    _move_stock(
        actor,
        material=material,
        delta=adjustment.delta,
        reason=StockMovement.Reason.ADJUSTMENT,
        note=f"{adjustment.reason_code}: {adjustment.note}".strip(": "),
        adjustment=adjustment,
        batch=batch,
    )
    adjustment.status = StockAdjustment.Status.POSTED
    adjustment.posted_by = actor
    adjustment.posted_at = timezone.now()
    adjustment.save(update_fields=["status", "posted_by", "posted_at"])
    record_audit(
        actor,
        "stock",
        material.code,
        "Stock adjustment posted",
        event="stock.adjustment_posted",
        object_type="StockAdjustment",
        object_id=adjustment.pk,
        details=f"delta={adjustment.delta}; reason={adjustment.reason_code}",
    )
    return adjustment



# ---------------------------------------------------------------------------
# Issues and end-user acknowledgement
# ---------------------------------------------------------------------------

@retry_on_lock
@transaction.atomic
def record_issue(actor, *, material, quantity, department=None, material_need=None):
    _require(actor, "record_issue")
    return _record_issue(
        actor,
        material=material,
        quantity=quantity,
        department=department,
        material_need=material_need,
    )


@transaction.atomic
def _record_issue(
    actor,
    *,
    material,
    quantity,
    department=None,
    material_need=None,
    allow_over_issue=False,
):
    material = Material.objects.select_for_update().get(pk=material.pk)
    quantity = _movement_quantity(quantity, material.unit)
    reservation = None

    if material_need is not None:
        material_need = MaterialNeed.objects.select_for_update().get(
            pk=material_need.pk
        )
        if material_need.status in {
            MaterialNeed.Status.CLOSED,
            MaterialNeed.Status.CANCELLED,
        }:
            raise WorkflowError("This material need is closed.")
        if material_need.material_id != material.id:
            raise WorkflowError("The issued material does not match the linked need.")
        if not allow_over_issue:
            issued = sum(
                (
                    slip.quantity_issued
                    for slip in material_need.issue_slips.exclude(
                        status=IssueSlip.Status.CANCELLED
                    )
                ),
                Decimal("0"),
            )
            if issued + quantity > material_need.quantity:
                raise WorkflowError(
                    "The issue exceeds the remaining quantity on the linked need."
                )
        department = material_need.department
        reservation = (
            StockReservation.objects.select_for_update()
            .filter(
                material_need=material_need,
                status=StockReservation.Status.ACTIVE,
            )
            .first()
        )
        if reservation is not None and quantity > reservation.quantity:
            raise WorkflowError(
                "The issue exceeds the active stock reservation for this need."
            )
    elif department is None:
        raise WorkflowError("Select a requesting department or linked material need.")
    else:
        reserved = (
            StockReservation.objects.filter(
                material=material,
                status=StockReservation.Status.ACTIVE,
            ).aggregate(total=Sum("quantity"))["total"]
            or Decimal("0")
        )
        available = material.stock_on_hand - reserved
        if quantity > available:
            raise WorkflowError(
                f"Only {available} {material.unit} is available after active reservations."
            )

    if material.stock_on_hand < quantity:
        raise WorkflowError(
            f"Not enough stock. On hand: {material.stock_on_hand} {material.unit}."
        )

    issue = IssueSlip.objects.create(
        reference=next_reference("IS"),
        material=material,
        material_need=material_need,
        department=department,
        quantity_issued=quantity,
        status=IssueSlip.Status.ISSUED,
        issued_by=actor,
    )

    if material.tracks_batch:
        remaining = quantity
        batches = list(
            material.batches.select_for_update()
            .filter(
                status=MaterialBatch.Status.ACTIVE,
                quantity_on_hand__gt=0,
            )
            .filter(Q(expiry_date__isnull=True) | Q(expiry_date__gte=timezone.localdate()))
            .order_by(F("expiry_date").asc(nulls_last=True), "created_at", "id")
        )
        if sum((batch.quantity_on_hand for batch in batches), Decimal("0")) < quantity:
            raise WorkflowError("No valid batch has enough stock for this issue.")
        for batch in batches:
            if remaining <= 0:
                break
            take = min(batch.quantity_on_hand, remaining)
            batch.quantity_on_hand -= take
            if batch.quantity_on_hand <= 0:
                batch.status = MaterialBatch.Status.DEPLETED
            batch.save(update_fields=["quantity_on_hand", "status"])
            _move_stock(
                actor,
                material=material,
                delta=-take,
                reason=StockMovement.Reason.ISSUE,
                note=f"Issued to {department}; batch {batch.batch_number}",
                issue=issue,
                batch=batch,
                reservation=reservation,
            )
            remaining -= take
    else:
        _move_stock(
            actor,
            material=material,
            delta=-quantity,
            reason=StockMovement.Reason.ISSUE,
            note=f"Issued to {department}",
            issue=issue,
            reservation=reservation,
        )

    if reservation is not None:
        if quantity >= reservation.quantity:
            reservation.status = StockReservation.Status.FULFILLED
            reservation.save(update_fields=["status"])
        else:
            reservation.quantity -= quantity
            reservation.save(update_fields=["quantity"])

    enqueue_sap_posting(
        actor,
        kind=SapPosting.Kind.GI,
        obj=issue,
        payload={
            "reference": issue.reference,
            "material": material.code,
            "quantity": str(quantity),
            "department": department.code,
        },
    )
    record_audit(
        actor,
        "issues",
        issue.reference,
        "Issue slip created",
        new_status=IssueSlip.Status.ISSUED,
        event="issue.created",
        object_type="IssueSlip",
        object_id=issue.pk,
        details=f"material={material.code}; quantity={quantity}; department={department.code}",
    )
    return issue



@transaction.atomic
def acknowledge_issue(actor, *, issue, decision, remark="", quantity_disputed=None):
    if not (
        has_capability(actor, "acknowledge_issue")
        or has_capability(actor, "manage_stock")
        or has_capability(actor, "resolve_issue_dispute")
    ):
        raise WorkflowError("You do not have permission to acknowledge this issue.")
    issue = IssueSlip.objects.select_for_update().get(pk=issue.pk)
    if issue.status != IssueSlip.Status.ISSUED:
        raise WorkflowError("This issue is not awaiting acknowledgement.")
    if issue.material_need is not None:
        need = issue.material_need
        profile = getattr(actor, "profile", None)
        same_department = bool(
            profile
            and issue.department_id
            and profile.department_id == issue.department_id
        )
        allowed = need.created_by_id == actor.id or (
            has_capability(actor, "resolve_issue_dispute") and same_department
        )
    else:
        profile = getattr(actor, "profile", None)
        same_department = bool(
            profile
            and issue.department_id
            and profile.department_id == issue.department_id
        )
        allowed = (
            has_capability(actor, "acknowledge_issue") and same_department
        ) or has_capability(actor, "manage_stock") or has_capability(
            actor, "resolve_issue_dispute"
        )
    if not allowed:
        raise WorkflowError(
            "Only the requester, their department delegate, or the stockroom can acknowledge this issue."
        )
    if decision not in {"accept", "flag"}:
        raise WorkflowError("Unsupported acknowledgement decision.")
    disputed_quantity = Decimal("0")
    if decision == "flag":
        remark = _required(remark, "Describe the condition issue.")
        disputed_quantity = (
            issue.quantity_issued
            if quantity_disputed in (None, "")
            else _nonnegative_quantity(quantity_disputed, issue.material.unit)
        )
        if disputed_quantity <= 0 or disputed_quantity > issue.quantity_issued:
            raise WorkflowError(
                "Disputed quantity must be greater than zero and no more than the issued quantity."
            )

    old_status = issue.status
    issue.acknowledged_by = actor
    issue.acknowledged_at = timezone.now()
    issue.condition_notes = (remark or "").strip()
    issue.quantity_disputed = disputed_quantity
    if decision == "flag":
        issue.status = IssueSlip.Status.DISPUTED
    else:
        issue.status = IssueSlip.Status.ACKNOWLEDGED
        if issue.material_need_id:
            need = MaterialNeed.objects.select_for_update().get(pk=issue.material_need_id)
            acknowledged = (
                IssueSlip.objects.filter(
                    material_need=need,
                    status=IssueSlip.Status.ACKNOWLEDGED,
                )
                .exclude(pk=issue.pk)
                .aggregate(total=Sum("quantity_issued"))["total"]
                or Decimal("0")
            ) + issue.quantity_issued
            if acknowledged >= need.quantity:
                need.status = MaterialNeed.Status.CLOSED
                need.closed_by = actor
                need.closed_at = timezone.now()
                need.close_reason = "Auto-closed after full issue acknowledgement."
                need.save(
                    update_fields=[
                        "status",
                        "closed_by",
                        "closed_at",
                        "close_reason",
                        "updated_at",
                    ]
                )
            else:
                need.status = MaterialNeed.Status.PARTIALLY_ISSUED
                need.save(update_fields=["status", "updated_at"])
    issue.save(
        update_fields=[
            "status",
            "acknowledged_by",
            "acknowledged_at",
            "condition_notes",
            "quantity_disputed",
        ]
    )
    record_audit(
        actor,
        "issues",
        issue.reference,
        "Issue disputed" if decision == "flag" else "Issue acknowledged",
        old_status=old_status,
        new_status=issue.status,
        event="issue.disputed" if decision == "flag" else "issue.acknowledged",
        object_type="IssueSlip",
        object_id=issue.pk,
        details=(remark or "").strip(),
    )
    if decision == "flag":
        notify_roles(
            ["stockroom-lead"],
            title=f"Issue {issue.reference} disputed",
            body=(remark or "").strip(),
            url=reverse("need_detail", args=["issues", issue.reference]),
            severity="critical",
            dedupe_key=f"issue-disputed:{issue.pk}",
        )
    return issue


@transaction.atomic
def resolve_issue_dispute(actor, *, issue, resolution, notes=""):
    _require(actor, "resolve_issue_dispute")
    issue = IssueSlip.objects.select_for_update().select_related("material").get(
        pk=issue.pk
    )
    if issue.status != IssueSlip.Status.DISPUTED:
        raise WorkflowError("This issue is not disputed.")
    if resolution not in {"restocked", "replaced", "written_off", "accepted"}:
        raise WorkflowError("Unsupported dispute resolution.")
    notes = _required(notes, "Describe the resolution.")
    resolved_quantity = issue.quantity_disputed or issue.quantity_issued
    material = Material.objects.select_for_update().get(pk=issue.material_id)
    replacement = None
    if resolution == "restocked":
        remaining = resolved_quantity
        batched = list(
            issue.stock_movements.filter(batch__isnull=False, delta__lt=0)
            .select_related("batch")
            .order_by("id")
        )
        for movement in batched:
            if remaining <= 0:
                break
            take = min(-movement.delta, remaining)
            batch = movement.batch
            if batch is not None:
                batch.quantity_on_hand += take
                if batch.status == MaterialBatch.Status.DEPLETED:
                    batch.status = MaterialBatch.Status.ACTIVE
                batch.save(update_fields=["quantity_on_hand", "status"])
            _move_stock(
                actor,
                material=material,
                delta=take,
                reason=StockMovement.Reason.RETURN,
                note=f"Dispute restock: {notes}",
                issue=issue,
                batch=batch,
            )
            remaining -= take
        if remaining > 0:
            _move_stock(
                actor,
                material=material,
                delta=remaining,
                reason=StockMovement.Reason.RETURN,
                note=f"Dispute restock: {notes}",
                issue=issue,
            )
    elif resolution == "written_off":
        record_audit(
            actor,
            "issues",
            issue.reference,
            "Issue written off",
            event="issue.written_off",
            object_type="IssueSlip",
            object_id=issue.pk,
            severity="warning",
            details=f"quantity={resolved_quantity}; {notes}",
        )
    elif resolution == "replaced":
        replacement = _record_issue(
            actor,
            material=material,
            quantity=resolved_quantity,
            department=issue.department,
            material_need=issue.material_need,
            allow_over_issue=True,
        )
    issue.status = IssueSlip.Status.RESOLVED
    issue.resolution = resolution
    issue.resolution_notes = notes
    issue.resolved_by = actor
    issue.resolved_at = timezone.now()
    issue.replacement_issue = replacement
    issue.save(
        update_fields=[
            "status",
            "resolution",
            "resolution_notes",
            "resolved_by",
            "resolved_at",
            "replacement_issue",
        ]
    )
    if issue.material_need_id:
        need = MaterialNeed.objects.select_for_update().get(
            pk=issue.material_need_id
        )
        if need.status not in {
            MaterialNeed.Status.CLOSED,
            MaterialNeed.Status.CANCELLED,
        }:
            need.status = MaterialNeed.Status.ISSUED
            need.save(update_fields=["status", "updated_at"])
    record_audit(
        actor,
        "issues",
        issue.reference,
        "Issue dispute resolved",
        new_status=IssueSlip.Status.RESOLVED,
        event="issue.resolved",
        object_type="IssueSlip",
        object_id=issue.pk,
        details=f"resolution={resolution}; {notes}",
    )
    return issue


@transaction.atomic
def cancel_issue(actor, *, issue, reason, restore_stock=True):
    _require(actor, "cancel_issue")
    issue = IssueSlip.objects.select_for_update().select_related("material").get(
        pk=issue.pk
    )
    if issue.status not in {IssueSlip.Status.ISSUED, IssueSlip.Status.DISPUTED}:
        raise WorkflowError("This issue cannot be cancelled in its current status.")
    reason = _required(reason, "A cancellation reason is required.")
    if restore_stock:
        material = Material.objects.select_for_update().get(pk=issue.material_id)
        movements = list(
            issue.stock_movements.filter(
                reason=StockMovement.Reason.ISSUE,
                delta__lt=0,
            )
            .select_related("batch")
            .order_by("id")
        )
        for movement in movements:
            quantity = -movement.delta
            batch = movement.batch
            if batch is not None:
                batch = MaterialBatch.objects.select_for_update().get(pk=batch.pk)
                batch.quantity_on_hand += quantity
                if batch.status == MaterialBatch.Status.DEPLETED:
                    batch.status = MaterialBatch.Status.ACTIVE
                batch.save(update_fields=["quantity_on_hand", "status"])
            _move_stock(
                actor,
                material=material,
                delta=quantity,
                reason=StockMovement.Reason.RETURN,
                note=f"Issue cancelled: {reason}",
                issue=issue,
                batch=batch,
            )
    issue.status = IssueSlip.Status.CANCELLED
    issue.cancel_reason = reason
    issue.cancelled_by = actor
    issue.cancelled_at = timezone.now()
    issue.save(
        update_fields=[
            "status",
            "cancel_reason",
            "cancelled_by",
            "cancelled_at",
        ]
    )
    record_audit(
        actor,
        "issues",
        issue.reference,
        "Issue cancelled",
        new_status=IssueSlip.Status.CANCELLED,
        event="issue.cancelled",
        object_type="IssueSlip",
        object_id=issue.pk,
        details=reason,
    )
    enqueue_sap_posting(
        actor,
        kind=SapPosting.Kind.REVERSAL,
        obj=issue,
        payload={"reference": issue.reference, "reason": reason},
    )
    return issue



# ---------------------------------------------------------------------------
# Invoices: DCT intake/handoff then Accounting review
# ---------------------------------------------------------------------------

@transaction.atomic
def log_invoice(
    actor,
    *,
    purchase_order,
    invoice_number,
    amount,
    remarks="",
    delivery=None,
    invoice_date=None,
    quantity_invoiced=None,
    currency="",
):
    _require(actor, "log_invoice")
    purchase_order = PurchaseOrder.objects.select_for_update().select_related(
        "supplier"
    ).get(pk=purchase_order.pk)
    if purchase_order.status not in {
        PurchaseOrder.Status.APPROVED,
        PurchaseOrder.Status.PARTIALLY_DELIVERED,
        PurchaseOrder.Status.DELIVERED,
    }:
        raise WorkflowError("Invoices can only be logged against an approved order.")
    amount = Decimal(str(amount))
    if amount < 0:
        raise WorkflowError("The invoice amount cannot be negative.")
    invoice_number = _required(invoice_number, "Enter the supplier invoice number.")
    if Invoice.objects.filter(
        supplier=purchase_order.supplier, invoice_number=invoice_number
    ).exists():
        raise WorkflowError("That supplier invoice number is already logged.")
    if delivery is not None:
        delivery = Delivery.objects.get(pk=delivery.pk)
        if delivery.purchase_order_id != purchase_order.id:
            raise WorkflowError("The selected delivery does not belong to this order.")
        if delivery.status not in {
            Delivery.Status.ACCEPTED,
            Delivery.Status.PARTIALLY_ACCEPTED,
        }:
            raise WorkflowError("The selected delivery has not been accepted.")

    invoice = Invoice.objects.create(
        reference=next_reference("INV"),
        purchase_order=purchase_order,
        supplier=purchase_order.supplier,
        delivery=delivery,
        invoice_number=invoice_number,
        invoice_date=invoice_date or timezone.localdate(),
        quantity_invoiced=(
            Decimal(str(quantity_invoiced))
            if quantity_invoiced is not None
            else (
                purchase_order.quantity_ordered
                or purchase_order.purchase_request.material_need.quantity
            )
        ),
        amount=amount,
        currency=(currency or purchase_order.currency or "USD"),
        status=Invoice.Status.LOGGED,
        remarks=(remarks or "").strip(),
        logged_by=actor,
    )
    record_audit(
        actor,
        "invoices",
        invoice.reference,
        "Invoice logged",
        new_status=Invoice.Status.LOGGED,
        event="invoice.logged",
        object_type="Invoice",
        object_id=invoice.pk,
        details=f"order={purchase_order.reference}; invoice_number={invoice.invoice_number}",
    )
    return invoice


@transaction.atomic
def correct_invoice(
    actor,
    *,
    invoice,
    invoice_number,
    amount,
    invoice_date=None,
    quantity_invoiced=None,
    remarks="",
):
    _require(actor, "log_invoice")
    invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
    if invoice.status not in {Invoice.Status.RETURNED, Invoice.Status.DISPUTED}:
        raise WorkflowError("Only a returned or disputed invoice can be corrected.")
    invoice_number = _required(invoice_number, "Enter the supplier invoice number.")
    if Invoice.objects.filter(
        supplier=invoice.supplier, invoice_number=invoice_number
    ).exclude(pk=invoice.pk).exists():
        raise WorkflowError("That supplier invoice number is already logged.")
    amount = Decimal(str(amount))
    if amount < 0:
        raise WorkflowError("The invoice amount cannot be negative.")
    old_status = invoice.status
    invoice.invoice_number = invoice_number
    invoice.amount = amount
    invoice.invoice_date = invoice_date or invoice.invoice_date
    if quantity_invoiced is not None:
        invoice.quantity_invoiced = Decimal(str(quantity_invoiced))
    invoice.remarks = (remarks or "").strip()
    invoice.status = Invoice.Status.LOGGED
    invoice.match_status = ""
    invoice.payment_status = "not_ready"
    invoice.reviewed_by = None
    invoice.reviewed_at = None
    invoice.review_remarks = ""
    invoice.save(
        update_fields=[
            "invoice_number",
            "amount",
            "invoice_date",
            "quantity_invoiced",
            "remarks",
            "status",
            "match_status",
            "payment_status",
            "reviewed_by",
            "reviewed_at",
            "review_remarks",
            "updated_at",
        ]
    )
    record_audit(
        actor,
        "invoices",
        invoice.reference,
        "Invoice corrected",
        old_status=old_status,
        new_status=Invoice.Status.LOGGED,
        event="invoice.corrected",
        object_type="Invoice",
        object_id=invoice.pk,
        details=f"invoice_number={invoice_number}; amount={amount}",
    )
    return invoice


@transaction.atomic
def reopen_invoice(actor, *, invoice, remarks=""):
    _require(actor, "reopen_invoice")
    invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
    if invoice.status not in {
        Invoice.Status.DISPUTED,
        Invoice.Status.ON_HOLD,
        Invoice.Status.RETURNED,
    }:
        raise WorkflowError("Only a disputed, on-hold, or returned invoice can be reopened.")
    old_status = invoice.status
    invoice.status = Invoice.Status.HANDED_OFF
    invoice.review_remarks = (remarks or "").strip()
    invoice.reviewed_by = None
    invoice.reviewed_at = None
    invoice.save(
        update_fields=[
            "status",
            "review_remarks",
            "reviewed_by",
            "reviewed_at",
            "updated_at",
        ]
    )
    record_audit(
        actor,
        "invoices",
        invoice.reference,
        "Invoice reopened",
        old_status=old_status,
        new_status=invoice.status,
        event="invoice.reopened",
        object_type="Invoice",
        object_id=invoice.pk,
        details=(remarks or "").strip(),
    )
    return invoice


@transaction.atomic
def cancel_invoice(actor, *, invoice, reason):
    _require(actor, "cancel_invoice")
    invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
    if invoice.status == Invoice.Status.CANCELLED:
        raise WorkflowError("This invoice is already cancelled.")
    if invoice.payment_status == "paid":
        raise WorkflowError("A paid invoice cannot be cancelled; record a credit note instead.")
    reason = _required(reason, "A cancellation reason is required.")
    old_status = invoice.status
    invoice.status = Invoice.Status.CANCELLED
    invoice.cancel_reason = reason
    invoice.cancelled_by = actor
    invoice.cancelled_at = timezone.now()
    invoice.payment_status = "cancelled"
    invoice.save(
        update_fields=[
            "status",
            "cancel_reason",
            "cancelled_by",
            "cancelled_at",
            "payment_status",
            "updated_at",
        ]
    )
    record_audit(
        actor,
        "invoices",
        invoice.reference,
        "Invoice cancelled",
        old_status=old_status,
        new_status=Invoice.Status.CANCELLED,
        event="invoice.cancelled",
        object_type="Invoice",
        object_id=invoice.pk,
        details=reason,
    )
    return invoice



@transaction.atomic
def handoff_invoice(actor, *, invoice):
    _require(actor, "record_handoff")
    invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
    if invoice.status != Invoice.Status.LOGGED:
        raise WorkflowError("Only a newly logged invoice can be handed off.")
    old_status = invoice.status
    invoice.status = Invoice.Status.HANDED_OFF
    invoice.handed_off_by = actor
    invoice.handed_off_at = timezone.now()
    invoice.save(
        update_fields=["status", "handed_off_by", "handed_off_at", "updated_at"]
    )
    record_audit(
        actor,
        "invoices",
        invoice.reference,
        "Handed off to Accounting",
        old_status=old_status,
        new_status=invoice.status,
    )
    return invoice


@transaction.atomic
def run_invoice_match(actor, *, invoice):
    _require(actor, "review_invoice")
    invoice = Invoice.objects.select_for_update().select_related(
        "purchase_order__purchase_request__material_need"
    ).get(pk=invoice.pk)
    order = PurchaseOrder.objects.select_for_update().get(
        pk=invoice.purchase_order_id
    )
    accepted = Decimal("0")
    accepted_deliveries = list(
        order.deliveries.filter(
            status__in=[
                Delivery.Status.ACCEPTED,
                Delivery.Status.PARTIALLY_ACCEPTED,
                Delivery.Status.RETURNED,
            ]
        )
    )
    for delivery in accepted_deliveries:
        accepted += delivery.quantity_accepted - delivery.quantity_returned
    accepted = max(accepted, Decimal("0"))
    ordered = order.quantity_ordered or order.purchase_request.material_need.quantity
    unit_price = order.unit_price or (
        order.quotation.unit_price if order.quotation else Decimal("0")
    )
    invoiced_quantity = invoice.quantity_invoiced or ordered
    prior_invoices = list(
        Invoice.objects.filter(purchase_order=order)
        .exclude(pk=invoice.pk)
        .exclude(status=Invoice.Status.CANCELLED)
    )
    ordered_value = ordered * unit_price
    accepted_value = accepted * unit_price
    prior_quantity = sum(
        (prior.quantity_invoiced or ordered for prior in prior_invoices),
        Decimal("0"),
    )
    prior_value = sum((prior.amount for prior in prior_invoices), Decimal("0"))
    remaining_accepted = max(accepted - prior_quantity, Decimal("0"))
    remaining_value = max(accepted_value - prior_value, Decimal("0"))
    price_variance = invoice.amount - remaining_value
    quantity_variance = invoiced_quantity - remaining_accepted
    tolerance = Decimal(str(setting("INVOICE_AMOUNT_TOLERANCE")))

    if accepted <= 0:
        result = "no_receipt"
    elif quantity_variance > Decimal("0.0001"):
        result = "quantity_variance"
    elif price_variance > tolerance:
        result = "price_variance"
    else:
        result = "matched"

    if result == "matched" and setting("SAP_MODE") == "live":
        gr_confirmed = SapPosting.objects.filter(
            kind=SapPosting.Kind.GR,
            object_reference__in=[delivery.reference for delivery in accepted_deliveries],
            status__in=[
                SapPosting.Status.CONFIRMED,
                SapPosting.Status.RECONCILED,
            ],
        ).exists()
        if not gr_confirmed:
            result = "no_sap_receipt"

    match = InvoiceMatch.objects.create(
        invoice=invoice,
        ordered_quantity=ordered,
        ordered_value=ordered_value,
        accepted_quantity=accepted,
        accepted_value=accepted_value,
        invoiced_quantity=invoiced_quantity,
        invoiced_value=invoice.amount,
        price_variance=price_variance,
        quantity_variance=quantity_variance,
        tolerance=tolerance,
        result=result,
        evidence={
            "order": order.reference,
            "prior_invoices": [prior.reference for prior in prior_invoices],
            "prior_invoiced_quantity": str(prior_quantity),
            "prior_invoiced_value": str(prior_value),
            "remaining_accepted_quantity": str(remaining_accepted),
            "remaining_accepted_value": str(remaining_value),
            "accepted_deliveries": [
                delivery.reference for delivery in accepted_deliveries
            ],
        },
        computed_by=actor,
    )
    invoice.match_status = result
    if result == "matched":
        invoice.payment_status = "awaiting_approval"
    else:
        invoice.payment_status = "not_ready"
    invoice.save(update_fields=["match_status", "payment_status", "updated_at"])
    record_audit(
        actor,
        "invoices",
        invoice.reference,
        "Invoice match computed",
        event="invoice.match_computed",
        object_type="Invoice",
        object_id=invoice.pk,
        details=(
            f"result={result}; ordered={ordered}; accepted={accepted}; "
            f"invoiced={invoiced_quantity}; price_variance={price_variance}"
        ),
    )
    return match


@transaction.atomic
def review_invoice(
    actor,
    *,
    invoice,
    outcome,
    remarks="",
    override_match=False,
    override_reason="",
):
    _require(actor, "review_invoice")
    invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
    if invoice.status != Invoice.Status.HANDED_OFF:
        raise WorkflowError("This invoice is not awaiting an Accounting review.")
    allowed = {
        Invoice.Status.MATCHED,
        Invoice.Status.DISPUTED,
        Invoice.Status.ON_HOLD,
        Invoice.Status.RETURNED,
    }
    if outcome not in allowed:
        raise WorkflowError("Unsupported Accounting outcome.")
    if outcome != Invoice.Status.MATCHED:
        remarks = _required(remarks, "Remarks are required for this outcome.")
    if outcome == Invoice.Status.MATCHED:
        match = run_invoice_match(actor, invoice=invoice)
        if match.result != "matched" and not override_match:
            raise WorkflowError(
                f"Three-way match failed: {match.result}. Resolve the variance or record an override."
            )
        if override_match:
            _require(actor, "acknowledge_compliance")
            override_reason = _required(
                override_reason, "An override reason is required."
            )
            match.evidence = {**match.evidence, "override_reason": override_reason}
            match.save(update_fields=["evidence"])

    old_status = invoice.status
    invoice.status = outcome
    invoice.reviewed_by = actor
    invoice.reviewed_at = timezone.now()
    invoice.review_remarks = (remarks or "").strip()
    invoice.save(
        update_fields=[
            "status",
            "reviewed_by",
            "reviewed_at",
            "review_remarks",
            "updated_at",
        ]
    )
    if outcome == Invoice.Status.MATCHED:
        enqueue_sap_posting(
            actor,
            kind=SapPosting.Kind.INVOICE,
            obj=invoice,
            payload={
                "reference": invoice.reference,
                "amount": str(invoice.amount),
                "supplier": invoice.supplier.code if invoice.supplier else "",
            },
        )
    record_audit(
        actor,
        "invoices",
        invoice.reference,
        "Accounting review",
        old_status=old_status,
        new_status=outcome,
        event="invoice.reviewed",
        object_type="Invoice",
        object_id=invoice.pk,
        details=(remarks or "").strip(),
    )
    if outcome in {
        Invoice.Status.DISPUTED,
        Invoice.Status.ON_HOLD,
        Invoice.Status.RETURNED,
    }:
        notify_roles(
            ["dct", "procurement-specialist"],
            title=f"Invoice {invoice.reference} {invoice.get_status_display().lower()}",
            body=(remarks or "").strip(),
            url=reverse("need_detail", args=["invoices", invoice.reference]),
            severity="warning",
            dedupe_key=f"invoice-exception:{invoice.pk}:{outcome}",
        )
    return invoice


@transaction.atomic
def approve_invoice_for_payment(actor, *, invoice, notes=""):
    _require(actor, "approve_invoice_payment")
    invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
    if invoice.status != Invoice.Status.MATCHED:
        raise WorkflowError("Only a matched invoice can be approved for payment.")
    if invoice.match_status != "matched":
        raise WorkflowError("The invoice does not have a passing three-way match.")
    if invoice.reviewed_by_id == actor.id:
        raise WorkflowError("Separation of duties: the reviewer cannot approve payment.")
    if invoice.payment_status not in {"not_ready", "awaiting_approval"}:
        raise WorkflowError("This invoice is not awaiting payment approval.")
    invoice.payment_status = "approved"
    invoice.approved_for_payment_by = actor
    invoice.approved_for_payment_at = timezone.now()
    invoice.save(
        update_fields=[
            "payment_status",
            "approved_for_payment_by",
            "approved_for_payment_at",
            "updated_at",
        ]
    )
    record_audit(
        actor,
        "invoices",
        invoice.reference,
        "Invoice approved for payment",
        event="invoice.payment_approved",
        object_type="Invoice",
        object_id=invoice.pk,
        details=(notes or "").strip(),
    )
    return invoice


@transaction.atomic
def record_payment(
    actor,
    *,
    invoice,
    amount,
    reference,
    method="",
    paid_at=None,
    notes="",
):
    _require(actor, "mark_invoice_paid")
    invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
    if invoice.status != Invoice.Status.MATCHED or invoice.payment_status != "approved":
        raise WorkflowError("The invoice is not approved for payment.")
    if invoice.approved_for_payment_by_id == actor.id:
        raise WorkflowError("Separation of duties: the payer cannot be the approver.")
    amount = _movement_quantity(amount, invoice.currency or "USD")
    reference = _required(reference, "Enter the payment reference.")
    if Payment.objects.filter(reference=reference, status="recorded").exists():
        raise WorkflowError("That payment reference has already been recorded.")
    applied_credits = (
        invoice.credit_notes.filter(status="applied").aggregate(
            total=Sum("amount")
        )["total"]
        or Decimal("0")
    )
    paid_before = (
        Payment.objects.filter(invoice=invoice, status="recorded").aggregate(
            total=Sum("amount")
        )["total"]
        or Decimal("0")
    )
    remaining = max(invoice.amount - applied_credits - paid_before, Decimal("0"))
    if amount > remaining:
        raise WorkflowError(
            f"Payment exceeds the remaining balance of {remaining} {invoice.currency}."
        )
    paid_at = paid_at or timezone.now()
    payment = Payment.objects.create(
        invoice=invoice,
        amount=amount,
        currency=invoice.currency,
        reference=reference,
        method=(method or "").strip(),
        paid_at=paid_at,
        recorded_by=actor,
        notes=(notes or "").strip(),
    )
    total_paid = (
        Payment.objects.filter(invoice=invoice, status="recorded").aggregate(
            total=Sum("amount")
        )["total"]
        or Decimal("0")
    )
    if total_paid + applied_credits >= invoice.amount:
        invoice.payment_status = "paid"
        invoice.paid_at = paid_at
        invoice.payment_reference = reference
        invoice.save(
            update_fields=["payment_status", "paid_at", "payment_reference", "updated_at"]
        )
    enqueue_sap_posting(
        actor,
        kind=SapPosting.Kind.PAYMENT,
        obj=payment,
        payload={
            "invoice": invoice.reference,
            "amount": str(amount),
            "reference": reference,
        },
    )
    record_audit(
        actor,
        "invoices",
        invoice.reference,
        "Payment recorded",
        event="invoice.paid",
        object_type="Payment",
        object_id=payment.pk,
        details=f"amount={amount}; reference={reference}",
    )
    return payment


@transaction.atomic
def reverse_payment(actor, *, payment, reason):
    _require(actor, "mark_invoice_paid")
    payment = Payment.objects.select_for_update().select_related("invoice").get(
        pk=payment.pk
    )
    if payment.status != "recorded":
        raise WorkflowError("This payment is not active.")
    reason = _required(reason, "A reversal reason is required.")
    reversal = Payment.objects.create(
        invoice=payment.invoice,
        amount=-payment.amount,
        currency=payment.currency,
        reference=f"REV-{payment.reference}",
        method=payment.method,
        paid_at=timezone.now(),
        recorded_by=actor,
        reversal_of=payment,
        notes=reason,
    )
    payment.status = "reversed"
    payment.save(update_fields=["status"])
    invoice = payment.invoice
    invoice.payment_status = "approved"
    invoice.paid_at = None
    invoice.payment_reference = ""
    invoice.save(
        update_fields=["payment_status", "paid_at", "payment_reference", "updated_at"]
    )
    record_audit(
        actor,
        "invoices",
        invoice.reference,
        "Payment reversed",
        event="invoice.payment_reversed",
        object_type="Payment",
        object_id=reversal.pk,
        severity="warning",
        details=f"reversal_of={payment.reference}; reason={reason}",
    )
    enqueue_sap_posting(
        actor,
        kind=SapPosting.Kind.REVERSAL,
        obj=reversal,
        payload={
            "invoice": invoice.reference,
            "amount": str(payment.amount),
            "reference": reversal.reference,
        },
    )
    return reversal


@transaction.atomic
def record_credit_note(actor, *, invoice, reference, amount, reason):
    _require(actor, "review_invoice")
    invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
    amount = _movement_quantity(amount, invoice.currency or "USD")
    existing = (
        invoice.credit_notes.exclude(status="cancelled").aggregate(
            total=Sum("amount")
        )["total"]
        or Decimal("0")
    )
    if existing + amount > invoice.amount:
        raise WorkflowError(
            "Cumulative credit notes cannot exceed the invoice amount."
        )
    if invoice.credit_notes.filter(
        reference=_required(reference, "Enter the credit note reference.")
    ).exists():
        raise WorkflowError("That credit note reference is already recorded.")
    note = CreditNote.objects.create(
        invoice=invoice,
        supplier=invoice.supplier,
        reference=_required(reference, "Enter the credit note reference."),
        amount=amount,
        currency=invoice.currency,
        reason=_required(reason, "A credit note reason is required."),
        created_by=actor,
    )
    record_audit(
        actor,
        "invoices",
        invoice.reference,
        "Credit note recorded",
        event="invoice.credit_note_recorded",
        object_type="CreditNote",
        object_id=note.pk,
        details=f"reference={note.reference}; amount={amount}",
    )
    return note


@transaction.atomic
def apply_credit_note(actor, *, credit_note):
    _require(actor, "review_invoice")
    credit_note = CreditNote.objects.select_for_update().select_related("invoice").get(
        pk=credit_note.pk
    )
    if credit_note.status != "open":
        raise WorkflowError("This credit note is not open.")
    credit_note.status = "applied"
    credit_note.applied_at = timezone.now()
    credit_note.save(update_fields=["status", "applied_at"])
    record_audit(
        actor,
        "invoices",
        credit_note.invoice.reference,
        "Credit note applied",
        event="invoice.credit_note_applied",
        object_type="CreditNote",
        object_id=credit_note.pk,
        details=f"reference={credit_note.reference}; amount={credit_note.amount}",
    )
    return credit_note


@transaction.atomic
def revise_purchase_order(
    actor,
    *,
    purchase_order,
    reason,
    total_amount=None,
    notes="",
):
    _require(actor, "record_po_reference")
    purchase_order = PurchaseOrder.objects.select_for_update().get(
        pk=purchase_order.pk
    )
    if purchase_order.status not in {
        PurchaseOrder.Status.REJECTED,
        PurchaseOrder.Status.DRAFT,
    }:
        raise WorkflowError("Only a rejected or returned order can be revised.")
    reason = _required(reason, "A revision reason is required.")
    old_status = purchase_order.status
    purchase_order.status = PurchaseOrder.Status.SUPERSEDED
    purchase_order.superseded_at = timezone.now()
    purchase_order.save(update_fields=["status", "superseded_at", "updated_at"])
    replacement = create_purchase_order(
        actor,
        purchase_request=purchase_order.purchase_request,
        quotation=purchase_order.quotation,
        sap_po_number=purchase_order.sap_po_number,
        total_amount=(
            total_amount
            if total_amount is not None
            else purchase_order.total_amount
        ),
        amount_override_reason=notes,
        revision_of=purchase_order,
        revision_reason=reason,
    )
    record_audit(
        actor,
        "orders",
        purchase_order.reference,
        "PO superseded",
        old_status=old_status,
        new_status=PurchaseOrder.Status.SUPERSEDED,
        event="order.superseded",
        object_type="PurchaseOrder",
        object_id=purchase_order.pk,
        details=f"replacement={replacement.reference}; reason={reason}",
    )
    return replacement


@transaction.atomic
def cancel_purchase_order(actor, *, purchase_order, reason, close_remaining=False):
    _require(actor, "cancel_order")
    purchase_order = PurchaseOrder.objects.select_for_update().get(
        pk=purchase_order.pk
    )
    if purchase_order.status in {
        PurchaseOrder.Status.CANCELLED,
        PurchaseOrder.Status.SUPERSEDED,
    }:
        raise WorkflowError("This order is already closed.")
    if purchase_order.status == PurchaseOrder.Status.DELIVERED:
        raise WorkflowError("A fully delivered order cannot be cancelled.")
    if purchase_order.status == PurchaseOrder.Status.PARTIALLY_DELIVERED and not close_remaining:
        raise WorkflowError(
            "A partially delivered order can only be closed for the remaining quantity."
        )
    if purchase_order.status == PurchaseOrder.Status.PARTIALLY_DELIVERED:
        reason = _required(
            reason, "A reason is required to close the remaining quantity."
        )
    reason = _required(reason, "A cancellation reason is required.")
    old_status = purchase_order.status
    purchase_order.status = PurchaseOrder.Status.CANCELLED
    purchase_order.cancel_reason = reason
    purchase_order.cancelled_by = actor
    purchase_order.cancelled_at = timezone.now()
    purchase_order.save(
        update_fields=[
            "status",
            "cancel_reason",
            "cancelled_by",
            "cancelled_at",
            "updated_at",
        ]
    )
    need = purchase_order.purchase_request.material_need
    StockReservation.objects.filter(
        material_need=need, status=StockReservation.Status.ACTIVE
    ).update(status=StockReservation.Status.RELEASED)
    record_audit(
        actor,
        "orders",
        purchase_order.reference,
        "PO cancelled",
        old_status=old_status,
        new_status=PurchaseOrder.Status.CANCELLED,
        event="order.cancelled",
        object_type="PurchaseOrder",
        object_id=purchase_order.pk,
        details=f"close_remaining={close_remaining}; {reason}",
    )
    return purchase_order


@transaction.atomic
def send_purchase_order(actor, *, purchase_order, method, reference="", request=None):
    _require(actor, "record_po_reference")
    purchase_order = PurchaseOrder.objects.select_for_update().select_related(
        "supplier"
    ).get(pk=purchase_order.pk)
    if purchase_order.status != PurchaseOrder.Status.APPROVED:
        raise WorkflowError("Only an approved order can be sent to the supplier.")
    if not purchase_order.supplier.is_active or purchase_order.supplier.is_blocked:
        raise WorkflowError("The supplier is not eligible to receive this order.")
    method = _required(method, "Select a dispatch method.")
    purchase_order.dispatch_status = "sent"
    purchase_order.sent_at = timezone.now()
    purchase_order.sent_by = actor
    purchase_order.dispatch_method = method
    purchase_order.dispatch_reference = (reference or "").strip()
    purchase_order.save(
        update_fields=[
            "dispatch_status",
            "sent_at",
            "sent_by",
            "dispatch_method",
            "dispatch_reference",
            "updated_at",
        ]
    )
    record_audit(
        actor,
        "orders",
        purchase_order.reference,
        "PO sent to supplier",
        event="order.sent",
        object_type="PurchaseOrder",
        object_id=purchase_order.pk,
        details=f"method={method}; reference={purchase_order.dispatch_reference}",
    )
    return purchase_order


@transaction.atomic
def record_supplier_acknowledgement(actor, *, purchase_order, reference=""):
    _require(actor, "record_po_reference")
    purchase_order = PurchaseOrder.objects.select_for_update().get(
        pk=purchase_order.pk
    )
    if purchase_order.status != PurchaseOrder.Status.APPROVED:
        raise WorkflowError("Only an approved order can be acknowledged.")
    if purchase_order.dispatch_status != "sent":
        raise WorkflowError("Dispatch the order before recording supplier acknowledgement.")
    purchase_order.dispatch_status = "acknowledged"
    purchase_order.supplier_acknowledged_at = timezone.now()
    if (reference or "").strip():
        purchase_order.dispatch_reference = reference.strip()
    purchase_order.save(
        update_fields=[
            "dispatch_status",
            "supplier_acknowledged_at",
            "dispatch_reference",
            "updated_at",
        ]
    )
    record_audit(
        actor,
        "orders",
        purchase_order.reference,
        "Supplier acknowledgement recorded",
        event="order.acknowledged",
        object_type="PurchaseOrder",
        object_id=purchase_order.pk,
        details=purchase_order.dispatch_reference,
    )
    return purchase_order


# ---------------------------------------------------------------------------
# SAP outbox
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SapResult:
    ok: bool
    document_number: str = ""
    error: str = ""
    retryable: bool = True
    response_code: int | None = None


class NullSapClient:
    def post(self, *, kind, idempotency_key, payload, timeout):
        return SapResult(
            ok=False,
            error="SAP_MODE=deferred",
            retryable=False,
        )


class HttpSapClient:
    def __init__(self, url, token=""):
        self.url = url
        self.token = token

    def post(self, *, kind, idempotency_key, payload, timeout):
        from urllib import error, request as urlrequest

        headers = {
            "Idempotency-Key": idempotency_key,
            "Content-Type": "application/json",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        body = json.dumps({"kind": kind, "payload": payload}).encode("utf-8")
        req = urlrequest.Request(
            self.url, data=body, headers=headers, method="POST"
        )
        try:
            with urlrequest.urlopen(req, timeout=timeout) as response:
                status = response.status
                raw = response.read().decode("utf-8", errors="replace")
        except error.HTTPError as exc:
            return SapResult(
                ok=False,
                error=exc.read().decode("utf-8", errors="replace")[:1000],
                retryable=exc.code >= 500 or exc.code == 429,
                response_code=exc.code,
            )
        except error.URLError as exc:
            return SapResult(ok=False, error=str(exc.reason), retryable=True)
        try:
            parsed = json.loads(raw)
        except ValueError:
            parsed = {}
        if 200 <= status < 300:
            return SapResult(
                ok=True,
                document_number=str(
                    parsed.get("document_number") or parsed.get("reference") or ""
                ),
                response_code=status,
            )
        return SapResult(
            ok=False,
            error=raw[:1000],
            retryable=status >= 500 or status == 429,
            response_code=status,
        )



def _sap_key(kind, object_type, object_id, payload):
    canonical = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    digest = hashlib.sha256(
        f"{kind}:{object_type}:{object_id}:{canonical}".encode("utf-8")
    ).hexdigest()
    return digest[:64]


@transaction.atomic
def enqueue_sap_posting(actor, *, kind, obj, payload=None):
    if not setting("SAP_OUTBOX_ENABLED"):
        return None
    object_type = obj.__class__.__name__
    object_id = str(obj.pk)
    reference = getattr(obj, "reference", "") or getattr(obj, "code", "") or object_id
    payload = payload or {}
    key = _sap_key(kind, object_type, object_id, payload)
    status = (
        SapPosting.Status.PENDING
        if setting("SAP_MODE") == "live"
        else SapPosting.Status.DEFERRED
    )
    posting, created = SapPosting.objects.get_or_create(
        idempotency_key=key,
        defaults={
            "kind": kind,
            "object_type": object_type,
            "object_id": object_id,
            "object_reference": reference,
            "payload": payload,
            "status": status,
            "requested_by": actor
            if getattr(actor, "is_authenticated", False)
            else None,
        },
    )
    if created:
        record_audit(
            actor,
            "sap",
            reference,
            "SAP posting queued",
            event="sap.enqueued",
            object_type="SapPosting",
            object_id=posting.pk,
            details=f"kind={kind}; status={posting.status}; key={key}",
        )
    return posting


@transaction.atomic
def retry_sap_posting(actor, *, posting):
    _require(actor, "manage_sap")
    posting = SapPosting.objects.select_for_update().get(pk=posting.pk)
    if posting.status not in {
        SapPosting.Status.FAILED,
        SapPosting.Status.DEFERRED,
    }:
        raise WorkflowError("Only a failed or deferred posting can be retried.")
    posting.status = SapPosting.Status.PENDING
    posting.next_attempt_at = None
    posting.last_error = ""
    posting.save(update_fields=["status", "next_attempt_at", "last_error", "updated_at"])
    record_audit(
        actor,
        "sap",
        posting.object_reference,
        "SAP posting retry requested",
        event="sap.retry_requested",
        object_type="SapPosting",
        object_id=posting.pk,
    )
    return posting


@transaction.atomic
def cancel_sap_posting(actor, *, posting, reason):
    _require(actor, "manage_sap")
    posting = SapPosting.objects.select_for_update().get(pk=posting.pk)
    if posting.status == SapPosting.Status.CONFIRMED:
        raise WorkflowError("A confirmed posting requires a reversal, not cancellation.")
    if posting.status == SapPosting.Status.CANCELLED:
        raise WorkflowError("This posting is already cancelled.")
    reason = _required(reason, "A cancellation reason is required.")
    posting.status = SapPosting.Status.CANCELLED
    posting.last_error = reason
    posting.save(update_fields=["status", "last_error", "updated_at"])
    record_audit(
        actor,
        "sap",
        posting.object_reference,
        "SAP posting cancelled",
        event="sap.cancelled",
        object_type="SapPosting",
        object_id=posting.pk,
        details=reason,
    )
    return posting


@transaction.atomic
def reconcile_sap_posting(actor, *, posting, document_number, notes=""):
    _require(actor, "manage_sap")
    posting = SapPosting.objects.select_for_update().get(pk=posting.pk)
    if posting.status in {
        SapPosting.Status.CANCELLED,
    }:
        raise WorkflowError("A cancelled posting cannot be reconciled.")
    document_number = _required(document_number, "Enter the SAP document number.")
    posting.status = SapPosting.Status.RECONCILED
    posting.sap_document_number = document_number
    posting.reconciled_by = actor
    posting.reconciled_at = timezone.now()
    posting.reconciliation_status = "reconciled"
    posting.notes = (notes or "").strip()
    posting.save(
        update_fields=[
            "status",
            "sap_document_number",
            "reconciled_by",
            "reconciled_at",
            "reconciliation_status",
            "notes",
            "updated_at",
        ]
    )
    record_audit(
        actor,
        "sap",
        posting.object_reference,
        "SAP posting reconciled",
        event="sap.reconciled",
        object_type="SapPosting",
        object_id=posting.pk,
        details=f"document={document_number}; {notes}",
    )
    return posting


def process_sap_posting(posting_id, *, client=None):
    """Claim one posting, call the adapter outside the claim transaction, update."""

    if client is None:
        if setting("SAP_MODE") == "live" and settings.SAP_ENDPOINT:
            client = HttpSapClient(settings.SAP_ENDPOINT, settings.SAP_TOKEN)
        else:
            client = NullSapClient()

    with transaction.atomic():
        posting = SapPosting.objects.select_for_update().get(pk=posting_id)
        if posting.status not in {SapPosting.Status.PENDING, SapPosting.Status.DEFERRED}:
            return posting
        if posting.status == SapPosting.Status.DEFERRED and setting("SAP_MODE") != "live":
            return posting
        posting.status = SapPosting.Status.SENT
        posting.attempts += 1
        posting.sent_at = timezone.now()
        posting.save(update_fields=["status", "attempts", "sent_at", "updated_at"])
        attempt = SapPostingAttempt.objects.create(
            posting=posting,
            attempt_number=posting.attempts,
            started_at=timezone.now(),
            request_hash=posting.idempotency_key,
        )
        payload = dict(posting.payload)
        kind = posting.kind

    result = client.post(
        kind=kind,
        idempotency_key=posting.idempotency_key,
        payload=payload,
        timeout=setting("SAP_TIMEOUT_SECONDS"),
    )
    with transaction.atomic():
        posting = SapPosting.objects.select_for_update().get(pk=posting.pk)
        attempt = SapPostingAttempt.objects.select_for_update().get(pk=attempt.pk)
        attempt.finished_at = timezone.now()
        attempt.response_code = result.response_code
        attempt.error = result.error
        attempt.retryable = result.retryable
        attempt.save(
            update_fields=[
                "finished_at",
                "response_code",
                "error",
                "retryable",
            ]
        )
        if result.ok:
            posting.status = SapPosting.Status.CONFIRMED
            posting.confirmed_at = timezone.now()
            posting.sap_document_number = result.document_number
            posting.last_error = ""
            posting.next_attempt_at = None
        else:
            posting.status = SapPosting.Status.FAILED
            posting.last_error = result.error
            if result.retryable:
                posting.next_attempt_at = timezone.now() + timedelta(
                    minutes=min(2 ** posting.attempts, 60)
                )
        posting.save(
            update_fields=[
                "status",
                "confirmed_at",
                "sap_document_number",
                "last_error",
                "next_attempt_at",
                "updated_at",
            ]
        )
        if not result.ok:
            notify_roles(
                ["system-administrator"],
                title=f"SAP {posting.get_kind_display()} posting failed",
                body=f"{posting.object_reference}: {posting.last_error}",
                url=reverse("sap_queue"),
                severity="critical",
                dedupe_key=f"sap-failed:{posting.pk}:{posting.attempts}",
            )
    return posting



# ---------------------------------------------------------------------------
# Stock reservations, allocation, and reconciliation
# ---------------------------------------------------------------------------

@transaction.atomic
def _reserve_stock(actor, *, material_need, quantity, expires_days=None):
    material_need = MaterialNeed.objects.select_for_update().select_related(
        "material"
    ).get(pk=material_need.pk)
    material = Material.objects.select_for_update().get(pk=material_need.material_id)
    quantity = _movement_quantity(quantity, material.unit)
    active = (
        StockReservation.objects.filter(
            material=material, status=StockReservation.Status.ACTIVE
        ).aggregate(total=Sum("quantity"))["total"]
        or Decimal("0")
    )
    if active + quantity > material.stock_on_hand:
        raise WorkflowError(
            "Available-to-promise is insufficient for this reservation."
        )
    if StockReservation.objects.filter(
        material_need=material_need, status=StockReservation.Status.ACTIVE
    ).exists():
        raise WorkflowError("An active reservation already exists for this need.")
    days = expires_days or setting("RESERVATION_TTL_DAYS")
    reservation = StockReservation.objects.create(
        material=material,
        material_need=material_need,
        quantity=quantity,
        expires_at=timezone.now() + timedelta(days=days),
        created_by=actor,
    )
    record_audit(
        actor,
        "stock",
        material.code,
        "Stock reserved",
        event="stock.reservation_created",
        object_type="StockReservation",
        object_id=reservation.pk,
        details=f"need={material_need.reference}; quantity={quantity}",
    )
    return reservation


@transaction.atomic
def reserve_stock(actor, *, material_need, quantity, expires_days=None):
    _require(actor, "manage_stock")
    return _reserve_stock(
        actor,
        material_need=material_need,
        quantity=quantity,
        expires_days=expires_days,
    )



@transaction.atomic
def release_reservation(actor, *, reservation, reason=""):
    _require(actor, "manage_stock")
    reservation = StockReservation.objects.select_for_update().get(pk=reservation.pk)
    if reservation.status != StockReservation.Status.ACTIVE:
        raise WorkflowError("This reservation is not active.")
    reservation.status = StockReservation.Status.RELEASED
    reservation.save(update_fields=["status"])
    record_audit(
        actor,
        "stock",
        reservation.material.code,
        "Stock reservation released",
        event="stock.reservation_released",
        object_type="StockReservation",
        object_id=reservation.pk,
        details=reason,
    )
    return reservation


@transaction.atomic
def fulfill_reservation(actor, *, reservation, issue):
    reservation = StockReservation.objects.select_for_update().get(pk=reservation.pk)
    if reservation.status != StockReservation.Status.ACTIVE:
        raise WorkflowError("This reservation is not active.")
    reservation.status = StockReservation.Status.FULFILLED
    reservation.save(update_fields=["status"])
    record_audit(
        actor,
        "stock",
        reservation.material.code,
        "Stock reservation fulfilled",
        event="stock.reservation_fulfilled",
        object_type="StockReservation",
        object_id=reservation.pk,
        details=f"issue={issue.reference}",
    )
    return reservation


def expire_reservations():
    now = timezone.now()
    return StockReservation.objects.filter(
        status=StockReservation.Status.ACTIVE,
        expires_at__lt=now,
    ).update(status=StockReservation.Status.EXPIRED)


@transaction.atomic
def allocate_delivery(actor, *, delivery, material_need, quantity):
    _require(actor, "manage_stock")
    delivery = Delivery.objects.select_for_update().get(pk=delivery.pk)
    material_need = MaterialNeed.objects.select_for_update().get(
        pk=material_need.pk
    )
    if delivery.status not in {
        Delivery.Status.ACCEPTED,
        Delivery.Status.PARTIALLY_ACCEPTED,
    }:
        raise WorkflowError("Only an accepted delivery can be allocated.")
    if delivery.purchase_order.purchase_request.material_need_id != material_need.id:
        raise WorkflowError("The delivery does not belong to this need.")
    unit = material_need.unit or material_need.material.unit
    quantity = _movement_quantity(quantity, unit)
    allocated = (
        delivery.allocations.aggregate(total=Sum("quantity"))["total"]
        or Decimal("0")
    )
    if allocated + quantity > delivery.quantity_accepted - delivery.quantity_returned:
        raise WorkflowError("Allocation exceeds the accepted delivery quantity.")
    allocation = StockAllocation.objects.create(
        delivery=delivery,
        material_need=material_need,
        quantity=quantity,
        created_by=actor,
    )
    record_audit(
        actor,
        "stock",
        material_need.material.code,
        "Delivery allocated to need",
        event="stock.allocated",
        object_type="StockAllocation",
        object_id=allocation.pk,
        details=f"delivery={delivery.reference}; quantity={quantity}",
    )
    return allocation


@transaction.atomic
def reconcile_stock(material):
    material = Material.objects.select_for_update().get(pk=material.pk)
    ledger = (
        StockMovement.objects.filter(material=material).aggregate(
            total=Sum("delta")
        )["total"]
        or Decimal("0")
    )
    batch_total = (
        MaterialBatch.objects.filter(
            material=material,
            status__in=[
                MaterialBatch.Status.ACTIVE,
                MaterialBatch.Status.DEPLETED,
            ],
        ).aggregate(total=Sum("quantity_on_hand"))["total"]
        or Decimal("0")
    )
    return {
        "material": material,
        "stock_on_hand": material.stock_on_hand,
        "ledger_total": ledger,
        "batch_total": batch_total,
        "drift": material.stock_on_hand - ledger,
    }


# ---------------------------------------------------------------------------
# Material need lifecycle
# ---------------------------------------------------------------------------

@transaction.atomic
def close_material_need(actor, *, material_need, reason=""):
    _require(actor, "close_need")
    need = MaterialNeed.objects.select_for_update().get(pk=material_need.pk)
    if need.status in {
        MaterialNeed.Status.CLOSED,
        MaterialNeed.Status.CANCELLED,
    }:
        raise WorkflowError("This need is already closed.")
    if need.status not in {
        MaterialNeed.Status.ISSUED,
        MaterialNeed.Status.PARTIALLY_ISSUED,
    } and (
        _active_requests_for_need(need).exists()
        or _active_orders_for_need(need).exists()
    ):
        raise WorkflowError(
            "Close or cancel the active purchase request/order before closing this need."
        )
    old_status = need.status
    need.status = MaterialNeed.Status.CLOSED
    need.close_reason = (reason or "").strip()
    need.closed_by = actor
    need.closed_at = timezone.now()
    need.save(
        update_fields=["status", "close_reason", "closed_by", "closed_at", "updated_at"]
    )
    StockReservation.objects.filter(
        material_need=need, status=StockReservation.Status.ACTIVE
    ).update(status=StockReservation.Status.RELEASED)
    record_audit(

        actor,
        "needs",
        need.reference,
        "Need closed",
        old_status=old_status,
        new_status=need.status,
        event="need.closed",
        object_type="MaterialNeed",
        object_id=need.pk,
        details=(reason or "").strip(),
    )
    return need


@transaction.atomic
def cancel_material_need(actor, *, material_need, reason):
    _require(actor, "cancel_need")
    need = MaterialNeed.objects.select_for_update().get(pk=material_need.pk)
    if need.status in {
        MaterialNeed.Status.CLOSED,
        MaterialNeed.Status.CANCELLED,
    }:
        raise WorkflowError("This need is already closed.")
    if _active_requests_for_need(need).exists() or _active_orders_for_need(need).exists():
        raise WorkflowError(
            "Cancel the active purchase request/order before cancelling this need."
        )
    reason = _required(reason, "A cancellation reason is required.")
    old_status = need.status
    need.status = MaterialNeed.Status.CANCELLED
    need.cancel_reason = reason
    need.cancelled_by = actor
    need.cancelled_at = timezone.now()
    need.save(
        update_fields=[
            "status",
            "cancel_reason",
            "cancelled_by",
            "cancelled_at",
            "updated_at",
        ]
    )
    StockReservation.objects.filter(
        material_need=need, status=StockReservation.Status.ACTIVE
    ).update(status=StockReservation.Status.RELEASED)
    record_audit(
        actor,
        "needs",
        need.reference,
        "Need cancelled",
        old_status=old_status,
        new_status=need.status,
        event="need.cancelled",
        object_type="MaterialNeed",
        object_id=need.pk,
        details=reason,
    )
    return need


@transaction.atomic
def reopen_material_need(actor, *, material_need, reason=""):
    _require(actor, "reopen_need")
    need = MaterialNeed.objects.select_for_update().get(pk=material_need.pk)
    if need.status not in {
        MaterialNeed.Status.CONVERTED,
        MaterialNeed.Status.PARTIALLY_ISSUED,
        MaterialNeed.Status.CLOSED,
        MaterialNeed.Status.CANCELLED,
    }:
        raise WorkflowError("This need cannot be reopened from its current status.")
    if _active_requests_for_need(need).exists() or _active_orders_for_need(need).exists():
        raise WorkflowError(
            "A need with an active purchase request/order cannot be reopened. "
            "Create a new need instead."
        )
    old_status = need.status
    need.status = MaterialNeed.Status.OPEN
    need.reopened_at = timezone.now()
    need.reopen_count = (need.reopen_count or 0) + 1
    need.save(
        update_fields=["status", "reopened_at", "reopen_count", "updated_at"]
    )
    record_audit(
        actor,
        "needs",
        need.reference,
        "Need reopened",
        old_status=old_status,
        new_status=need.status,
        event="need.reopened",
        object_type="MaterialNeed",
        object_id=need.pk,
        details=(reason or "").strip(),
    )
    return need
