import json
from decimal import Decimal, InvalidOperation

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.integrations.supplier_demo import EXPECTED_DELIVERY, demo_events
from apps.inventory.models import Warehouse
from apps.purchasing.models import PurchaseOrder
from common.access import (
    can_acknowledge_delivery,
    can_inspect_delivery,
    can_record_delivery,
    can_view_purchase_order,
    can_view_delivery,
    can_view_own_deliveries,
    can_view_receiving,
)
from common.writing_ai import writing_suggestion

from .inspection_ai import INSPECTION_GUIDANCE, inspection_writing_context
from .models import Delivery, uses_piece_counts
from .services import (
    RECORDABLE_PO_STATUSES,
    acknowledge_delivery_end_user,
    inspect_delivery,
    record_delivery,
    remaining_po_quantity,
)


def _tenant(request):
    profile = getattr(request.user, "profile", None)
    if profile is None or profile.tenant_id is None:
        raise PermissionDenied("Your account is not assigned to a tenant.")
    return profile.tenant


def _require_receiving(user):
    if not can_view_receiving(user):
        raise PermissionDenied("Receiving access is required.")


def _require_record_delivery(user):
    if not can_record_delivery(user):
        raise PermissionDenied("Stockroom delivery-recording access is required.")


def _require_inspection(user):
    if not can_inspect_delivery(user):
        raise PermissionDenied("Stockroom inspection access is required.")


def _require_delivery_view(user, delivery):
    if not can_view_delivery(user, delivery):
        raise PermissionDenied("Delivery access is required.")


@login_required
def receiving_home(request):
    _require_receiving(request.user)
    tenant = _tenant(request)
    awaiting = PurchaseOrder.objects.filter(
        tenant=tenant, status__in=PurchaseOrder.RECEIVING_STATUSES,
    ).select_related("supplier", "requisition")
    demo_orders = []
    if can_record_delivery(request.user):
        events = demo_events(tenant, EXPECTED_DELIVERY)
        event_map = {int(event.aggregate_id): event for event in events}
        demo_orders = PurchaseOrder.objects.filter(
            tenant=tenant, pk__in=event_map, status=PurchaseOrder.Status.APPROVED,
        ).exclude(deliveries__status=Delivery.Status.PENDING_INSPECTION).select_related("supplier", "award__quotation").prefetch_related("award__quotation__lines")
        for order in demo_orders:
            order.demo_warranties = list(dict.fromkeys(
                line.warranty for line in order.award.quotation.lines.all() if line.warranty
            ))
            order.demo_note = event_map[order.pk].payload.get("supplier_note", "")
    deliveries = Delivery.objects.filter(tenant=tenant).select_related(
        "purchase_order", "supplier", "warehouse"
    )[:100]
    pending = Delivery.objects.filter(
        tenant=tenant, status=Delivery.Status.PENDING_INSPECTION
    ).select_related("purchase_order", "supplier", "warehouse")
    return render(
        request,
        "receiving/home.html",
        {
            "awaiting": awaiting,
            "demo_orders": demo_orders,
            "deliveries": deliveries,
            "pending_inspection": pending,
            "can_record_delivery": can_record_delivery(request.user),
            "can_inspect": can_inspect_delivery(request.user),
        },
    )


@login_required
def my_deliveries(request):
    """Requestor-scoped delivery acceptance/dispute queue."""

    if not can_view_own_deliveries(request.user):
        raise PermissionDenied("End-user delivery access is required.")
    tenant = _tenant(request)
    deliveries = (
        Delivery.objects.filter(
            tenant=tenant,
            purchase_order__requisition__requester=request.user,
        )
        .select_related(
            "purchase_order",
            "purchase_order__requisition",
            "supplier",
            "warehouse",
        )
        .prefetch_related("lines")
        .order_by("-received_at")
    )
    return render(
        request,
        "receiving/my_deliveries.html",
        {"deliveries": deliveries},
    )


@login_required
def delivery_create(request, public_id):
    _require_record_delivery(request.user)
    tenant = _tenant(request)
    po = get_object_or_404(
        PurchaseOrder.objects.select_related("supplier", "site").prefetch_related(
            "lines__material"
        ),
        public_id=public_id,
        tenant=tenant,
    )
    if po.status not in RECORDABLE_PO_STATUSES:
        messages.error(request, "This purchase order is not ready for receiving.")
        return redirect(po)
    warehouses = Warehouse.objects.filter(
        tenant=tenant, site=po.site, is_active=True
    ).order_by("name")
    if not warehouses.exists():
        messages.error(request, "No active warehouse is configured for this site.")
        return redirect(po)
    if request.method == "POST":
        try:
            warehouse = forms.ModelChoiceField(queryset=warehouses).clean(request.POST.get("warehouse"))
        except ValidationError:
            messages.error(request, "Choose an active warehouse at the purchase order site.")
            return redirect(request.path)
        lines_data = {}
        for line in po.lines.all():
            lines_data[line.id] = {
                "received": request.POST.get(f"received_{line.id}", ""),
                "notes": request.POST.get(f"notes_{line.id}", ""),
            }
        try:
            delivery = record_delivery(
                actor=request.user,
                purchase_order=po,
                warehouse=warehouse,
                lines_data=lines_data,
                notes=request.POST.get("notes", "").strip(),
                evidence_reference=request.POST.get("evidence_reference", "").strip()[:255],
            )
        except ValidationError as exc:
            messages.error(request, "; ".join(exc.messages))
        else:
            messages.success(
                request,
                f"{delivery.reference} recorded and is pending inspection.",
            )
            return redirect(delivery)
    return render(
        request,
        "receiving/create.html",
        {
            "po": po,
            "warehouses": warehouses,
            "lines": [
                {
                    "line": line,
                    "remaining": remaining_po_quantity(line),
                    "whole_units": uses_piece_counts(line.unit),
                }
                for line in po.lines.all()
            ],
        },
    )


def _inspection_delivery(request, public_id):
    _require_inspection(request.user)
    return get_object_or_404(
        Delivery.objects.select_related(
            "purchase_order", "supplier", "warehouse"
        ).prefetch_related("lines__purchase_order_line__requisition_line"),
        public_id=public_id,
        tenant=_tenant(request),
    )


@login_required
@require_POST
def inspection_notes_draft(request, public_id):
    delivery = _inspection_delivery(request, public_id)
    if delivery.status != Delivery.Status.PENDING_INSPECTION:
        return JsonResponse({"error": "This inspection has already been posted."}, status=409)
    try:
        payload = json.loads(request.body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JsonResponse({"error": "Invalid request."}, status=400)
    if not isinstance(payload, dict):
        return JsonResponse({"error": "Invalid request."}, status=400)
    try:
        context = inspection_writing_context(delivery, payload.get("field"), payload.get("context"))
    except ValidationError as exc:
        return JsonResponse({"error": exc.messages[0]}, status=400)
    return writing_suggestion(payload, form_context=context, guidance=INSPECTION_GUIDANCE)


@login_required
def delivery_inspect(request, public_id):
    delivery = _inspection_delivery(request, public_id)
    if delivery.status != Delivery.Status.PENDING_INSPECTION:
        messages.error(request, "This delivery has already been inspected.")
        return redirect(delivery)
    lines = list(delivery.lines.all())
    lines_data = {}
    line_errors = {}
    notes = ""
    if request.method == "POST":
        notes = request.POST.get("notes", "").strip()
        for line in lines:
            accepted_input = request.POST.get(f"accepted_{line.id}", "")
            rejected_input = request.POST.get(f"rejected_{line.id}", "")
            try:
                rejected = Decimal(rejected_input)
            except InvalidOperation:
                show_rejection = False
            else:
                show_rejection = rejected.is_finite() and rejected > 0
            lines_data[line.id] = {
                "accepted": accepted_input,
                "rejected": rejected_input,
                "show_rejection": show_rejection,
                "reason": request.POST.get(f"reason_{line.id}", "") if show_rejection else "",
                "notes": request.POST.get(f"notes_{line.id}", "") if show_rejection else "",
            }
        try:
            inspect_delivery(
                actor=request.user,
                delivery=delivery,
                lines_data=lines_data,
                notes=notes,
            )
        except ValidationError as exc:
            if hasattr(exc, "error_dict"):
                line_errors = exc.message_dict
                messages.error(request, "Review the highlighted inspection lines.")
            else:
                messages.error(request, "; ".join(exc.messages))
        else:
            messages.success(request, f"{delivery.reference} inspected.")
            return redirect(delivery)
    return render(
        request,
        "receiving/inspect.html",
        {
            "delivery": delivery,
            "rows": [
                {
                    "line": line,
                    "entry": lines_data.get(line.id),
                    "max_accepted": min(line.quantity_received, remaining_po_quantity(line.purchase_order_line)),
                    "errors": line_errors.get(str(line.pk), ()),
                }
                for line in lines
            ],
            "notes": notes,
        },
    )


@login_required
def delivery_detail(request, public_id):
    tenant = _tenant(request)
    delivery = get_object_or_404(
        Delivery.objects.select_related(
            "purchase_order",
            "purchase_order__requisition",
            "supplier",
            "warehouse",
            "site",
        ).prefetch_related(
            "lines__purchase_order_line__material",
            "lines__inspection",
            "lines__non_conformances",
        ),
        public_id=public_id,
        tenant=tenant,
    )
    _require_delivery_view(request.user, delivery)
    can_inspect = (
        can_inspect_delivery(request.user)
        and delivery.status == Delivery.Status.PENDING_INSPECTION
    )
    can_end_user_act = (
        can_acknowledge_delivery(request.user, delivery)
        and delivery.status
        in {
            Delivery.Status.ACCEPTED,
            Delivery.Status.PARTIALLY_ACCEPTED,
            Delivery.Status.REJECTED,
        }
        and delivery.end_user_status == Delivery.EndUserStatus.PENDING
    )
    return render(
        request,
        "receiving/detail.html",
        {
            "delivery": delivery,
            "can_inspect": can_inspect,
            "can_record_delivery": can_record_delivery(request.user),
            "can_end_user_act": can_end_user_act,
            "show_end_user_review": can_end_user_act
            or delivery.end_user_status != Delivery.EndUserStatus.PENDING,
            "can_open_po": can_view_purchase_order(request.user, delivery.purchase_order),
        },
    )


@login_required
@require_POST
def end_user_action(request, public_id):
    tenant = _tenant(request)
    delivery = get_object_or_404(
        Delivery.objects.select_related(
            "purchase_order__requisition", "supplier", "warehouse"
        ),
        public_id=public_id,
        tenant=tenant,
    )
    if not can_acknowledge_delivery(request.user, delivery):
        raise PermissionDenied("End-user delivery acknowledgement is required.")
    decision = request.POST.get("decision", "")
    note = request.POST.get("note", "").strip()
    try:
        acknowledge_delivery_end_user(
            actor=request.user,
            delivery=delivery,
            decision=decision,
            note=note,
        )
    except ValidationError as exc:
        messages.error(request, "; ".join(exc.messages))
    else:
        messages.success(request, f"{delivery.reference}: end-user decision recorded.")
    return redirect(delivery)
