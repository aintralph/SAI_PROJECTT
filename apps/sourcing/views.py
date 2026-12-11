import json
from datetime import date
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Case, DecimalField, F, IntegerField, Prefetch, Sum, Value, When
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST

from apps.catalog.models import Supplier
from apps.inventory.models import StockBalance
from apps.integrations.models import OutboxEvent
from apps.integrations.supplier_demo import REVISED_QUOTE, demo_enabled, demo_events
from apps.purchasing.models import PurchaseOrder
from apps.requisitions.models import Requisition
from apps.requisitions.services import odm_approved_requisitions
from common.access import can_manage_sourcing, can_view_sourcing
from common.ai import AIProviderError

from .criteria import render_comparison_criteria
from .forms import QuotationForm, QuotationLineForm, RFQCriteriaForm, RFQForm, eligible_rfq_requisitions
from .models import Quotation, QuotationLine, RFQ
from .notes_ai import draft_supplier_instructions
from .services import award_quotation, create_rfq, record_quotation, record_rfq_outreach, update_rfq_criteria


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
        eligible_rfq_requisitions(tenant)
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
    is_post = request.method == "POST"
    form = RFQForm(request.POST if is_post else None, tenant=tenant)
    requisition_field = form.fields["requisition"]
    locked_reference = request.GET.get("requisition")
    requisition_param = locked_reference or (
        request.POST.get("requisition") if is_post else request.GET.get("preview")
    )
    selected = None
    if requisition_param:
        eligible = requisition_field.queryset.prefetch_related("lines__material")
        try:
            if requisition_param.isdecimal():
                selected = eligible.filter(pk=requisition_param).first()
            else:
                selected = eligible.filter(public_id=requisition_param).first()
        except (ValidationError, ValueError):
            selected = None

    if locked_reference and selected is None:
        messages.error(request, "This requisition is no longer available for a new RFQ.")
        return redirect("sourcing:home")

    if selected is not None:
        form.initial["requisition"] = selected.pk
    if locked_reference:
        # Bind the RFQ to the requisition from the Create RFQ link on every submission.
        requisition_field.disabled = True

    if is_post and form.is_valid():
        try:
            rfq = create_rfq(
                actor=request.user,
                requisition=form.cleaned_data["requisition"],
                due_at=form.cleaned_data.get("due_at"),
                comparison_criteria=form.cleaned_data.get("comparison_criteria", ""),
                notes=form.cleaned_data.get("notes") or "",
            )
        except ValidationError as exc:
            form.add_error(None, "; ".join(exc.messages))
        else:
            messages.success(request, f"{rfq.reference} issued.")
            return redirect(rfq)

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
            "requisition_locked": requisition_field.disabled,
            "selected_requisition": selected,
            "selected_lines": selected_lines,
            "estimated_total": estimated_total,
            "all_standard_in_stock": all_standard_in_stock,
            "supplier_count": supplier_count,
        },
    )


@login_required
@require_POST
def api_rfq_notes_draft(request):
    _require_sourcing_manage(request.user)
    tenant = _tenant(request)
    try:
        payload = json.loads(request.body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JsonResponse({"error": "Invalid request."}, status=400)
    if not isinstance(payload, dict):
        return JsonResponse({"error": "Invalid request."}, status=400)

    current = payload.get("current", "")
    requisition_id = payload.get("requisition", "")
    deadline = payload.get("due_at", "")
    if not all(isinstance(value, str) for value in (current, requisition_id, deadline)):
        return JsonResponse({"error": "Invalid request."}, status=400)

    try:
        due_at = date.fromisoformat(deadline) if deadline else None
    except ValueError:
        due_at = None

    requisition = None
    if requisition_id:
        try:
            requisition = eligible_rfq_requisitions(tenant).filter(
                public_id=requisition_id
            ).first()
        except ValidationError:
            return JsonResponse({"error": "Invalid requisition."}, status=400)
        if requisition is None:
            return JsonResponse(
                {"error": "This requisition is no longer available for a new RFQ."},
                status=404,
            )

    try:
        notes = draft_supplier_instructions(
            requisition=requisition, current=current, due_at=due_at
        )
    except (AIProviderError, TimeoutError):
        return JsonResponse(
            {"error": "AI drafting is unavailable right now. You can still edit the notes."},
            status=502,
        )
    return JsonResponse({"notes": notes})


@login_required
def rfq_detail(request, public_id):
    _require_sourcing_view(request.user)
    tenant = _tenant(request)
    rfq = get_object_or_404(
        RFQ.objects.select_related("requisition", "buyer").prefetch_related(
            "requisition__lines__material",
            Prefetch(
                "quotations",
                queryset=Quotation.objects.select_related("supplier").prefetch_related(
                    Prefetch(
                        "lines",
                        queryset=QuotationLine.objects.select_related(
                            "requisition_line__material"
                        ),
                    )
                ),
            ),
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
                "lines": lines,
                "lead_time": max(
                    (line.lead_time_days for line in lines if line.lead_time_days is not None),
                    default=None,
                ),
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
    can_manage = can_manage_sourcing(request.user) and odm_approved_requisitions().filter(
        pk=rfq.requisition_id, tenant_id=rfq.tenant_id,
    ).exists()
    return render(
        request,
        "sourcing/rfq_detail.html",
        {
            "rfq": rfq,
            "award": award,
            "comparison_criteria_html": render_comparison_criteria(rfq.comparison_criteria),
            "requisition_lines": requisition_lines,
            "requisition_line_rows": requisition_line_rows,
            "can_award": can_manage and rfq.is_open and award is None,
            "can_manage_sourcing": can_manage,
            "quotation_rows": quotation_rows,
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def rfq_edit_criteria(request, public_id):
    _require_sourcing_manage(request.user)
    rfq = get_object_or_404(RFQ, public_id=public_id, tenant=_tenant(request))
    if not rfq.is_open:
        messages.error(request, "Only an open RFQ's comparison criteria can be updated.")
        return redirect(rfq)

    is_post = request.method == "POST"
    form = RFQCriteriaForm(request.POST if is_post else None, instance=rfq)
    if is_post and form.is_valid():
        try:
            update_rfq_criteria(
                actor=request.user,
                rfq=rfq,
                comparison_criteria=form.cleaned_data["comparison_criteria"],
            )
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, "Comparison criteria saved.")
            return redirect(rfq)

    return render(request, "sourcing/rfq_criteria_form.html", {"form": form, "rfq": rfq})


@login_required
def supplier_brief(request, public_id):
    _require_sourcing_manage(request.user)
    rfq = get_object_or_404(RFQ, public_id=public_id, tenant=_tenant(request))
    if not odm_approved_requisitions().filter(pk=rfq.requisition_id, tenant_id=rfq.tenant_id).exists():
        raise PermissionDenied("ODM approval is required before sourcing this requisition.")
    lines = [f"Request for quotation {rfq.reference}"]
    if rfq.due_at:
        lines.append(f"Quotation due: {rfq.due_at:%Y-%m-%d}")
    lines.append("")
    for line in rfq.requisition.lines.select_related("material"):
        quantity = format(line.quantity.normalize(), "f")
        lines.append(f"{line.line_no}. {line.display_description} | {quantity} {line.unit}")
        if line.specification:
            lines.append(line.specification)
    if rfq.notes:
        lines.extend(["", "Supplier instructions", rfq.notes])
    response = HttpResponse("\n".join(lines), content_type="text/plain; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{rfq.reference}-supplier-brief.txt"'
    return response


@login_required
@require_POST
def record_outreach(request, public_id):
    _require_sourcing_manage(request.user)
    rfq = get_object_or_404(RFQ, public_id=public_id, tenant=_tenant(request))
    try:
        record_rfq_outreach(actor=request.user, rfq=rfq, reference=request.POST.get("reference", ""))
    except ValidationError as exc:
        messages.error(request, "; ".join(exc.messages))
    else:
        messages.success(request, "Supplier outreach reference recorded.")
    return redirect(rfq)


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
    data = request.POST if request.method == "POST" else None
    demo_packet = None
    demo_po = None
    initial = {}
    previous_lines = {}
    if demo_enabled(tenant):
        demo_po = PurchaseOrder.objects.filter(
            tenant=tenant, requisition=rfq.requisition, status=PurchaseOrder.Status.RETURNED,
        ).select_related("award__quotation").order_by("-updated_at").first()
        if demo_po:
            demo_packet = demo_events(tenant, REVISED_QUOTE).filter(
                status=OutboxEvent.Status.PUBLISHED, aggregate_id=str(demo_po.pk),
            ).first()
    if request.GET.get("demo") == "1":
        if not demo_packet:
            raise PermissionDenied("A supplier demo revision is unavailable.")
        quotation = demo_po.award.quotation
        initial = {
            "supplier": quotation.supplier_id, "reference": f"SIM-REV-{rfq.reference}",
            "currency": quotation.currency,
            "notes": demo_packet.payload.get("supplier_note", ""),
            "evidence_reference": f"Demo supplier packet {demo_packet.public_id}",
        }
        previous_lines = {
            line.requisition_line_id: {
                "unit_price": line.unit_price, "lead_time_days": line.lead_time_days,
                "warranty": line.warranty,
                **demo_packet.payload.get("updates", {}),
            } for line in quotation.lines.all()
        }
    form = QuotationForm(data, tenant=tenant, initial=initial)
    if initial:
        for name in ("supplier", "reference", "evidence_reference"):
            form.fields[name].disabled = True
    rows = [
        {"line": line, "form": QuotationLineForm(
            data, prefix=str(line.pk), initial=previous_lines.get(line.pk)
        )}
        for line in rfq.requisition.lines.all()
    ]
    if data is not None:
        header_valid = form.is_valid()
        # Validate every row so each invalid input can show an error on this response.
        lines_valid = all([row["form"].is_valid() for row in rows])
        if header_valid and lines_valid:
            try:
                quotation = record_quotation(
                    actor=request.user,
                    rfq=rfq,
                    supplier=form.cleaned_data["supplier"],
                    reference=form.cleaned_data["reference"],
                    currency=form.cleaned_data.get("currency") or "PHP",
                    valid_until=form.cleaned_data.get("valid_until"),
                    evidence_reference=form.cleaned_data.get("evidence_reference", ""),
                    notes=form.cleaned_data.get("notes") or "",
                    line_data={
                        row["line"].pk: row["form"].cleaned_data for row in rows
                    },
                )
            except ValidationError as exc:
                form.add_error(None, "; ".join(exc.messages))
            else:
                messages.success(request, f"Quotation {quotation.reference} recorded.")
                return redirect(rfq)
    return render(
        request,
        "sourcing/quotation_form.html",
        {"rfq": rfq, "form": form, "quotation_rows": rows, "demo_packet": demo_packet, "demo_revision": bool(initial)},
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
