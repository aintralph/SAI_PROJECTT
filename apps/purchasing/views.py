from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from common.permissions import has_any_role

from .models import PurchaseOrder
from .services import (
    STRATEGIC_LEAD,
    SITE_LEAD,
    acknowledge_po,
    approve_po,
    reject_po,
    send_po,
)

PROCUREMENT_ROLES = {
    "procurement-specialist",
    "procurement-site-lead",
    "procurement-strategic-lead",
    "system-administrator",
}


def _tenant(request):
    profile = getattr(request.user, "profile", None)
    if profile is None or profile.tenant_id is None:
        raise PermissionDenied("Your account is not assigned to a tenant.")
    return profile.tenant


def _require_procurement(user):
    if not (
        has_any_role(user, PROCUREMENT_ROLES)
        or getattr(user, "is_staff", False)
        or getattr(user, "is_superuser", False)
    ):
        raise PermissionDenied("Procurement access is required.")


@login_required
def po_list(request):
    _require_procurement(request.user)
    tenant = _tenant(request)
    status = request.GET.get("status", "").strip()
    queryset = (
        PurchaseOrder.objects.filter(tenant=tenant)
        .select_related("supplier", "requisition", "site")
        .order_by("-created_at")
    )
    if status:
        queryset = queryset.filter(status=status)
    return render(
        request,
        "purchasing/list.html",
        {
            "purchase_orders": queryset[:200],
            "statuses": PurchaseOrder.Status.choices,
            "selected_status": status,
        },
    )


@login_required
def po_detail(request, public_id):
    _require_procurement(request.user)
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
    roles = set(request.user.groups.values_list("name", flat=True))
    can_site = SITE_LEAD in roles or request.user.is_staff or request.user.is_superuser
    can_strategic = (
        STRATEGIC_LEAD in roles or request.user.is_staff or request.user.is_superuser
    )
    can_approve = (
        po.status == PurchaseOrder.Status.PENDING_SITE_LEAD and can_site
    ) or (
        po.status == PurchaseOrder.Status.PENDING_STRATEGIC_LEAD
        and can_strategic
    )
    can_send = po.status == PurchaseOrder.Status.APPROVED and (
        has_any_role(request.user, PROCUREMENT_ROLES)
        or request.user.is_staff
        or request.user.is_superuser
    )
    can_acknowledge = po.status == PurchaseOrder.Status.SENT and (
        has_any_role(request.user, PROCUREMENT_ROLES)
        or request.user.is_staff
        or request.user.is_superuser
    )
    return render(
        request,
        "purchasing/detail.html",
        {
            "po": po,
            "can_approve": can_approve,
            "can_send": can_send,
            "can_acknowledge": can_acknowledge,
            "current_approval": po.current_approval,
        },
    )


@login_required
@require_POST
def po_action(request, public_id):
    _require_procurement(request.user)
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
