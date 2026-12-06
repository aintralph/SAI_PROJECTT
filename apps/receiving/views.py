from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.inventory.models import Warehouse
from apps.purchasing.models import PurchaseOrder
from common.permissions import has_any_role

from .models import Delivery
from .services import (
    INSPECTION_ROLES,
    inspect_delivery,
    record_delivery,
    receive_delivery,
)

RECEIVING_ROLES = {
    "storekeeper",
    "stockroom-lead",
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


def _require_receiving(user):
    if not (
        has_any_role(user, RECEIVING_ROLES)
        or getattr(user, "is_staff", False)
        or getattr(user, "is_superuser", False)
    ):
        raise PermissionDenied("Receiving access is required.")


def _can_inspect(user):
    return bool(
        has_any_role(user, INSPECTION_ROLES)
        or getattr(user, "is_staff", False)
        or getattr(user, "is_superuser", False)
    )


@login_required
def receiving_home(request):
    _require_receiving(request.user)
    tenant = _tenant(request)
    awaiting = PurchaseOrder.objects.filter(
        tenant=tenant,
        status__in=[
            PurchaseOrder.Status.SENT,
            PurchaseOrder.Status.CONFIRMED,
            PurchaseOrder.Status.PARTIALLY_RECEIVED,
        ],
    ).select_related("supplier", "requisition")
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
            "deliveries": deliveries,
            "pending_inspection": pending,
            "can_inspect": _can_inspect(request.user),
        },
    )


@login_required
def delivery_create(request, public_id):
    _require_receiving(request.user)
    tenant = _tenant(request)
    po = get_object_or_404(
        PurchaseOrder.objects.select_related("supplier", "site").prefetch_related(
            "lines__material"
        ),
        public_id=public_id,
        tenant=tenant,
    )
    if po.status not in {
        PurchaseOrder.Status.SENT,
        PurchaseOrder.Status.CONFIRMED,
        PurchaseOrder.Status.PARTIALLY_RECEIVED,
        PurchaseOrder.Status.APPROVED,
    }:
        messages.error(request, "This purchase order is not ready for receiving.")
        return redirect(po)
    warehouses = Warehouse.objects.filter(
        tenant=tenant, site=po.site, is_active=True
    ).order_by("name")
    if not warehouses.exists():
        messages.error(request, "No active warehouse is configured for this site.")
        return redirect(po)
    if request.method == "POST":
        warehouse = get_object_or_404(
            Warehouse, pk=request.POST.get("warehouse"), tenant=tenant
        )
        lines_data = {}
        for line in po.lines.all():
            try:
                received = Decimal(
                    request.POST.get(f"received_{line.id}", "0") or "0"
                )
            except InvalidOperation:
                messages.error(request, "Enter valid quantities.")
                return redirect(request.path)
            lines_data[line.id] = {
                "received": received,
                "notes": request.POST.get(f"notes_{line.id}", ""),
            }
        try:
            delivery = record_delivery(
                actor=request.user,
                purchase_order=po,
                warehouse=warehouse,
                lines_data=lines_data,
                notes=request.POST.get("notes", "").strip(),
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
                    "remaining": max(
                        line.quantity - line.received_quantity, Decimal("0")
                    ),
                }
                for line in po.lines.all()
            ],
        },
    )


@login_required
def delivery_inspect(request, public_id):
    _require_receiving(request.user)
    if not _can_inspect(request.user):
        raise PermissionDenied("Stockroom Lead inspection access is required.")
    tenant = _tenant(request)
    delivery = get_object_or_404(
        Delivery.objects.select_related(
            "purchase_order", "supplier", "warehouse"
        ).prefetch_related("lines__purchase_order_line__material"),
        public_id=public_id,
        tenant=tenant,
    )
    if delivery.status != Delivery.Status.PENDING_INSPECTION:
        messages.error(request, "This delivery has already been inspected.")
        return redirect(delivery)
    if request.method == "POST":
        lines_data = {}
        for line in delivery.lines.all():
            try:
                accepted = Decimal(
                    request.POST.get(f"accepted_{line.id}", "0") or "0"
                )
                rejected = Decimal(
                    request.POST.get(f"rejected_{line.id}", "0") or "0"
                )
            except InvalidOperation:
                messages.error(request, "Enter valid quantities.")
                return redirect(request.path)
            lines_data[line.id] = {
                "accepted": accepted,
                "rejected": rejected,
                "reason": request.POST.get(f"reason_{line.id}", ""),
                "notes": request.POST.get(f"notes_{line.id}", ""),
            }
        try:
            inspect_delivery(
                actor=request.user,
                delivery=delivery,
                lines_data=lines_data,
                notes=request.POST.get("notes", "").strip(),
            )
        except ValidationError as exc:
            messages.error(request, "; ".join(exc.messages))
        else:
            messages.success(request, f"{delivery.reference} inspected.")
            return redirect(delivery)
    return render(
        request,
        "receiving/inspect.html",
        {"delivery": delivery, "lines": delivery.lines.all()},
    )


@login_required
def delivery_detail(request, public_id):
    _require_receiving(request.user)
    tenant = _tenant(request)
    delivery = get_object_or_404(
        Delivery.objects.select_related(
            "purchase_order", "supplier", "warehouse", "site"
        ).prefetch_related(
            "lines__purchase_order_line__material",
            "lines__inspection",
            "lines__non_conformances",
        ),
        public_id=public_id,
        tenant=tenant,
    )
    return render(
        request,
        "receiving/detail.html",
        {
            "delivery": delivery,
            "can_inspect": _can_inspect(request.user)
            and delivery.status == Delivery.Status.PENDING_INSPECTION,
        },
    )
