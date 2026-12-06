from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Case, IntegerField, Value, When
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.requisitions.models import Requisition
from common.permissions import has_any_role

from .forms import QuotationForm, RFQForm
from .models import Quotation, RFQ
from .services import award_quotation, create_rfq, record_quotation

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
def sourcing_home(request):
    _require_procurement(request.user)
    tenant = _tenant(request)
    approved = (
        Requisition.objects.filter(
            tenant=tenant,
            status__in=[
                Requisition.Status.APPROVED,
                Requisition.Status.URGENT,
                Requisition.Status.SOURCING,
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
    rfqs = (
        RFQ.objects.filter(tenant=tenant)
        .select_related("requisition", "buyer")
        .prefetch_related("quotations")
        .order_by(
            "-requisition__is_urgent",
            "-requisition__urgency_source",
            "-created_at",
        )[:200]
    )
    return render(
        request,
        "sourcing/home.html",
        {"approved_requisitions": approved, "rfqs": rfqs},
    )


@login_required
def rfq_create(request):
    _require_procurement(request.user)
    tenant = _tenant(request)
    initial = {}
    requisition_id = request.GET.get("requisition")
    if requisition_id:
        selected = Requisition.objects.filter(
            tenant=tenant, public_id=requisition_id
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
    return render(request, "sourcing/rfq_form.html", {"form": form})


@login_required
def rfq_detail(request, public_id):
    _require_procurement(request.user)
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
    return render(
        request,
        "sourcing/rfq_detail.html",
        {
            "rfq": rfq,
            "award": award,
            "requisition_lines": rfq.requisition.lines.all(),
            "can_award": rfq.is_open and award is None,
            "quotation_rows": quotation_rows,
        },
    )


@login_required
def quotation_create(request, public_id):
    _require_procurement(request.user)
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
    _require_procurement(request.user)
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
