from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from common.access import (
    CAP_VIEW_PO_REFERENCE,
    CAP_VIEW_RECEIPT_REFERENCE,
    can_approve_po,
    can_manage_po,
    can_record_delivery,
    can_view_purchasing,
    user_capabilities,
)

from .models import PurchaseOrder
from .services import (
    acknowledge_po,
    approve_po,
    reject_po,
    send_po,
)


def _tenant(request):
    profile = getattr(request.user, "profile", None)
    if profile is None or profile.tenant_id is None:
        raise PermissionDenied("Your account is not assigned to a tenant.")
    return profile.tenant


def _can_view_po_module(user):
    caps = user_capabilities(user)
    return (
        can_view_purchasing(user)
        or CAP_VIEW_PO_REFERENCE in caps
        or CAP_VIEW_RECEIPT_REFERENCE in caps
    )


def _require_po_view(user):
    if not _can_view_po_module(user):
        raise PermissionDenied("Purchasing access is required.")


@login_required
def po_list(request):
    _require_po_view(request.user)
    tenant = _tenant(request)
    status = request.GET.get("status", "").strip()
    queryset = (
        PurchaseOrder.objects.filter(tenant=tenant)
        .select_related("supplier", "requisition", "site")
        .order_by("-created_at")
    )
    if status:
        queryset = queryset.filter(status=status)
    can_manage = can_manage_po(request.user)
    items = list(queryset[:200])
    for po in items:
        if can_approve_po(request.user, po):
            po.action_label = "Review"
        elif can_manage and po.status == PurchaseOrder.Status.APPROVED:
            po.action_label = "Send"
        elif can_manage and po.status == PurchaseOrder.Status.SENT:
            po.action_label = "Acknowledge"
        else:
            po.action_label = "View"
    return render(
        request,
        "purchasing/list.html",
        {
            "purchase_orders": items,
            "statuses": PurchaseOrder.Status.choices,
            "selected_status": status,
            "can_manage_po": can_manage,
        },
    )


@login_required
def po_detail(request, public_id):
    _require_po_view(request.user)
    tenant = _tenant(request)
    po = get_object_or_404(
        PurchaseOrder.objects.select_related(
            "supplier", "requisition", "site", "award", "award__quotation"
        ).prefetch_related(
            "lines__material",
            "approvals__approver",
            "requisition__lines__material",
        ),
        public_id=public_id,
        tenant=tenant,
    )
    return render(
        request,
        "purchasing/detail.html",
        {
            "po": po,
            "can_approve": can_approve_po(request.user, po),
            "can_review_po": can_approve_po(request.user, po)
            and po.status == PurchaseOrder.Status.PENDING_SITE_LEAD,
            "can_final_approve": can_approve_po(request.user, po)
            and po.status == PurchaseOrder.Status.PENDING_STRATEGIC_LEAD,
            "can_send": po.status == PurchaseOrder.Status.APPROVED
            and can_manage_po(request.user),
            "can_acknowledge": po.status == PurchaseOrder.Status.SENT
            and can_manage_po(request.user),
            "can_record_delivery": can_record_delivery(request.user)
            and po.status
            in {
                PurchaseOrder.Status.APPROVED,
                PurchaseOrder.Status.SENT,
                PurchaseOrder.Status.CONFIRMED,
                PurchaseOrder.Status.PARTIALLY_RECEIVED,
            },
            "current_approval": po.current_approval,
            "deliveries": po.deliveries.select_related("warehouse").order_by(
                "-received_at"
            ),
        },
    )


@login_required
@require_POST
def po_action(request, public_id):
    _require_po_view(request.user)
    tenant = _tenant(request)
    po = get_object_or_404(PurchaseOrder, public_id=public_id, tenant=tenant)
    action = request.POST.get("action", "")
    note = request.POST.get("note", "").strip()
    try:
        if action == "approve":
            approve_po(actor=request.user, purchase_order=po, note=note)
        elif action == "reject":
            reject_po(actor=request.user, purchase_order=po, note=note)
        elif action == "send":
            send_po(actor=request.user, purchase_order=po)
        elif action == "acknowledge":
            acknowledge_po(actor=request.user, purchase_order=po, note=note)
        else:
            raise ValidationError("Unknown action.")
    except ValidationError as exc:
        messages.error(request, "; ".join(exc.messages))
    else:
        messages.success(request, f"{po.reference}: {action} completed.")
    return redirect(po)
