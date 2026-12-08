from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.purchasing.models import PurchaseOrder
from common.access import (
    can_approve_payment,
    can_manage_invoice,
    can_record_payment,
    can_review_finance,
    can_view_invoice,
    can_view_invoicing,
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
    if status:
        invoices = invoices.filter(status=status)
    return render(
        request,
        "invoicing/home.html",
        {
            "invoices": invoices[:200],
            "statuses": Invoice.Status.choices,
            "selected_status": status,
            "can_intake": can_manage_invoice(request.user),
            "can_finance": can_review_finance(request.user),
            "can_approve_payment": can_approve_payment(request.user),
            "can_record_payment": can_record_payment(request.user),
            "queues": {
                "intake": Invoice.objects.filter(
                    tenant=tenant, status=Invoice.Status.LOGGED
                ).count(),
                "review": Invoice.objects.filter(
                    tenant=tenant,
                    status__in=[
                        Invoice.Status.HANDED_OFF,
                        Invoice.Status.UNDER_REVIEW,
                        Invoice.Status.DISPUTED,
                        Invoice.Status.ON_HOLD,
                    ],
                ).count(),
                "payment": Invoice.objects.filter(
                    tenant=tenant, status=Invoice.Status.APPROVED_FOR_PAYMENT
                ).count(),
            },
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
    if request.method == "POST":
        form = InvoiceForm(request.POST, tenant=tenant)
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
                )
            except ValidationError as exc:
                form.add_error(None, "; ".join(exc.messages))
            else:
                messages.success(request, f"{invoice.reference} logged.")
                return redirect(invoice)
    else:
        form = InvoiceForm(tenant=tenant, initial=initial)
    return render(request, "invoicing/form.html", {"form": form})


@login_required
def invoice_detail(request, public_id):
    _require_view(request.user)
    tenant = _tenant(request)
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
            "matches__computed_by",
            "payments__recorded_by",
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
            "can_cancel": intake
            and invoice.status
            not in {Invoice.Status.PAID, Invoice.Status.CANCELLED},
            "payment_balance": invoice.amount
            - sum((p.amount for p in invoice.payments.all()), Decimal("0")),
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
