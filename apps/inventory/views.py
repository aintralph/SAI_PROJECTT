from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from common.access import (
    can_approve_adjustment,
    can_approve_replenishment,
    can_record_issue,
    can_request_adjustment,
    can_request_issue,
    can_request_replenishment,
    can_resolve_issue_dispute,
    can_view_inventory,
    can_view_issue_request,
    can_view_replenishment,
    can_view_stock_adjustment,
)

from .forms import (
    IssueRequestForm,
    ReplenishmentRequestForm,
    StockAdjustmentForm,
)
from .models import (
    IssueRequest,
    ReplenishmentRequest,
    StockAdjustment,
    StockBalance,
    StockMovement,
    Warehouse,
)
from .services import (
    acknowledge_issue_request,
    create_issue_request,
    create_replenishment_request,
    create_stock_adjustment,
    decide_replenishment,
    decide_stock_adjustment,
    dispute_issue_request,
    issue_requested_stock,
    resolve_issue_request,
)


def _tenant(request):
    profile = getattr(request.user, "profile", None)
    if profile is None or profile.tenant_id is None:
        raise PermissionDenied("Your account is not assigned to a tenant.")
    return profile.tenant


def _require_inventory(user):
    if not can_view_inventory(user):
        raise PermissionDenied("Inventory access is required.")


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
    )
    if can_request_issue(request.user):
        movements = movements.filter(created_by=request.user)
    movements = movements[:50]
    my_issues = (
        IssueRequest.objects.filter(tenant=tenant, requester=request.user)
        .select_related("material", "warehouse")
        .order_by("-created_at")[:10]
        if can_request_issue(request.user)
        else IssueRequest.objects.none()
    )
    pending_issues = (
        IssueRequest.objects.filter(
            tenant=tenant, status=IssueRequest.Status.PENDING
        ).select_related("requester", "material")
        if can_record_issue(request.user)
        else IssueRequest.objects.none()
    )
    disputes = (
        IssueRequest.objects.filter(
            tenant=tenant, status=IssueRequest.Status.DISPUTED
        ).select_related("requester", "material")
        if can_resolve_issue_dispute(request.user)
        else IssueRequest.objects.none()
    )
    pending_replenishments = (
        ReplenishmentRequest.objects.filter(
            tenant=tenant, status=ReplenishmentRequest.Status.PENDING
        ).select_related("material", "requested_by")
        if can_approve_replenishment(request.user)
        else ReplenishmentRequest.objects.none()
    )
    pending_adjustments = (
        StockAdjustment.objects.filter(
            tenant=tenant, status=StockAdjustment.Status.PENDING
        ).select_related("material", "warehouse", "requested_by")
        if can_approve_adjustment(request.user)
        else StockAdjustment.objects.none()
    )
    return render(
        request,
        "inventory/home.html",
        {
            "balances": balances.order_by("material__name")[:200],
            "movements": movements,
            "query": query,
            "can_request_stock": can_request_replenishment(request.user),
            "can_request_issue": can_request_issue(request.user),
            "can_record_issue": can_record_issue(request.user),
            "can_request_adjustment": can_request_adjustment(request.user),
            "can_approve_adjustment": can_approve_adjustment(request.user),
            "my_issues": my_issues,
            "pending_issues": pending_issues,
            "disputes": disputes,
            "pending_replenishments": pending_replenishments,
            "pending_adjustments": pending_adjustments,
        },
    )


@login_required
def stock_request(request):
    """SIC creates a replenishment request; only the Lead can approve it."""

    if not can_request_replenishment(request.user):
        raise PermissionDenied("Stockroom replenishment access is required.")
    tenant = _tenant(request)
    if request.method == "POST":
        form = ReplenishmentRequestForm(request.POST, tenant=tenant)
        if form.is_valid():
            try:
                replenishment = create_replenishment_request(
                    actor=request.user,
                    material=form.cleaned_data["material"],
                    quantity=form.cleaned_data["quantity"],
                    note=form.cleaned_data.get("note") or "",
                )
            except ValidationError as exc:
                form.add_error(None, "; ".join(exc.messages))
            else:
                messages.success(
                    request,
                    f"{replenishment.reference} submitted to the Stockroom Lead.",
                )
                return redirect("inventory:replenishment_list")
    else:
        form = ReplenishmentRequestForm(tenant=tenant)
    return render(
        request,
        "inventory/stock_request.html",
        {"form": form, "is_replenishment": True},
    )


@login_required
def replenishment_list(request):
    tenant = _tenant(request)
    if can_approve_replenishment(request.user):
        queryset = ReplenishmentRequest.objects.filter(tenant=tenant)
    elif can_request_replenishment(request.user):
        queryset = ReplenishmentRequest.objects.filter(
            tenant=tenant, requested_by=request.user
        )
    else:
        raise PermissionDenied("Replenishment access is required.")
    queryset = queryset.select_related(
        "material", "requested_by", "decided_by", "requisition"
    )
    return render(
        request,
        "inventory/replenishment_list.html",
        {
            "requests": queryset,
            "can_approve": can_approve_replenishment(request.user),
        },
    )


@login_required
@require_POST
def replenishment_action(request, public_id):
    tenant = _tenant(request)
    replenishment = get_object_or_404(
        ReplenishmentRequest, public_id=public_id, tenant=tenant
    )
    if not can_view_replenishment(request.user, replenishment):
        raise PermissionDenied("Replenishment access is required.")
    try:
        decide_replenishment(
            actor=request.user,
            request=replenishment,
            decision=request.POST.get("decision", ""),
            note=request.POST.get("note", "").strip(),
        )
    except ValidationError as exc:
        messages.error(request, "; ".join(exc.messages))
    else:
        messages.success(
            request, f"{replenishment.reference}: decision recorded."
        )
    return redirect("inventory:replenishment_list")


@login_required
def issue_create(request):
    if not can_request_issue(request.user):
        raise PermissionDenied("Requestor stock-issue access is required.")
    tenant = _tenant(request)
    if request.method == "POST":
        form = IssueRequestForm(request.POST, tenant=tenant, user=request.user)
        if form.is_valid():
            try:
                issue = create_issue_request(
                    actor=request.user,
                    material=form.cleaned_data["material"],
                    quantity=form.cleaned_data["quantity"],
                    requisition=form.cleaned_data.get("requisition"),
                    note=form.cleaned_data.get("note") or "",
                )
            except ValidationError as exc:
                form.add_error(None, "; ".join(exc.messages))
            else:
                messages.success(
                    request, f"{issue.reference} submitted to the stockroom."
                )
                return redirect(issue)
    else:
        form = IssueRequestForm(tenant=tenant, user=request.user)
    return render(
        request,
        "inventory/issue_form.html",
        {"form": form},
    )


@login_required
def issue_list(request):
    tenant = _tenant(request)
    if can_request_issue(request.user):
        queryset = IssueRequest.objects.filter(
            tenant=tenant, requester=request.user
        )
    elif can_record_issue(request.user) or can_resolve_issue_dispute(request.user):
        queryset = IssueRequest.objects.filter(tenant=tenant)
    else:
        raise PermissionDenied("Issue access is required.")
    queryset = queryset.select_related(
        "requester", "material", "warehouse", "requisition"
    )
    return render(
        request,
        "inventory/issue_list.html",
        {
            "issues": queryset[:200],
            "can_record_issue": can_record_issue(request.user),
            "can_resolve_issue": can_resolve_issue_dispute(request.user),
        },
    )


@login_required
def issue_detail(request, public_id):
    tenant = _tenant(request)
    issue = get_object_or_404(
        IssueRequest.objects.select_related(
            "requester", "material", "warehouse", "requisition"
        ),
        public_id=public_id,
        tenant=tenant,
    )
    if not can_view_issue_request(request.user, issue):
        raise PermissionDenied("Issue access is required.")
    return render(
        request,
        "inventory/issue_detail.html",
        {
            "issue": issue,
            "can_issue_stock": can_record_issue(request.user)
            and issue.status == IssueRequest.Status.PENDING,
            "can_acknowledge": can_request_issue(request.user)
            and issue.requester_id == request.user.id
            and issue.status == IssueRequest.Status.ISSUED,
            "can_resolve": can_resolve_issue_dispute(request.user)
            and issue.status == IssueRequest.Status.DISPUTED,
            "warehouses": Warehouse.objects.filter(
                tenant=tenant, is_active=True
            ).order_by("name"),
        },
    )


@login_required
@require_POST
def issue_action(request, public_id):
    tenant = _tenant(request)
    issue = get_object_or_404(
        IssueRequest.objects.select_related("material", "requester"),
        public_id=public_id,
        tenant=tenant,
    )
    if not can_view_issue_request(request.user, issue):
        raise PermissionDenied("Issue access is required.")
    action = request.POST.get("action", "")
    note = request.POST.get("note", "").strip()
    try:
        if action == "issue":
            warehouse = get_object_or_404(
                Warehouse,
                pk=request.POST.get("warehouse"),
                tenant=tenant,
            )
            issue_requested_stock(
                actor=request.user,
                issue_request=issue,
                warehouse=warehouse,
            )
        elif action == "acknowledge":
            acknowledge_issue_request(
                actor=request.user, issue_request=issue, note=note
            )
        elif action == "dispute":
            dispute_issue_request(
                actor=request.user, issue_request=issue, note=note
            )
        elif action == "resolve":
            resolve_issue_request(
                actor=request.user, issue_request=issue, note=note
            )
        else:
            raise ValidationError("Unknown action.")
    except ValidationError as exc:
        messages.error(request, "; ".join(exc.messages))
    else:
        messages.success(request, f"{issue.reference}: action completed.")
    return redirect(issue)


@login_required
def adjustment_list(request):
    tenant = _tenant(request)
    if can_approve_adjustment(request.user):
        queryset = StockAdjustment.objects.filter(tenant=tenant)
    elif can_request_adjustment(request.user):
        queryset = StockAdjustment.objects.filter(
            tenant=tenant, requested_by=request.user
        )
    else:
        raise PermissionDenied("Stock adjustment access is required.")
    return render(
        request,
        "inventory/adjustment_list.html",
        {
            "adjustments": queryset.select_related(
                "warehouse", "material", "requested_by", "decided_by"
            ),
            "can_approve": can_approve_adjustment(request.user),
        },
    )


@login_required
def adjustment_create(request):
    if not can_request_adjustment(request.user):
        raise PermissionDenied("Stockroom adjustment access is required.")
    tenant = _tenant(request)
    if request.method == "POST":
        form = StockAdjustmentForm(request.POST, tenant=tenant)
        if form.is_valid():
            try:
                adjustment = create_stock_adjustment(
                    actor=request.user,
                    warehouse=form.cleaned_data["warehouse"],
                    material=form.cleaned_data["material"],
                    quantity_delta=form.cleaned_data["quantity_delta"],
                    reason=form.cleaned_data["reason"],
                )
            except ValidationError as exc:
                form.add_error(None, "; ".join(exc.messages))
            else:
                messages.success(
                    request,
                    f"{adjustment.reference} submitted to the Stockroom Lead.",
                )
                return redirect("inventory:adjustment_list")
    else:
        form = StockAdjustmentForm(tenant=tenant)
    return render(
        request,
        "inventory/adjustment_form.html",
        {"form": form},
    )


@login_required
@require_POST
def adjustment_action(request, public_id):
    tenant = _tenant(request)
    adjustment = get_object_or_404(
        StockAdjustment, public_id=public_id, tenant=tenant
    )
    if not can_view_stock_adjustment(request.user, adjustment):
        raise PermissionDenied("Stock adjustment access is required.")
    try:
        decide_stock_adjustment(
            actor=request.user,
            adjustment=adjustment,
            decision=request.POST.get("decision", ""),
            note=request.POST.get("note", "").strip(),
        )
    except ValidationError as exc:
        messages.error(request, "; ".join(exc.messages))
    else:
        messages.success(
            request, f"{adjustment.reference}: decision recorded."
        )
    return redirect("inventory:adjustment_list")
