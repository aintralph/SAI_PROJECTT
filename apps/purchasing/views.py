from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.integrations.supplier_demo import REVISED_QUOTE, demo_events
from apps.receiving.models import Delivery
from common.access import (
    ROLE_SITE_LEAD,
    ROLE_STRATEGIC_LEAD,
    can_approve_po,
    can_manage_po,
    can_record_delivery,
    can_view_purchase_order,
    can_view_purchasing,
    can_view_receiving,
    can_view_requisition,
    po_approval_queue,
    primary_role,
    strategic_po_limits,
)

from .models import PurchaseOrder
from .services import (
    acknowledge_po,
    approve_po,
    reject_po,
    return_po,
    send_po,
)


def _tenant(request):
    profile = getattr(request.user, "profile", None)
    if profile is None or profile.tenant_id is None:
        raise PermissionDenied("Your account is not assigned to a tenant.")
    return profile.tenant


def _require_po_view(user):
    if not can_view_purchasing(user):
        raise PermissionDenied("Purchasing access is required.")


@login_required
def po_list(request):
    _require_po_view(request.user)
    tenant = _tenant(request)
    status = request.GET.get("status", "").strip()
    queryset = (
        PurchaseOrder.objects.filter(tenant=tenant)
        .select_related("supplier", "requisition")
        .only(
            "public_id", "reference", "status", "total", "currency", "created_at",
            "tenant_id", "supplier__name", "requisition__reference",
        )
        .order_by("-created_at")
    )
    role = primary_role(request.user)
    review_workspace = role in {ROLE_SITE_LEAD, ROLE_STRATEGIC_LEAD}
    authority_queue = role == ROLE_STRATEGIC_LEAD and request.GET.get("queue") == "authority"
    show_history = not review_workspace or request.GET.get("view") == "all" or bool(status)
    heading = "Purchase orders"
    if role == ROLE_SITE_LEAD:
        heading = "PO endorsements"
    elif role == ROLE_STRATEGIC_LEAD:
        heading = "PO approvals"
    if authority_queue:
        eligible = po_approval_queue(request.user, queryset)
        queryset = queryset.filter(status=PurchaseOrder.Status.PENDING_STRATEGIC_LEAD).exclude(
            pk__in=eligible.values("pk")
        )
        section = "Awaiting confirmed authority"
    elif show_history:
        if status:
            queryset = queryset.filter(status=status)
        section = "PO history"
    else:
        queryset = po_approval_queue(request.user, queryset)
        section = "Ready to endorse" if role == ROLE_SITE_LEAD else "Ready for decision"
    can_manage = can_manage_po(request.user)
    items = list(queryset[:200])
    for po in items:
        if can_approve_po(request.user, po):
            po.action_label = "Review endorsement" if role == ROLE_SITE_LEAD else "Review PO"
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
            "heading": heading,
            "section": section,
            "review_workspace": review_workspace,
            "show_history": show_history,
            "authority_queue": authority_queue,
            "statuses": PurchaseOrder.Status.choices,
            "selected_status": status,
            "can_manage_po": can_manage,
        },
    )


@login_required
def po_detail(request, public_id):
    tenant = _tenant(request)
    po = get_object_or_404(
        PurchaseOrder.objects.select_related(
            "supplier", "requisition", "site", "award__rfq", "award__quotation"
        ).prefetch_related(
            "lines__material",
            "approvals__approver",
            "requisition__lines__material",
        ),
        public_id=public_id,
        tenant=tenant,
    )
    if not can_view_purchase_order(request.user, po):
        raise PermissionDenied("Purchase order access is required.")
    deliveries = po.deliveries.select_related("warehouse").order_by("-received_at")
    demo_quote = demo_events(tenant, REVISED_QUOTE).filter(aggregate_id=str(po.pk)).first() if can_manage_po(request.user) else None
    if not can_view_receiving(request.user):
        deliveries = deliveries.filter(status__in=Delivery.ACCEPTED_STATUSES)
    can_approve = can_approve_po(request.user, po)
    pending_final_approval = po.status == PurchaseOrder.Status.PENDING_STRATEGIC_LEAD
    awaiting_authority = (
        pending_final_approval
        and primary_role(request.user) == ROLE_STRATEGIC_LEAD
        and not can_approve
    )
    approval_limit = (
        strategic_po_limits(request.user).get(po.currency) if awaiting_authority else None
    )
    return render(
        request,
        "purchasing/detail.html",
        {
            "po": po,
            "demo_quote": demo_quote,
            "can_open_requisition": can_view_requisition(request.user, po.requisition),
            "can_approve": can_approve,
            "can_review_po": can_approve and po.status == PurchaseOrder.Status.PENDING_SITE_LEAD,
            "can_final_approve": can_approve and pending_final_approval,
            "awaiting_authority": awaiting_authority,
            "approval_limit": approval_limit,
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
            "show_approvals": can_view_purchasing(request.user),
            "deliveries": deliveries,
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
        elif action == "return":
            return_po(actor=request.user, purchase_order=po, note=note)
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
