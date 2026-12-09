from decimal import Decimal, InvalidOperation
from uuid import UUID

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.integrations.supplier_demo import INVOICE_DRAFT, demo_enabled, demo_events
from apps.purchasing.models import PurchaseOrder
from apps.receiving.models import Delivery
from common.access import (
    CAP_VIEW_OPERATIONS,
    can_approve_payment,
    can_manage_invoice,
    can_record_payment,
    can_review_finance,
    can_view_delivery,
    can_view_invoice,
    can_view_purchase_order,
    can_view_invoicing,
    has_capability,
)

from .forms import InvoiceForm
from .models import Invoice
from .services import (
    approve_invoice_for_payment,
    cancel_invoice,
    dispute_invoice,
    hand_off_invoice,
    hold_invoice,
    log_invoice,
    match_invoice,
    record_payment,
    release_invoice,
    start_review,
)


def _tenant(request):
    profile = getattr(request.user, "profile", None)
    if profile is None or profile.tenant_id is None:
        raise PermissionDenied("Your account is not assigned to a tenant.")
    return profile.tenant


def _require_view(user):
    if not can_view_invoicing(user):
        raise PermissionDenied("Invoicing access is required.")


@login_required
def invoice_home(request):
    _require_view(request.user)
    tenant = _tenant(request)
    status = request.GET.get("status", "").strip()
    invoices = (
        Invoice.objects.filter(tenant=tenant)
        .select_related("supplier", "purchase_order", "logged_by")
        .order_by("-created_at")
    )
    intake = can_manage_invoice(request.user)
    finance = can_review_finance(request.user)
    show_history = not (intake or finance) or request.GET.get("view") == "all"
    if finance:
        invoices = invoices.exclude(status=Invoice.Status.LOGGED)
    if status:
        invoices = invoices.filter(status=status)
        show_history = True
    elif not show_history:
        if intake:
            invoices = invoices.filter(status=Invoice.Status.LOGGED)
        else:
            invoices = invoices.filter(status__in=Invoice.REVIEW_STATUSES)
    demo_receipts = []
    if intake and not show_history and demo_enabled(tenant):
        events = demo_events(tenant, INVOICE_DRAFT)
        logged_receipts = Invoice.objects.filter(tenant=tenant, invoice_number__startswith="SIM-INV-", delivery_id__isnull=False).values("delivery_id")
        demo_receipts = Delivery.objects.filter(
            tenant=tenant, pk__in=[int(event.aggregate_id) for event in events],
            status__in=Delivery.ACCEPTED_STATUSES,
        ).exclude(pk__in=logged_receipts).select_related("supplier", "purchase_order")[:30]
    heading = "Invoice intake" if intake else "Invoice review" if finance else "Invoice records"
    section = "Invoice history" if show_history else "Awaiting handoff" if intake else "Finance review queue"
    return render(
        request,
        "invoicing/home.html",
        {
            "invoices": invoices[:200],
            "demo_receipts": demo_receipts,
            "statuses": [choice for choice in Invoice.Status.choices if not finance or choice[0] != Invoice.Status.LOGGED],
            "selected_status": status,
            "can_intake": intake,
            "can_finance": finance,
            "can_record_payment": can_record_payment(request.user),
            "can_approve_payment": can_approve_payment(request.user),
            "heading": heading,
            "section": section,
            "show_history": show_history,
        },
    )


@login_required
def invoice_create(request):
    if not can_manage_invoice(request.user):
        raise PermissionDenied("Invoice Intake access is required.")
    tenant = _tenant(request)
    initial = {}
    po_public_id = request.GET.get("po", "").strip()
    if po_public_id:
        po = PurchaseOrder.objects.filter(
            tenant=tenant, public_id=po_public_id
        ).first()
        if po is not None:
            initial["purchase_order"] = po
            initial["currency"] = po.currency
            initial["amount"] = po.total
    demo_receipt = None
    demo_reference = request.GET.get("demo_receipt")
    if demo_reference:
        try:
            demo_id = UUID(demo_reference)
        except ValueError as exc:
            raise PermissionDenied("Invalid demo receipt.") from exc
        demo_receipt = get_object_or_404(
            Delivery.objects.select_related("purchase_order"),
            tenant=tenant, public_id=demo_id, status__in=Delivery.ACCEPTED_STATUSES,
        )
        event = demo_events(tenant, INVOICE_DRAFT).filter(aggregate_id=str(demo_receipt.pk)).first()
        if event is None:
            raise PermissionDenied("Supplier demo is unavailable for this receipt.")
        lines = list(demo_receipt.lines.select_related("purchase_order_line"))
        initial.update({
            "purchase_order": demo_receipt.purchase_order,
            "delivery": demo_receipt,
            "invoice_number": f"SIM-INV-{demo_receipt.reference}",
            "invoice_date": timezone.localdate(),
            "amount": sum(line.quantity_accepted * line.purchase_order_line.unit_price for line in lines).quantize(Decimal("0.0001")),
            "quantity_invoiced": sum(line.quantity_accepted for line in lines),
            "currency": demo_receipt.purchase_order.currency,
            "evidence_reference": f"Demo supplier packet {event.public_id}",
            "remarks": event.payload.get("supplier_note", ""),
        })
    if request.method == "POST":
        form = InvoiceForm(request.POST, tenant=tenant, initial=initial)
        if demo_receipt:
            for name in ("purchase_order", "delivery", "invoice_number", "evidence_reference"):
                form.fields[name].disabled = True
        if form.is_valid():
            try:
                invoice = log_invoice(
                    actor=request.user,
                    purchase_order=form.cleaned_data["purchase_order"],
                    delivery=form.cleaned_data.get("delivery"),
                    invoice_number=form.cleaned_data["invoice_number"],
                    invoice_date=form.cleaned_data.get("invoice_date"),
                    amount=form.cleaned_data["amount"],
                    quantity_invoiced=form.cleaned_data.get(
                        "quantity_invoiced", Decimal("0")
                    ),
                    currency=form.cleaned_data.get("currency") or "PHP",
                    remarks=form.cleaned_data.get("remarks") or "",
                    evidence_reference=form.cleaned_data.get("evidence_reference", ""),
                )
            except ValidationError as exc:
                form.add_error(None, "; ".join(exc.messages))
            else:
                messages.success(request, f"{invoice.reference} logged.")
                return redirect(invoice)
    else:
        form = InvoiceForm(tenant=tenant, initial=initial)
        if demo_receipt:
            for name in ("purchase_order", "delivery", "invoice_number", "evidence_reference"):
                form.fields[name].disabled = True
    return render(request, "invoicing/form.html", {"form": form, "demo_receipt": demo_receipt})


@login_required
def invoice_detail(request, public_id):
    _require_view(request.user)
    tenant = _tenant(request)
    finance_history = can_review_finance(request.user) or has_capability(
        request.user, CAP_VIEW_OPERATIONS
    )
    history_relations = ("matches__computed_by", "payments__recorded_by") if finance_history else ()
    invoice = get_object_or_404(
        Invoice.objects.select_related(
            "supplier",
            "purchase_order",
            "purchase_order__requisition",
            "delivery",
            "logged_by",
            "handed_off_by",
            "reviewed_by",
            "approved_for_payment_by",
        ).prefetch_related(
            *history_relations,
            "purchase_order__lines__material",
            "delivery__lines__purchase_order_line",
        ),
        public_id=public_id,
        tenant=tenant,
    )
    if not can_view_invoice(request.user, invoice):
        raise PermissionDenied("Invoice access is required.")
    finance = can_review_finance(request.user)
    intake = can_manage_invoice(request.user)
    return render(
        request,
        "invoicing/detail.html",
        {
            "invoice": invoice,
            "can_hand_off": intake
            and invoice.status == Invoice.Status.LOGGED,
            "can_start_review": finance
            and invoice.status == Invoice.Status.HANDED_OFF,
            "can_match": finance
            and invoice.status
            in {
                Invoice.Status.HANDED_OFF,
                Invoice.Status.UNDER_REVIEW,
                Invoice.Status.DISPUTED,
                Invoice.Status.MATCHED,
            },
            "can_approve_payment": can_approve_payment(request.user)
            and invoice.status == Invoice.Status.MATCHED,
            "can_record_payment": can_record_payment(request.user)
            and invoice.status == Invoice.Status.APPROVED_FOR_PAYMENT,
            "can_dispute": finance
            and invoice.status
            not in {Invoice.Status.PAID, Invoice.Status.CANCELLED},
            "can_hold": finance
            and invoice.status
            not in {Invoice.Status.PAID, Invoice.Status.CANCELLED},
            "can_release": finance and invoice.status == Invoice.Status.ON_HOLD,
            "can_cancel": intake and invoice.status == Invoice.Status.LOGGED,
            "finance_history": finance_history,
            "demo_payment": demo_enabled(tenant),
            # Older rows combine Finance and intake notes in one field.
            "can_open_po": can_view_purchase_order(request.user, invoice.purchase_order),
            "can_open_receipt": can_view_delivery(request.user, invoice.delivery),
            "show_invoice_remarks": finance_history or invoice.handed_off_at is None,
            "today": timezone.localdate(),
        },
    )


@login_required
@require_POST
def invoice_action(request, public_id):
    _require_view(request.user)
    tenant = _tenant(request)
    invoice = get_object_or_404(Invoice, public_id=public_id, tenant=tenant)
    action = request.POST.get("action", "")
    note = request.POST.get("note", "").strip()
    try:
        if action == "hand_off":
            hand_off_invoice(actor=request.user, invoice=invoice, note=note)
        elif action == "start_review":
            start_review(actor=request.user, invoice=invoice)
        elif action == "match":
            match_invoice(actor=request.user, invoice=invoice, notes=note)
        elif action == "approve_payment":
            approve_invoice_for_payment(
                actor=request.user, invoice=invoice, note=note
            )
        elif action == "demo_payment":
            if not demo_enabled(tenant):
                raise PermissionDenied
            record_payment(
                actor=request.user, invoice=invoice, amount=invoice.amount,
                reference=f"SIM-PAY-{invoice.reference}", method="Demo payment emulator",
                notes="Simulated payment. No funds moved.",
            )
        elif action == "record_payment":
            try:
                amount = Decimal(
                    request.POST.get("amount", "") or str(invoice.amount)
                )
            except InvalidOperation as exc:
                raise ValidationError("Enter a valid payment amount.") from exc
            record_payment(
                actor=request.user,
                invoice=invoice,
                amount=amount,
                reference=request.POST.get("payment_reference", ""),
                method=request.POST.get("method", ""),
                notes=note,
            )
        elif action == "dispute":
            dispute_invoice(actor=request.user, invoice=invoice, note=note)
        elif action == "hold":
            hold_invoice(actor=request.user, invoice=invoice, note=note)
        elif action == "release":
            release_invoice(actor=request.user, invoice=invoice, note=note)
        elif action == "cancel":
            cancel_invoice(actor=request.user, invoice=invoice, note=note)
        else:
            raise ValidationError("Unknown action.")
    except ValidationError as exc:
        messages.error(request, "; ".join(exc.messages))
    else:
        messages.success(request, f"{invoice.reference}: {action} completed.")
    return redirect(invoice)
