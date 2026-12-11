from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from common.access import (
    ROLE_STOCKROOM_LEAD,
    has_role,
    can_approve_adjustment,
    can_approve_replenishment,
    can_record_issue,
    can_request_adjustment,
    can_request_issue,
    can_request_replenishment,
    can_resolve_issue_dispute,
    can_view_inventory,
    can_view_issue_request,
    can_view_requisition,
    can_view_replenishment,
    can_view_stock_adjustment,
)

from apps.requisitions.models import Requisition
from apps.requisitions.services import create_stockroom_urgency_request
from apps.workflow.models import WorkflowTask

from .forms import (
    IssueDisputeForm,
    MinimumStockForm,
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
    request_missing_stock_review,
    update_minimum_stock,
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
    movements = movements[:50]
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
            "show_minimum": has_role(request.user, ROLE_STOCKROOM_LEAD),
            "balances": balances.order_by("material__name")[:200],
            "movements": movements,
            "query": query,
            "can_request_stock": can_request_replenishment(request.user),
            "can_propose": has_role(request.user, ROLE_STOCKROOM_LEAD),
            "can_request_issue": can_request_issue(request.user),
            "can_record_issue": can_record_issue(request.user),
            "can_request_adjustment": can_request_adjustment(request.user),
            "can_approve_adjustment": can_approve_adjustment(request.user),
            "pending_issues": pending_issues,
            "disputes": disputes,
            "pending_replenishments": pending_replenishments,
            "pending_adjustments": pending_adjustments,
        },
    )


@login_required
def stock_request(request):
    """SIC creates a replenishment request; only the Lead can approve it."""

    is_lead = has_role(request.user, ROLE_STOCKROOM_LEAD)
    if not is_lead and not can_request_replenishment(request.user):
        raise PermissionDenied("Stockroom replenishment access is required.")
    tenant = _tenant(request)
    if request.method == "POST":
        form = ReplenishmentRequestForm(request.POST, tenant=tenant)
        if form.is_valid():
            try:
                service = create_stockroom_urgency_request if is_lead else create_replenishment_request
                replenishment = service(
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
                    f"{replenishment.reference} submitted for review.",
                )
                return redirect("inventory:replenishment_list")
    else:
        material_id = request.GET.get("material", "")
        initial = {"material": material_id} if is_lead and material_id.isdecimal() else {}
        form = ReplenishmentRequestForm(tenant=tenant, initial=initial)
    return render(
        request,
        "inventory/stock_request.html",
        {"form": form, "is_replenishment": True, "is_proposal": is_lead},
    )


@login_required
def replenishment_list(request):
    tenant = _tenant(request)
    is_lead = has_role(request.user, ROLE_STOCKROOM_LEAD)
    if can_approve_replenishment(request.user):
        queryset = ReplenishmentRequest.objects.filter(tenant=tenant)
    elif can_request_replenishment(request.user):
        queryset = ReplenishmentRequest.objects.filter(
            tenant=tenant, requested_by=request.user
        )
    elif is_lead:
        queryset = ReplenishmentRequest.objects.none()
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
            "is_lead": is_lead,
            "proposals": Requisition.objects.filter(
                tenant=tenant, requester=request.user, urgency_source=Requisition.UrgencySource.STOCKROOM_LEAD,
            ) if is_lead else Requisition.objects.none(),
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
    elif can_record_issue(request.user):
        queryset = IssueRequest.objects.filter(tenant=tenant)
    elif can_resolve_issue_dispute(request.user):
        queryset = IssueRequest.objects.filter(
            tenant=tenant, status__in=[IssueRequest.Status.DISPUTED, IssueRequest.Status.RESOLVED]
        )
    else:
        raise PermissionDenied("Issue access is required.")
    if request.GET.get("view") == "missing" and can_record_issue(request.user):
        queryset = queryset.filter(replenishment_review_requested_at__isnull=False, status=IssueRequest.Status.DISPUTED)
    status = request.GET.get("status", "")
    if status in IssueRequest.Status.values:
        queryset = queryset.filter(status=status)
    queryset = queryset.select_related(
        "requester", "material", "warehouse", "requisition"
    )
    return render(
        request,
        "inventory/issue_list.html",
        {
            "issues": queryset[:200],
            "statuses": IssueRequest.Status.choices,
            "selected_status": status,
            "can_record_issue": can_record_issue(request.user),
            "can_resolve_issue": can_resolve_issue_dispute(request.user),
        },
    )


@login_required
def issue_detail(request, public_id, dispute_form=None):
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
    referral_note = ""
    if issue.replenishment_review_requested_at and (
        can_record_issue(request.user) or can_resolve_issue_dispute(request.user)
    ):
        payload = WorkflowTask.objects.filter(
            tenant=tenant, task_type="issue_replenishment_review", entity_type="issue_request",
            entity_id=str(issue.pk),
        ).values_list("payload", flat=True).first()
        referral_note = (payload or {}).get("note", "")
    return render(
        request,
        "inventory/issue_detail.html",
        {
            "issue": issue,
            "dispute_form": dispute_form or IssueDisputeForm(),
            "referral_note": referral_note,
            "can_open_requisition": can_view_requisition(request.user, issue.requisition),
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
            if not can_request_issue(request.user) or issue.requester_id != request.user.pk:
                raise PermissionDenied
            form = IssueDisputeForm(request.POST)
            if not form.is_valid():
                return issue_detail(request, public_id, dispute_form=form)
            dispute_issue_request(actor=request.user, issue_request=issue, **form.cleaned_data)
        elif action == "request_replenishment_review":
            request_missing_stock_review(actor=request.user, issue_request=issue, note=note)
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


@login_required
def minimum_stock(request, public_id):
    if not has_role(request.user, ROLE_STOCKROOM_LEAD):
        raise PermissionDenied
    balance = get_object_or_404(
        StockBalance.objects.select_related("material", "warehouse"),
        public_id=public_id, tenant=_tenant(request),
    )
    form = MinimumStockForm(
        request.POST if request.method == "POST" else None,
        initial={"minimum_stock": balance.minimum_stock},
    )
    if request.method == "POST" and form.is_valid():
        update_minimum_stock(actor=request.user, balance=balance, minimum_stock=form.cleaned_data["minimum_stock"])
        messages.success(request, "Minimum stock updated.")
        return redirect("inventory:home")
    return render(request, "inventory/minimum_stock.html", {"balance": balance, "form": form})
