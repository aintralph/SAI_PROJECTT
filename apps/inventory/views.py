from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q
from django.shortcuts import redirect, render

from common.permissions import has_any_role

from .forms import StockUrgencyForm
from .models import StockBalance, StockMovement

INVENTORY_ROLES = {
    "storekeeper",
    "stockroom-lead",
    "procurement-specialist",
    "procurement-site-lead",
    "procurement-strategic-lead",
    "system-administrator",
}
STOCK_REQUEST_ROLES = {
    "storekeeper",
    "stockroom-lead",
    "system-administrator",
}


def _tenant(request):
    profile = getattr(request.user, "profile", None)
    if profile is None or profile.tenant_id is None:
        raise PermissionDenied("Your account is not assigned to a tenant.")
    return profile.tenant


def _require_inventory(user):
    if not (
        has_any_role(user, INVENTORY_ROLES)
        or getattr(user, "is_staff", False)
        or getattr(user, "is_superuser", False)
    ):
        raise PermissionDenied("Inventory access is required.")


def _can_request_stock(user):
    return bool(
        has_any_role(user, STOCK_REQUEST_ROLES)
        or getattr(user, "is_staff", False)
        or getattr(user, "is_superuser", False)
    )


@login_required
def inventory_home(request):
    _require_inventory(request.user)
    tenant = _tenant(request)
    query = request.GET.get("q", "").strip()
    balances = StockBalance.objects.filter(tenant=tenant).select_related(
        "material", "warehouse"
    )
    if query:
        balances = balances.filter(
            Q(material__code__icontains=query)
            | Q(material__name__icontains=query)
            | Q(warehouse__name__icontains=query)
        )
    movements = StockMovement.objects.filter(tenant=tenant).select_related(
        "material", "warehouse", "created_by"
    )[:50]
    return render(
        request,
        "inventory/home.html",
        {
            "balances": balances.order_by("material__name")[:200],
            "movements": movements,
            "query": query,
            "can_request_stock": _can_request_stock(request.user),
        },
    )


@login_required
def stock_request(request):
    _require_inventory(request.user)
    if not _can_request_stock(request.user):
        raise PermissionDenied("Stockroom access is required.")
    tenant = _tenant(request)
    if request.method == "POST":
        form = StockUrgencyForm(request.POST, tenant=tenant)
        if form.is_valid():
            from apps.requisitions.services import create_stockroom_urgency_request

            try:
                requisition = create_stockroom_urgency_request(
                    actor=request.user,
                    material=form.cleaned_data["material"],
                    quantity=form.cleaned_data["quantity"],
                    note=form.cleaned_data.get("note") or "",
                    urgent=form.cleaned_data["urgency"] == "yes",
                )
            except ValidationError as exc:
                form.add_error(None, "; ".join(exc.messages))
            else:
                messages.success(
                    request,
                    f"{requisition.reference} routed to "
                    + (
                        "Purchasing as urgent."
                        if requisition.is_urgent
                        else "ODM review."
                    ),
                )
                return redirect(requisition)
    else:
        form = StockUrgencyForm(tenant=tenant)
    return render(request, "inventory/stock_request.html", {"form": form})
