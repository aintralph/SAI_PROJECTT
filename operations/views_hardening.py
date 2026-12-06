"""Exception-path, reconciliation, and control screens.

This module keeps the hardening surface separate from the original stage routes.
"""

from datetime import timedelta
import hashlib


from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.paginator import Paginator
from django.db.models import F, Q
from django.http import Http404

from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_http_methods, require_POST

from accounts.views import render_access_denied

from . import ai, compliance, services
from .conf import setting
from .forms import (
    AIDecisionForm,
    AttachmentForm,
    CancelIssueForm,
    ClientDecisionForm,
    CreditNoteForm,
    DeliveryAcceptanceForm,
    DeliveryRejectionForm,
    DeliveryReturnForm,
    InvoiceCorrectionForm,
    IssueResolutionForm,
    OrderRevisionForm,
    PaymentApprovalForm,
    PaymentRecordForm,
    PaymentReversalForm,
    RejectionDispositionForm,
    PODispatchForm,
    ReasonForm,
    OptionalReasonForm,
    RequestRevisionForm,
    SapReconcileForm,
    StockAdjustmentDecisionForm,
    StockAdjustmentRequestForm,
)
from .models import (
    AIReview,
    Attachment,
    AuditLog,
    ClientDecision,
    ComplianceCheck,
    Delivery,
    Invoice,
    IssueSlip,
    Material,
    MaterialNeed,
    Notification,
    PurchaseOrder,
    PurchaseRequest,
    SapPosting,
    StockAdjustment,
    StockReservation,
)
from .policies import has_all_capabilities, has_capability
from .views import _base, _get_need_or_404, _get_scoped_or_404, _role_context



def _render_action(
    request,
    module_key,
    form,
    *,
    title,
    action_url,
    description="",
    submit_label="Save",
    cancel_url=None,
):
    permitted, nav_modules = _base(request, module_key)
    if permitted is None:
        return render_access_denied(request)
    return render(
        request,
        "operations/action_form.html",
        {
            "module": permitted,
            "form": form,
            "title": title,
            "description": description,
            "action_url": action_url,
            "submit_label": submit_label,
            "cancel_url": cancel_url or permitted["url"],
            "role": _role_context(request.user),
            "nav_modules": nav_modules,
            "active_module": module_key,
            "crumb_parent": permitted["label"],
            "crumb_current": title,
        },
    )


def _detail(module, reference):
    return redirect("need_detail", module=module, reference=reference)


def _require_capability(request, capability):
    return has_capability(request.user, capability)


# ---------------------------------------------------------------------------
# Material need lifecycle
# ---------------------------------------------------------------------------
@login_required
@require_http_methods(["GET", "POST"])
def need_close(request, reference):
    if not _require_capability(request, "close_need"):
        return render_access_denied(request)
    obj = _get_need_or_404(request.user, reference)

    form = OptionalReasonForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.close_material_need(
                request.user, material_need=obj, reason=form.cleaned_data["reason"]
            )
        except services.WorkflowError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, "Material need closed.")
            return _detail("needs", reference)
    return _render_action(
        request,
        "needs",
        form,
        title="Close material need",
        action_url=reverse("need_close", args=[reference]),
        description="Closing keeps the record for audit and stops further demand.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def need_cancel(request, reference):
    if not _require_capability(request, "cancel_need"):
        return render_access_denied(request)
    obj = _get_need_or_404(request.user, reference)

    form = ReasonForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.cancel_material_need(
                request.user, material_need=obj, reason=form.cleaned_data["reason"]
            )
        except services.WorkflowError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, "Material need cancelled.")
            return _detail("needs", reference)
    return _render_action(
        request,
        "needs",
        form,
        title="Cancel material need",
        action_url=reverse("need_cancel", args=[reference]),
        description="Cancellation releases any active reservation and is audited.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def need_reopen(request, reference):
    if not _require_capability(request, "reopen_need"):
        return render_access_denied(request)
    obj = _get_need_or_404(request.user, reference)

    form = OptionalReasonForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.reopen_material_need(
                request.user, material_need=obj, reason=form.cleaned_data["reason"]
            )
        except services.WorkflowError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, "Material need reopened.")
            return _detail("needs", reference)
    return _render_action(
        request,
        "needs",
        form,
        title="Reopen material need",
        action_url=reverse("need_reopen", args=[reference]),
        description="Reopening creates a new demand cycle and is recorded in the audit trail.",
    )


# ---------------------------------------------------------------------------
# Request lifecycle
# ---------------------------------------------------------------------------
@login_required
@require_http_methods(["GET", "POST"])
def request_revise(request, reference):
    if not _require_capability(request, "revise_request"):
        return render_access_denied(request)
    obj = _get_scoped_or_404(request.user, "requests", reference)
    form = RequestRevisionForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            replacement = services.revise_purchase_request(
                request.user,
                purchase_request=obj,
                reason=form.cleaned_data["reason"],
                notes=form.cleaned_data["notes"],
            )
        except services.WorkflowError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, f"Revision {replacement.reference} submitted.")
            return _detail("requests", replacement.reference)
    return _render_action(
        request,
        "requests",
        form,
        title="Revise and resubmit request",
        action_url=reverse("request_revise", args=[reference]),
        description="The returned request is superseded by a linked revision.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def request_cancel(request, reference):
    if not _require_capability(request, "cancel_request"):
        return render_access_denied(request)
    obj = _get_scoped_or_404(request.user, "requests", reference)
    form = ReasonForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.cancel_purchase_request(
                request.user, purchase_request=obj, reason=form.cleaned_data["reason"]
            )
        except services.WorkflowError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, "Purchase request cancelled.")
            return _detail("requests", reference)
    return _render_action(
        request,
        "requests",
        form,
        title="Cancel purchase request",
        action_url=reverse("request_cancel", args=[reference]),
    )


# ---------------------------------------------------------------------------
# Order lifecycle
# ---------------------------------------------------------------------------
@login_required
@require_http_methods(["GET", "POST"])
def order_revise(request, reference):
    if not _require_capability(request, "revise_order"):
        return render_access_denied(request)
    obj = _get_scoped_or_404(request.user, "orders", reference)
    form = OrderRevisionForm(
        request.POST or None,
        initial={"total_amount": obj.total_amount},
    )
    if request.method == "POST" and form.is_valid():
        try:
            replacement = services.revise_purchase_order(
                request.user,
                purchase_order=obj,
                reason=form.cleaned_data["reason"],
                total_amount=form.cleaned_data["total_amount"],
                notes=form.cleaned_data["notes"],
            )
        except services.WorkflowError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, f"Revision {replacement.reference} submitted.")
            return _detail("orders", replacement.reference)
    return _render_action(
        request,
        "orders",
        form,
        title="Revise purchase order",
        action_url=reverse("order_revise", args=[reference]),
    )


@login_required
@require_http_methods(["GET", "POST"])
def order_cancel(request, reference):
    if not _require_capability(request, "cancel_order"):
        return render_access_denied(request)
    obj = _get_scoped_or_404(request.user, "orders", reference)
    form = ReasonForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.cancel_purchase_order(
                request.user,
                purchase_order=obj,
                reason=form.cleaned_data["reason"],
                close_remaining=obj.status == obj.Status.PARTIALLY_DELIVERED,
            )
        except services.WorkflowError as error:
            form.add_error(None, str(error))
        else:
            messages.success(
                request,
                "Remaining quantity closed."
                if obj.status == obj.Status.PARTIALLY_DELIVERED
                else "Purchase order cancelled.",
            )
            return _detail("orders", reference)
    return _render_action(
        request,
        "orders",
        form,
        title=(
            "Close remaining quantity"
            if obj.status == obj.Status.PARTIALLY_DELIVERED
            else "Cancel purchase order"
        ),
        action_url=reverse("order_cancel", args=[reference]),
    )


@login_required
@require_http_methods(["GET", "POST"])
def order_dispatch(request, reference):
    if not _require_capability(request, "record_po_reference"):
        return render_access_denied(request)
    obj = _get_scoped_or_404(request.user, "orders", reference)
    form = PODispatchForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.send_purchase_order(
                request.user,
                purchase_order=obj,
                method=form.cleaned_data["method"],
                reference=form.cleaned_data["reference"],
            )
        except services.WorkflowError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, "Purchase order dispatch recorded.")
            return _detail("orders", reference)
    return _render_action(
        request,
        "orders",
        form,
        title="Dispatch purchase order",
        action_url=reverse("order_dispatch", args=[reference]),
    )


@login_required
@require_http_methods(["GET", "POST"])
def order_acknowledge(request, reference):
    if not _require_capability(request, "record_po_reference"):
        return render_access_denied(request)
    obj = _get_scoped_or_404(request.user, "orders", reference)
    if request.method == "GET":
        return _render_action(
            request,
            "orders",
            None,
            title="Record supplier acknowledgement",
            action_url=reverse("order_acknowledge", args=[reference]),
            description="This records that the supplier acknowledged the dispatched order.",
            submit_label="Record acknowledgement",
        )
    try:
        services.record_supplier_acknowledgement(
            request.user, purchase_order=obj
        )
    except services.WorkflowError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Supplier acknowledgement recorded.")
    return _detail("orders", reference)



# ---------------------------------------------------------------------------
# Delivery lifecycle
# ---------------------------------------------------------------------------
@login_required
@require_http_methods(["GET", "POST"])
def delivery_accept(request, reference):
    if not _require_capability(request, "inspect_delivery"):
        return render_access_denied(request)
    obj = _get_scoped_or_404(request.user, "deliveries", reference)
    form = DeliveryAcceptanceForm(
        request.POST or None,
        initial={
            "quantity_accepted": obj.quantity_received,
            "quantity_rejected": 0,
            "gr_reference": obj.sap_gr_number,
        },
    )
    if request.method == "POST" and form.is_valid():
        try:
            services.accept_delivery(
                request.user,
                delivery=obj,
                quantity_accepted=form.cleaned_data["quantity_accepted"],
                quantity_rejected=form.cleaned_data["quantity_rejected"],
                gr_reference=form.cleaned_data["gr_reference"],
                batch_number=form.cleaned_data["batch_number"],
                expiry_date=form.cleaned_data["expiry_date"],
                notes=form.cleaned_data["notes"],
            )
        except services.WorkflowError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, "Delivery accepted and stock posted.")
            return _detail("deliveries", reference)
    return _render_action(
        request,
        "deliveries",
        form,
        title="Inspect and accept delivery",
        action_url=reverse("delivery_accept", args=[reference]),
        description="Stock posts only after this acceptance is recorded.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def delivery_reject(request, reference):
    if not _require_capability(request, "inspect_delivery"):
        return render_access_denied(request)
    obj = _get_scoped_or_404(request.user, "deliveries", reference)
    form = DeliveryRejectionForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.reject_delivery(
                request.user, delivery=obj, reason=form.cleaned_data["reason"]
            )
        except services.WorkflowError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, "Delivery rejected; no stock was posted.")
            return _detail("deliveries", reference)
    return _render_action(
        request,
        "deliveries",
        form,
        title="Reject delivery",
        action_url=reverse("delivery_reject", args=[reference]),
    )


@login_required
@require_http_methods(["GET", "POST"])
def delivery_return(request, reference):
    if not _require_capability(request, "return_delivery"):
        return render_access_denied(request)
    obj = _get_scoped_or_404(request.user, "deliveries", reference)
    form = DeliveryReturnForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.return_delivery(
                request.user,
                delivery=obj,
                quantity=form.cleaned_data["quantity"],
                reason=form.cleaned_data["reason"],
            )
        except services.WorkflowError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, "Return recorded and stock reversed.")
            return _detail("deliveries", reference)
    return _render_action(
        request,
        "deliveries",
        form,
        title="Return delivery to supplier",
        action_url=reverse("delivery_return", args=[reference]),
    )


@login_required
@require_http_methods(["GET", "POST"])
def delivery_disposition(request, reference):
    if not _require_capability(request, "inspect_delivery"):
        return render_access_denied(request)
    obj = _get_scoped_or_404(request.user, "deliveries", reference)
    form = RejectionDispositionForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.record_rejection_disposition(
                request.user,
                delivery=obj,
                disposition=form.cleaned_data["disposition"],
                notes=form.cleaned_data["notes"],
            )
        except services.WorkflowError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, "Rejected quantity disposition recorded.")
            return _detail("deliveries", reference)
    return _render_action(
        request,
        "deliveries",
        form,
        title="Record rejected quantity disposition",
        action_url=reverse("delivery_disposition", args=[reference]),
    )


# ---------------------------------------------------------------------------
# Issue dispute lifecycle
# ---------------------------------------------------------------------------
@login_required
@require_http_methods(["GET", "POST"])
def issue_resolve(request, reference):
    if not _require_capability(request, "resolve_issue_dispute"):
        return render_access_denied(request)
    obj = _get_scoped_or_404(request.user, "issues", reference)
    form = IssueResolutionForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.resolve_issue_dispute(
                request.user,
                issue=obj,
                resolution=form.cleaned_data["resolution"],
                notes=form.cleaned_data["notes"],
            )
        except services.WorkflowError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, "Issue dispute resolved.")
            return _detail("issues", reference)
    return _render_action(
        request,
        "issues",
        form,
        title="Resolve issue dispute",
        action_url=reverse("issue_resolve", args=[reference]),
    )


@login_required
@require_http_methods(["GET", "POST"])
def issue_cancel(request, reference):
    if not _require_capability(request, "cancel_issue"):
        return render_access_denied(request)
    obj = _get_scoped_or_404(request.user, "issues", reference)
    form = CancelIssueForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.cancel_issue(
                request.user,
                issue=obj,
                reason=form.cleaned_data["reason"],
                restore_stock=form.cleaned_data["restore_stock"] == "yes",
            )
        except services.WorkflowError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, "Issue cancelled.")
            return _detail("issues", reference)
    return _render_action(
        request,
        "issues",
        form,
        title="Cancel issue slip",
        action_url=reverse("issue_cancel", args=[reference]),
    )


# ---------------------------------------------------------------------------
# Invoice and payment lifecycle
# ---------------------------------------------------------------------------
@login_required
@require_http_methods(["GET", "POST"])
def invoice_correct(request, reference):
    if not _require_capability(request, "log_invoice"):
        return render_access_denied(request)
    obj = _get_scoped_or_404(request.user, "invoices", reference)
    form = InvoiceCorrectionForm(
        request.POST or None,
        initial={
            "invoice_number": obj.invoice_number,
            "invoice_date": obj.invoice_date,
            "quantity_invoiced": obj.quantity_invoiced,
            "amount": obj.amount,
            "remarks": obj.remarks,
        },
    )
    if request.method == "POST" and form.is_valid():
        try:
            services.correct_invoice(
                request.user,
                invoice=obj,
                invoice_number=form.cleaned_data["invoice_number"],
                invoice_date=form.cleaned_data["invoice_date"],
                quantity_invoiced=form.cleaned_data["quantity_invoiced"],
                amount=form.cleaned_data["amount"],
                remarks=form.cleaned_data["remarks"],
            )
        except services.WorkflowError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, "Invoice corrected and returned to handoff.")
            return _detail("invoices", reference)
    return _render_action(
        request,
        "invoices",
        form,
        title="Correct invoice",
        action_url=reverse("invoice_correct", args=[reference]),
    )


@login_required
@require_http_methods(["GET", "POST"])
def invoice_reopen(request, reference):
    if not _require_capability(request, "reopen_invoice"):
        return render_access_denied(request)
    obj = _get_scoped_or_404(request.user, "invoices", reference)
    form = OptionalReasonForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.reopen_invoice(
                request.user, invoice=obj, remarks=form.cleaned_data["reason"]
            )
        except services.WorkflowError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, "Invoice reopened for review.")
            return _detail("invoices", reference)
    return _render_action(
        request,
        "invoices",
        form,
        title="Reopen invoice",
        action_url=reverse("invoice_reopen", args=[reference]),
    )


@login_required
@require_http_methods(["GET", "POST"])
def invoice_cancel(request, reference):
    if not _require_capability(request, "cancel_invoice"):
        return render_access_denied(request)
    obj = _get_scoped_or_404(request.user, "invoices", reference)
    form = ReasonForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.cancel_invoice(
                request.user, invoice=obj, reason=form.cleaned_data["reason"]
            )
        except services.WorkflowError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, "Invoice cancelled.")
            return _detail("invoices", reference)
    return _render_action(
        request,
        "invoices",
        form,
        title="Cancel invoice",
        action_url=reverse("invoice_cancel", args=[reference]),
    )


@login_required
@require_http_methods(["GET", "POST"])
def invoice_payment_approve(request, reference):
    if not _require_capability(request, "approve_invoice_payment"):
        return render_access_denied(request)
    obj = _get_scoped_or_404(request.user, "invoices", reference)
    form = PaymentApprovalForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.approve_invoice_for_payment(
                request.user, invoice=obj, notes=form.cleaned_data["notes"]
            )
        except services.WorkflowError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, "Invoice approved for payment.")
            return _detail("invoices", reference)
    return _render_action(
        request,
        "invoices",
        form,
        title="Approve invoice for payment",
        action_url=reverse("invoice_payment_approve", args=[reference]),
    )


@login_required
@require_http_methods(["GET", "POST"])
def invoice_payment_record(request, reference):
    if not _require_capability(request, "mark_invoice_paid"):
        return render_access_denied(request)
    obj = _get_scoped_or_404(request.user, "invoices", reference)
    form = PaymentRecordForm(
        request.POST or None,
        initial={"amount": obj.amount},
    )
    if request.method == "POST" and form.is_valid():
        try:
            services.record_payment(
                request.user,
                invoice=obj,
                amount=form.cleaned_data["amount"],
                reference=form.cleaned_data["reference"],
                method=form.cleaned_data["method"],
                paid_at=form.cleaned_data["paid_at"],
                notes=form.cleaned_data["notes"],
            )
        except services.WorkflowError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, "Payment recorded.")
            return _detail("invoices", reference)
    return _render_action(
        request,
        "invoices",
        form,
        title="Record payment",
        action_url=reverse("invoice_payment_record", args=[reference]),
    )


@login_required
@require_http_methods(["GET", "POST"])
def invoice_credit_note(request, reference):
    if not _require_capability(request, "review_invoice"):
        return render_access_denied(request)
    obj = _get_scoped_or_404(request.user, "invoices", reference)
    form = CreditNoteForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.record_credit_note(
                request.user,
                invoice=obj,
                reference=form.cleaned_data["reference"],
                amount=form.cleaned_data["amount"],
                reason=form.cleaned_data["reason"],
            )
        except services.WorkflowError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, "Credit note recorded.")
            return _detail("invoices", reference)
    return _render_action(
        request,
        "invoices",
        form,
        title="Record supplier credit note",
        action_url=reverse("invoice_credit_note", args=[reference]),
    )


# ---------------------------------------------------------------------------
# Stock adjustments and reconciliation
# ---------------------------------------------------------------------------
@login_required
@require_http_methods(["GET", "POST"])
def stock_adjustment_request(request):
    if not _require_capability(request, "manage_stock"):
        return render_access_denied(request)
    initial = {}
    if request.method != "POST":
        material_id = request.GET.get("material", "").strip()
        if material_id:
            initial["material"] = material_id
        delta = request.GET.get("delta", "").strip()
        if delta:
            initial["delta"] = delta
    form = StockAdjustmentRequestForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        try:
            adjustment = services.request_stock_adjustment(
                request.user,
                material=form.cleaned_data["material"],
                delta=form.cleaned_data["delta"],
                reason_code=form.cleaned_data["reason_code"],
                note=form.cleaned_data["note"],
                batch=form.cleaned_data["batch"],
            )

        except services.WorkflowError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, "Stock adjustment submitted for approval.")
            return redirect("stock_adjustment_detail", pk=adjustment.pk)
    return _render_action(
        request,
        "stock",
        form,
        title="Request stock adjustment",
        action_url=reverse("stock_adjustment_request"),
    )


@login_required
@require_http_methods(["GET", "POST"])
def stock_adjustment_detail(request, pk):
    adjustment = get_object_or_404(StockAdjustment, pk=pk)
    if not (
        _require_capability(request, "manage_stock")
        or _require_capability(request, "approve_stock_adjustment")
    ):
        return render_access_denied(request)
    decision_form = StockAdjustmentDecisionForm()
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "decide":
                decision_form = StockAdjustmentDecisionForm(request.POST)
                if decision_form.is_valid():
                    services.decide_stock_adjustment(
                        request.user,
                        adjustment=adjustment,
                        decision=decision_form.cleaned_data["decision"],
                        notes=decision_form.cleaned_data["notes"],
                    )
                    messages.success(request, "Adjustment decision recorded.")
                    return redirect("stock_adjustment_detail", pk=pk)
            elif action == "post":
                services.post_stock_adjustment(request.user, adjustment=adjustment)
                messages.success(request, "Adjustment posted to stock.")
                return redirect("stock_adjustment_detail", pk=pk)
        except services.WorkflowError as error:
            messages.error(request, str(error))
    return render(
        request,
        "operations/stock_adjustment_detail.html",
        {
            "adjustment": adjustment,
            "decision_form": decision_form,
            "role": _role_context(request.user),
            "nav_modules": _base(request, "stock")[1],
            "active_module": "stock",
        },
    )


@login_required
def stock_reconcile(request):
    if not _require_capability(request, "manage_stock"):
        return render_access_denied(request)
    reports = []
    for material in Material.objects.order_by("code"):
        report = services.reconcile_stock(material)
        report["suggested_delta"] = -report["drift"]
        reports.append(report)
    return render(
        request,
        "operations/stock_reconcile.html",
        {
            "reports": reports,
            "role": _role_context(request.user),
            "nav_modules": _base(request, "stock")[1],
            "active_module": "stock",
        },
    )


# ---------------------------------------------------------------------------
# SAP queue
# ---------------------------------------------------------------------------
@login_required
def sap_queue(request):
    if not has_capability(request.user, "view_sap_queue"):
        return render_access_denied(request)
    queryset = SapPosting.objects.select_related("requested_by").order_by(
        "-requested_at"
    )
    status = request.GET.get("status", "").strip()
    kind = request.GET.get("kind", "").strip()
    if status:
        queryset = queryset.filter(status=status)
    if kind:
        queryset = queryset.filter(kind=kind)
    page_obj = Paginator(queryset, setting("PAGE_SIZE")).get_page(
        request.GET.get("page")
    )
    return render(
        request,
        "operations/sap_queue.html",
        {
            "page_obj": page_obj,
            "status": status,
            "kind": kind,
            "status_choices": SapPosting.Status.choices,
            "kind_choices": SapPosting.Kind.choices,
            "role": _role_context(request.user),

            "nav_modules": [],
            "active_module": "sap",
        },
    )


@login_required
@require_POST
def sap_posting_action(request, pk):
    posting = get_object_or_404(SapPosting, pk=pk)
    action = request.POST.get("action")
    try:
        if action == "retry":
            if not has_capability(request.user, "manage_sap"):
                return render_access_denied(request)
            services.retry_sap_posting(request.user, posting=posting)
            messages.success(request, "SAP posting queued for retry.")
        elif action == "cancel":
            if not has_capability(request.user, "manage_sap"):
                return render_access_denied(request)
            services.cancel_sap_posting(
                request.user,
                posting=posting,
                reason=request.POST.get("reason", ""),
            )
            messages.success(request, "SAP posting cancelled.")
        elif action == "reconcile":
            if not has_capability(request.user, "manage_sap"):
                return render_access_denied(request)
            form = SapReconcileForm(request.POST)
            if form.is_valid():
                services.reconcile_sap_posting(
                    request.user,
                    posting=posting,
                    document_number=form.cleaned_data["document_number"],
                    notes=form.cleaned_data["notes"],
                )
                messages.success(request, "SAP posting reconciled.")
            else:
                messages.error(request, "Enter the SAP document number.")
    except services.WorkflowError as error:
        messages.error(request, str(error))
    return redirect("sap_queue")


@login_required
@require_POST
def sap_retry_failed(request):
    if not has_capability(request.user, "manage_sap"):
        return render_access_denied(request)
    postings = SapPosting.objects.filter(
        status__in=[SapPosting.Status.FAILED, SapPosting.Status.DEFERRED]
    )
    retried = 0
    for posting in postings:
        try:
            services.retry_sap_posting(request.user, posting=posting)
            retried += 1
        except services.WorkflowError:
            continue
    messages.success(request, f"{retried} posting{'s' if retried != 1 else ''} queued for retry.")
    return redirect("sap_queue")


# ---------------------------------------------------------------------------
# Client decisions, exceptions, audit, health, notifications
# ---------------------------------------------------------------------------
@login_required
def client_decisions(request):
    if not has_capability(request.user, "manage_client_decisions"):
        return render_access_denied(request)
    decisions = ClientDecision.objects.all()
    return render(
        request,
        "operations/client_decisions.html",
        {
            "decisions": decisions,
            "role": _role_context(request.user),
            "nav_modules": [],
            "active_module": "decisions",
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def client_decision_confirm(request, pk):
    if not has_capability(request.user, "manage_client_decisions"):
        return render_access_denied(request)
    decision = get_object_or_404(ClientDecision, pk=pk)
    form = ClientDecisionForm(
        request.POST or None,
        initial={
            "status": ClientDecision.Status.CONFIRMED,
            "decision": decision.description,
        },
    )
    if request.method == "POST" and form.is_valid():
        decision.status = form.cleaned_data["status"]
        decision.decision = form.cleaned_data["decision"]
        decision.evidence = {"reference": form.cleaned_data["evidence"]}
        decision.confirmed_by = request.user
        decision.confirmed_at = timezone.now()
        decision.version += 1
        decision.save()
        messages.success(request, "Client decision recorded.")
        return redirect("client_decisions")
    return render(
        request,
        "operations/action_form.html",
        {
            "module": {
                "key": "decisions",
                "label": "Client decisions",
                "url": reverse("client_decisions"),
            },
            "form": form,
            "title": f"Client decision: {decision.label}",
            "description": decision.description,
            "action_url": reverse("client_decision_confirm", args=[decision.pk]),
            "submit_label": "Record decision",
            "cancel_url": reverse("client_decisions"),
            "role": _role_context(request.user),
            "nav_modules": [],
            "active_module": "decisions",
        },
    )



@login_required
def operations_home(request):
    if has_capability(request.user, "view_exceptions"):
        return redirect("exceptions")
    if has_capability(request.user, "view_sap_queue"):
        return redirect("sap_queue")
    if has_capability(request.user, "manage_client_decisions"):
        return redirect("client_decisions")
    if has_capability(request.user, "view_audit"):
        return redirect("audit_log")
    return render_access_denied(request)


def _build_exception_items():
    items = []
    for obj in PurchaseRequest.objects.filter(
        status__in=[PurchaseRequest.Status.RETURNED, PurchaseRequest.Status.REJECTED]
    ):
        items.append(
            {
                "reference": obj.reference,
                "module": "requests",
                "reason": obj.get_status_display(),
                "age": (timezone.now() - obj.updated_at).days,
            }
        )
    for obj in PurchaseOrder.objects.filter(status=PurchaseOrder.Status.REJECTED):
        items.append(
            {
                "reference": obj.reference,
                "module": "orders",
                "reason": "Rejected order",
                "age": (timezone.now() - obj.updated_at).days,
            }
        )
    for obj in Delivery.objects.filter(status=Delivery.Status.PENDING_INSPECTION):
        items.append(
            {
                "reference": obj.reference,
                "module": "deliveries",
                "reason": "Pending inspection",
                "age": (timezone.now() - obj.created_at).days,
            }
        )
    for obj in IssueSlip.objects.filter(status=IssueSlip.Status.DISPUTED):
        items.append(
            {
                "reference": obj.reference,
                "module": "issues",
                "reason": "Disputed issue",
                "age": (timezone.now() - obj.issued_at).days,
            }
        )
    for obj in Invoice.objects.filter(
        status__in=[
            Invoice.Status.DISPUTED,
            Invoice.Status.ON_HOLD,
            Invoice.Status.RETURNED,
        ]
    ):
        items.append(
            {
                "reference": obj.reference,
                "module": "invoices",
                "reason": obj.get_status_display(),
                "age": (timezone.now() - obj.updated_at).days,
            }
        )
    for obj in SapPosting.objects.filter(
        status__in=[SapPosting.Status.FAILED, SapPosting.Status.DEFERRED]
    ):
        items.append(
            {
                "reference": obj.object_reference,
                "module": "sap",
                "reason": f"SAP {obj.status}",
                "age": (timezone.now() - obj.requested_at).days,
            }
        )
    for obj in StockReservation.objects.filter(
        status=StockReservation.Status.ACTIVE,
        expires_at__lte=timezone.now() + timedelta(days=2),
    ):
        items.append(
            {
                "reference": obj.material.code,
                "module": "stock",
                "reason": "Reservation expiring",
                "age": 0,
            }
        )
    for obj in StockAdjustment.objects.filter(
        status=StockAdjustment.Status.PENDING
    ):
        items.append(
            {
                "reference": obj.material.code,
                "module": "stock_adjustment",
                "reason": f"Stock adjustment pending: {obj.delta:+}",
                "age": (timezone.now() - obj.requested_at).days,
                "pk": obj.pk,
            }
        )
    for obj in PurchaseRequest.objects.filter(
        status=PurchaseRequest.Status.PENDING_ODM
    ):
        items.append(
            {
                "reference": obj.reference,
                "module": "requests",
                "reason": "Purchase request awaiting ODM decision",
                "age": (timezone.now() - obj.updated_at).days,
            }
        )
    for obj in PurchaseOrder.objects.filter(
        status__in=[
            PurchaseOrder.Status.SITE_REVIEW,
            PurchaseOrder.Status.STRATEGIC_APPROVAL,
        ]
    ):
        items.append(
            {
                "reference": obj.reference,
                "module": "orders",
                "reason": f"Order awaiting {obj.get_status_display().lower()}",
                "age": (timezone.now() - obj.updated_at).days,
            }
        )
    for obj in Invoice.objects.filter(
        status__in=[
            Invoice.Status.LOGGED,
            Invoice.Status.HANDED_OFF,
            Invoice.Status.MATCHED,
        ]
    ):
        items.append(
            {
                "reference": obj.reference,
                "module": "invoices",
                "reason": f"Invoice {obj.get_status_display().lower()}",
                "age": (timezone.now() - obj.updated_at).days,
            }
        )
    for obj in Delivery.objects.filter(
        status__in=[
            Delivery.Status.PARTIALLY_ACCEPTED,
            Delivery.Status.REJECTED,
        ],
        quantity_rejected__gt=0,
        rejection_disposition="",
    ):
        items.append(
            {
                "reference": obj.reference,
                "module": "deliveries",
                "reason": f"Rejected quantity awaiting disposition ({obj.quantity_rejected})",
                "age": (timezone.now() - obj.created_at).days,
            }
        )
    for obj in MaterialNeed.objects.filter(
        status__in=[
            MaterialNeed.Status.OPEN,
            MaterialNeed.Status.CONVERTED,
        ],
        updated_at__lte=timezone.now() - timedelta(days=3),
    ):
        items.append(
            {
                "reference": obj.reference,
                "module": "needs",
                "reason": f"Need stalled in {obj.get_status_display().lower()}",
                "age": (timezone.now() - obj.updated_at).days,
            }
        )
    items.sort(key=lambda item: item["age"], reverse=True)
    return items


@login_required
def exceptions(request):
    if not has_capability(request.user, "view_exceptions"):
        return render_access_denied(request)
    cache_key = f"sia:exceptions:{request.user.pk}"
    items = cache.get(cache_key)
    if items is None:
        items = _build_exception_items()
        cache.set(cache_key, items, 60)

    return render(
        request,
        "operations/exceptions.html",
        {
            "items": items,
            "role": _role_context(request.user),
            "nav_modules": [],
            "active_module": "exceptions",
        },
    )


@login_required
def audit_log(request):
    if not has_capability(request.user, "view_audit"):
        return render_access_denied(request)
    queryset = AuditLog.objects.select_related("actor").order_by("-created_at")
    query = request.GET.get("q", "").strip()
    event = request.GET.get("event", "").strip()
    date_from = parse_date(request.GET.get("date_from", "").strip())
    date_to = parse_date(request.GET.get("date_to", "").strip())
    if query:
        queryset = queryset.filter(
            Q(record_reference__icontains=query)
            | Q(details__icontains=query)
            | Q(action__icontains=query)
        )

    if event:
        queryset = queryset.filter(event=event)
    if date_from:
        queryset = queryset.filter(created_at__date__gte=date_from)
    if date_to:
        queryset = queryset.filter(created_at__date__lte=date_to)
    page_obj = Paginator(queryset, setting("PAGE_SIZE")).get_page(
        request.GET.get("page")
    )
    event_choices = (
        AuditLog.objects.exclude(event="")
        .values_list("event", flat=True)
        .distinct()
        .order_by("event")
    )
    return render(
        request,
        "operations/audit_log.html",
        {
            "page_obj": page_obj,
            "query": query,
            "event": event,
            "date_from": request.GET.get("date_from", ""),
            "date_to": request.GET.get("date_to", ""),
            "event_choices": event_choices,
            "role": _role_context(request.user),
            "nav_modules": [],
            "active_module": "audit",
        },
    )


@login_required
def account_health(request):
    from accounts.roles import capability_label, capabilities_for, role_by_slug

    role_slugs = list(request.user.groups.values_list("name", flat=True))
    capabilities = set()
    for slug in role_slugs:
        capabilities.update(capabilities_for(slug))
    ordered_capabilities = sorted(capabilities)
    return render(
        request,
        "operations/account_health.html",
        {
            "roles": [role_by_slug(role) for role in role_slugs if role_by_slug(role)],
            "capabilities": ordered_capabilities,
            "capability_items": [
                {"slug": slug, "label": capability_label(slug)}
                for slug in ordered_capabilities
            ],
            "profile": getattr(request.user, "profile", None),
            "role": _role_context(request.user),
            "nav_modules": [],
            "active_module": "account",
        },
    )


@login_required
def notifications(request):
    items = Notification.objects.filter(recipient=request.user).order_by("-created_at")
    return render(
        request,
        "operations/notifications.html",
        {
            "notifications": items,
            "role": _role_context(request.user),
            "nav_modules": [],
            "active_module": "notifications",
        },
    )


@login_required
@require_POST
def notification_read(request, pk):
    notification = get_object_or_404(
        Notification, pk=pk, recipient=request.user
    )
    if notification.read_at is None:
        notification.read_at = timezone.now()
        notification.save(update_fields=["read_at"])
        from .context_processors import invalidate_unread_notification_count

        invalidate_unread_notification_count(request.user.pk)
    next_url = (request.POST.get("next") or "").strip()
    if next_url and url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect(next_url)
    return redirect("notifications")


@login_required
@require_POST
def notification_mark_all(request):
    Notification.objects.filter(
        recipient=request.user, read_at__isnull=True
    ).update(read_at=timezone.now())
    from .context_processors import invalidate_unread_notification_count

    invalidate_unread_notification_count(request.user.pk)
    messages.success(request, "All notifications marked as read.")
    return redirect("notifications")


# ---------------------------------------------------------------------------
# AI and rules
# ---------------------------------------------------------------------------
@login_required
@require_POST
def ai_review_request(request, module, reference):
    if not has_capability(request.user, "request_ai_review"):
        return render_access_denied(request)
    obj = _get_scoped_or_404(request.user, module, reference)
    try:
        review = ai.request_review(request.user, obj=obj, stage=module)
        ai.process_review(review)
    except ai.AIError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Advisory AI review queued and completed.")
    return _detail(module, reference)


@login_required
@require_POST
def ai_review_decide(request, pk):
    review = get_object_or_404(AIReview, pk=pk)
    scope = {
        "PurchaseRequest": ("requests", PurchaseRequest),
        "PurchaseOrder": ("orders", PurchaseOrder),
        "Invoice": ("invoices", Invoice),
        "MaterialNeed": ("needs", MaterialNeed),
    }.get(review.object_type)
    if scope is None:
        raise Http404("Unsupported AI review scope.")
    module, model = scope
    parent = get_object_or_404(model, pk=review.object_id)
    _get_scoped_or_404(request.user, module, parent.reference)
    form = AIDecisionForm(request.POST)

    if not form.is_valid():
        messages.error(request, "Choose a valid AI decision.")
    else:
        try:
            ai.decide_review(
                request.user,
                review=review,
                decision=form.cleaned_data["decision"],
                reason=form.cleaned_data["reason"],
            )
        except ai.AIError as error:
            messages.error(request, str(error))
        else:
            messages.success(request, "AI review decision recorded.")
    if review.object_type == "PurchaseRequest":
        obj = PurchaseRequest.objects.filter(pk=review.object_id).first()
        if obj:
            return _detail("requests", obj.reference)
    if review.object_type == "PurchaseOrder":
        obj = PurchaseOrder.objects.filter(pk=review.object_id).first()
        if obj:
            return _detail("orders", obj.reference)
    if review.object_type == "Invoice":
        obj = Invoice.objects.filter(pk=review.object_id).first()
        if obj:
            return _detail("invoices", obj.reference)
    if review.object_type == "MaterialNeed":
        obj = MaterialNeed.objects.filter(pk=review.object_id).first()
        if obj:
            return _detail("needs", obj.reference)
    return redirect("dashboard")



@login_required
@require_POST
def compliance_run(request, module, reference):
    if not has_capability(request.user, "acknowledge_compliance"):
        return render_access_denied(request)
    obj = _get_scoped_or_404(request.user, module, reference)
    stage = {
        "requests": "request",
        "orders": "order",
        "deliveries": "delivery",
        "issues": "issue",
        "invoices": "invoice",
        "needs": "request",
    }.get(module, module)
    checks = compliance.run_checks(request.user, stage=stage, obj=obj)

    failures = compliance.blocking_failures(checks)
    if failures:
        messages.warning(
            request,
            "Blocking checks: " + "; ".join(check.message for check in failures),
        )
    else:
        messages.success(request, "Preflight checks completed; no blocking failures.")
    return _detail(module, reference)


# ---------------------------------------------------------------------------
# Attachments
# ---------------------------------------------------------------------------
@login_required
@require_http_methods(["GET", "POST"])
def attachment_add(request, module, reference):
    if not _require_capability(request, "manage_attachments"):
        return render_access_denied(request)
    obj = _get_scoped_or_404(request.user, module, reference)
    form = AttachmentForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        upload = form.cleaned_data["file"]
        attachment = form.save(commit=False)
        attachment.object_type = obj.__class__.__name__
        attachment.object_id = str(obj.pk)
        attachment.original_name = upload.name[:255]
        attachment.content_type = upload.content_type or "application/octet-stream"
        attachment.size_bytes = upload.size
        attachment.sha256 = hashlib.sha256(upload.read()).hexdigest()
        upload.seek(0)
        attachment.uploaded_by = request.user

        attachment.save()
        messages.success(request, "Attachment uploaded.")
        return _detail(module, reference)
    return _render_action(
        request,
        module,
        form,
        title="Attach evidence",
        action_url=reverse("attachment_add", args=[module, reference]),
    )


@login_required
def attachment_download(request, pk):
    attachment = get_object_or_404(Attachment, pk=pk)

    module_map = {
        "PurchaseOrder": ("orders", PurchaseOrder),
        "Delivery": ("deliveries", Delivery),
        "Invoice": ("invoices", Invoice),
        "PurchaseRequest": ("requests", PurchaseRequest),
        "MaterialNeed": ("needs", MaterialNeed),
    }
    scope = module_map.get(attachment.object_type)
    if scope is None:
        raise Http404("Attachment scope is not supported.")
    module, model = scope
    parent = get_object_or_404(model, pk=attachment.object_id)
    _get_scoped_or_404(request.user, module, parent.reference)
    from django.http import FileResponse

    return FileResponse(
        attachment.file.open("rb"),
        as_attachment=True,
        filename=attachment.original_name,
    )
