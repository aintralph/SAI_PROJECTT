from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Case, DecimalField, F, IntegerField, Sum, Value, When
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.catalog.models import Supplier
from apps.inventory.models import StockBalance
from apps.purchasing.models import PurchaseOrder
from apps.requisitions.models import Requisition
from common.access import can_manage_sourcing, can_view_sourcing

from .forms import QuotationForm, RFQForm
from .models import Quotation, RFQ
from .services import award_quotation, create_rfq, record_quotation


def _tenant(request):
    profile = getattr(request.user, "profile", None)
    if profile is None or profile.tenant_id is None:
        raise PermissionDenied("Your account is not assigned to a tenant.")
    return profile.tenant


def _require_sourcing_view(user):
    if not can_view_sourcing(user):
        raise PermissionDenied("Sourcing access is required.")


def _require_sourcing_manage(user):
    if not can_manage_sourcing(user):
        raise PermissionDenied("Procurement Specialist sourcing access is required.")


@login_required
def sourcing_home(request):
    _require_sourcing_view(request.user)
    tenant = _tenant(request)
    can_manage = can_manage_sourcing(request.user)
    approved = (
        Requisition.objects.filter(
            tenant=tenant,
            status__in=[
                Requisition.Status.APPROVED,
                Requisition.Status.URGENT,
            ],
        )
        .select_related("requester")
        .annotate(
            urgency_rank=Case(
                When(
                    is_urgent=True,
                    urgency_source=Requisition.UrgencySource.STOCKROOM_LEAD,
                    then=Value(0),
                ),
                When(is_urgent=True, then=Value(1)),
                default=Value(2),
                output_field=IntegerField(),
            )
        )
        .order_by("urgency_rank", "-created_at")
    )
    rfqs = list(
        RFQ.objects.filter(tenant=tenant)
        .select_related("requisition", "buyer")
        .prefetch_related("quotations")
        .order_by(
            "-requisition__is_urgent",
            "-requisition__urgency_source",
            "-created_at",
        )[:200]
    )
    for rfq in rfqs:
        quote_count = rfq.quotations.count()
        if can_manage and rfq.is_open:
            if quote_count == 0:
                rfq.action_label = "Record quotation"
                rfq.action_url = reverse(
                    "sourcing:quotation_create", args=[rfq.public_id]
                )
            else:
                rfq.action_label = "Compare & award"
                rfq.action_url = rfq.get_absolute_url()
        else:
            rfq.action_label = "View"
            rfq.action_url = rfq.get_absolute_url()

    purchase_orders = []
    if can_manage:
        purchase_orders = list(
            PurchaseOrder.objects.filter(tenant=tenant)
            .select_related("supplier", "requisition")
            .order_by("-created_at")[:100]
        )
        for po in purchase_orders:
            if po.status == PurchaseOrder.Status.APPROVED:
                po.action_label = "Send"
            elif po.status == PurchaseOrder.Status.SENT:
                po.action_label = "Acknowledge"
            else:
                po.action_label = "View"

    return render(
        request,
        "sourcing/home.html",
        {
            "approved_requisitions": approved,
            "rfqs": rfqs,
            "purchase_orders": purchase_orders,
            "can_manage_sourcing": can_manage,
        },
    )


@login_required
def rfq_create(request):
    _require_sourcing_manage(request.user)
    tenant = _tenant(request)
    initial = {}
    requisition_param = (
        request.POST.get("requisition")
        if request.method == "POST"
        else request.GET.get("requisition")
    )
    selected = None
    if requisition_param:
        eligible = Requisition.objects.select_related(
            "requester"
        ).prefetch_related("lines__material")
        if str(requisition_param).isdigit():
            selected = eligible.filter(
                tenant=tenant, pk=int(requisition_param)
            ).first()
        else:
            selected = eligible.filter(
                tenant=tenant, public_id=requisition_param
            ).first()
        if selected is not None:
            initial["requisition"] = selected.pk

    if request.method == "POST":
        form = RFQForm(request.POST, tenant=tenant)
        if form.is_valid():
            try:
                rfq = create_rfq(
                    actor=request.user,
                    requisition=form.cleaned_data["requisition"],
                    due_at=form.cleaned_data.get("due_at"),
                    notes=form.cleaned_data.get("notes") or "",
                )
            except ValidationError as exc:
                form.add_error(None, "; ".join(exc.messages))
            else:
                messages.success(request, f"{rfq.reference} issued.")
                return redirect(rfq)
    else:
        form = RFQForm(tenant=tenant, initial=initial)

    selected_lines = []
    all_standard_in_stock = False
    estimated_total = Decimal("0")
    if selected is not None:
        lines = list(selected.lines.all())
        estimated_total = sum(
            (line.line_total for line in lines), start=Decimal("0")
        )
        material_ids = [
            line.material_id for line in lines if line.material_id
        ]
        stock_by_material = {}
        if material_ids:
            rows = (
                StockBalance.objects.filter(
                    tenant=tenant, material_id__in=material_ids
                )
                .values("material_id")
                .annotate(
                    available=Sum(
                        F("quantity_on_hand") - F("quantity_reserved"),
                        output_field=DecimalField(
                            max_digits=18, decimal_places=4
                        ),
                    )
                )
            )
            stock_by_material = {
                row["material_id"]: row["available"] or Decimal("0")
                for row in rows
            }
        standard_lines = [line for line in lines if line.material_id]
        all_standard_in_stock = bool(standard_lines) and all(
            stock_by_material.get(line.material_id, Decimal("0"))
            >= line.quantity
            for line in standard_lines
        )
        selected_lines = [
            {
                "line": line,
                "stock_available": (
                    stock_by_material.get(line.material_id, Decimal("0"))
                    if line.material_id
                    else None
                ),
            }
            for line in lines
        ]

    supplier_count = Supplier.objects.filter(
        tenant=tenant, is_active=True
    ).count()
    return render(
        request,
        "sourcing/rfq_form.html",
        {
            "form": form,
            "selected_requisition": selected,
            "selected_lines": selected_lines,
            "estimated_total": estimated_total,
            "all_standard_in_stock": all_standard_in_stock,
            "supplier_count": supplier_count,
        },
    )


@login_required
def rfq_detail(request, public_id):
    _require_sourcing_view(request.user)
    tenant = _tenant(request)
    rfq = get_object_or_404(
        RFQ.objects.select_related("requisition", "buyer").prefetch_related(
            "requisition__lines__material",
            "quotations__supplier",
            "quotations__lines",
        ),
        public_id=public_id,
        tenant=tenant,
    )
    award = getattr(rfq, "award", None)
    quotation_rows = []
    for quotation in rfq.quotations.all():
        lines = list(quotation.lines.all())
        quotation_rows.append(
            {
                "quotation": quotation,
                "lead_time": max(
                    (line.lead_time_days for line in lines), default=0
                ),
                "warranty": next(
                    (line.warranty for line in lines if line.warranty), "—"
                ),
                "compliant": all(line.is_compliant for line in lines),
            }
        )
    requisition_lines = list(rfq.requisition.lines.all())
    material_ids = [
        line.material_id for line in requisition_lines if line.material_id
    ]
    stock_by_material = {}
    if material_ids:
        rows = (
            StockBalance.objects.filter(
                tenant=tenant, material_id__in=material_ids
            )
            .values("material_id")
            .annotate(
                available=Sum(
                    F("quantity_on_hand") - F("quantity_reserved"),
                    output_field=DecimalField(max_digits=18, decimal_places=4),
                )
            )
        )
        stock_by_material = {
            row["material_id"]: row["available"] or Decimal("0")
            for row in rows
        }
    requisition_line_rows = [
        {
            "line": line,
            "stock_available": (
                stock_by_material.get(line.material_id, Decimal("0"))
                if line.material_id
                else None
            ),
        }
        for line in requisition_lines
    ]
    return render(
        request,
        "sourcing/rfq_detail.html",
        {
            "rfq": rfq,
            "award": award,
            "requisition_lines": requisition_lines,
            "requisition_line_rows": requisition_line_rows,
            "can_award": can_manage_sourcing(request.user)
            and rfq.is_open
            and award is None,
            "can_manage_sourcing": can_manage_sourcing(request.user),
            "quotation_rows": quotation_rows,
        },
    )


@login_required
def quotation_create(request, public_id):
    _require_sourcing_manage(request.user)
    tenant = _tenant(request)
    rfq = get_object_or_404(
        RFQ.objects.select_related("requisition").prefetch_related(
            "requisition__lines__material"
        ),
        public_id=public_id,
        tenant=tenant,
    )
    if not rfq.is_open:
        messages.error(request, "This RFQ is not accepting quotations.")
        return redirect(rfq)
    if request.method == "POST":
        form = QuotationForm(request.POST, tenant=tenant)
        if form.is_valid():
            line_data = {}
            for line in rfq.requisition.lines.all():
                try:
                    price = Decimal(
                        request.POST.get(f"unit_price_{line.id}", "0") or "0"
                    )
                except InvalidOperation:
                    price = Decimal("-1")
                line_data[line.id] = {
                    "unit_price": price,
                    "lead_time_days": request.POST.get(
                        f"lead_time_days_{line.id}", "0"
                    )
                    or 0,
                    "warranty": request.POST.get(f"warranty_{line.id}", ""),
                    "is_compliant": request.POST.get(
                        f"is_compliant_{line.id}"
                    )
                    == "on",
                    "notes": request.POST.get(f"notes_{line.id}", ""),
                }
            try:
                quotation = record_quotation(
                    actor=request.user,
                    rfq=rfq,
                    supplier=form.cleaned_data["supplier"],
                    reference=form.cleaned_data["reference"],
                    currency=form.cleaned_data.get("currency") or "PHP",
                    valid_until=form.cleaned_data.get("valid_until"),
                    notes=form.cleaned_data.get("notes") or "",
                    line_data=line_data,
                )
            except ValidationError as exc:
                form.add_error(None, "; ".join(exc.messages))
            else:
                messages.success(request, f"Quotation {quotation.reference} recorded.")
                return redirect(rfq)
    else:
        form = QuotationForm(tenant=tenant)
    return render(
        request,
        "sourcing/quotation_form.html",
        {"rfq": rfq, "form": form, "lines": rfq.requisition.lines.all()},
    )


@login_required
@require_POST
def award(request, public_id):
    _require_sourcing_manage(request.user)
    tenant = _tenant(request)
    rfq = get_object_or_404(RFQ, public_id=public_id, tenant=tenant)
    quotation = get_object_or_404(
        Quotation, pk=request.POST.get("quotation_id"), rfq=rfq
    )
    try:
        _, po = award_quotation(
            actor=request.user,
            rfq=rfq,
            quotation=quotation,
            rationale=request.POST.get("rationale", "").strip(),
        )
    except ValidationError as exc:
        messages.error(request, "; ".join(exc.messages))
        return redirect(rfq)
    messages.success(request, f"Awarded. {po.reference} is awaiting approval.")
    return redirect(po)
