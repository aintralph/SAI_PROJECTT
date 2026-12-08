from decimal import Decimal
import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Case, IntegerField, Q, Value, When
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.audit.services import record_event
from apps.catalog.models import Material
from common.ai import AIProviderError
from common.permissions import (
    ROLE_ADMIN,
    ROLE_ODM,
    ROLE_PR_CREATOR,
    ROLE_PROCUREMENT,
    ROLE_REQUESTOR,
    ROLE_SITE_LEAD,
    ROLE_STRATEGIC_LEAD,
    has_any_role,
    is_staff,
)

REQUISITION_VIEW_ROLES = {
    ROLE_REQUESTOR,
    ROLE_PR_CREATOR,
    ROLE_ODM,
    ROLE_ADMIN,
}
REQUISITION_CREATE_ROLES = {
    ROLE_REQUESTOR,
    ROLE_PR_CREATOR,
    ROLE_ADMIN,
}
REQUISITION_DETAIL_ROLES = REQUISITION_VIEW_ROLES | {
    ROLE_PROCUREMENT,
    ROLE_SITE_LEAD,
    ROLE_STRATEGIC_LEAD,
}


def _require_requisition_access(user):
    if not (has_any_role(user, REQUISITION_VIEW_ROLES) or is_staff(user)):
        raise PermissionDenied("Requisition access is required.")


def _require_requisition_create(user):
    if not (has_any_role(user, REQUISITION_CREATE_ROLES) or is_staff(user)):
        raise PermissionDenied("Requisition creation access is required.")


def _require_requisition_detail(user, requisition):
    if (
        requisition.requester_id != user.id
        and not has_any_role(user, REQUISITION_DETAIL_ROLES)
        and not is_staff(user)
    ):
        raise PermissionDenied("Requisition access is required.")

from .forms import RequisitionForm, RequisitionLineFormSet
from .models import Requisition, RequisitionLine
from .services import (
    approve_requisition,
    cancel_requisition,
    reject_requisition,
    return_requisition,
    submit_requisition,
)
from .spec_ai import draft_justification, draft_specification


def _tenant(request):
    profile = getattr(request.user, "profile", None)
    if profile is None or profile.tenant_id is None:
        raise PermissionDenied("Your account is not assigned to a tenant.")
    return profile.tenant


@login_required
def requisition_list(request):
    _require_requisition_access(request.user)
    tenant = _tenant(request)
    queryset = (
        Requisition.objects.filter(tenant=tenant)
        .select_related("requester")
        .prefetch_related("lines")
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
    status = request.GET.get("status", "").strip()
    query = request.GET.get("q", "").strip()
    if status:
        queryset = queryset.filter(status=status)
    if query:
        queryset = queryset.filter(
            Q(reference__icontains=query)
            | Q(justification__icontains=query)
            | Q(lines__description__icontains=query)
            | Q(lines__specification__icontains=query)
            | Q(lines__item_type__icontains=query)
            | Q(lines__material__name__icontains=query)
            | Q(lines__material__code__icontains=query)
        ).distinct()
    return render(
        request,
        "requisitions/list.html",
        {
            "requisitions": queryset[:200],
            "statuses": Requisition.Status.choices,
            "selected_status": status,
            "query": query,
        },
    )


@login_required
def requisition_create(request):
    _require_requisition_create(request.user)
    tenant = _tenant(request)
    requisition = Requisition(
        tenant=tenant,
        requester=request.user,
    )
    if request.method == "POST":
        form = RequisitionForm(request.POST, tenant=tenant, instance=requisition)
        formset = RequisitionLineFormSet(
            request.POST, tenant=tenant, instance=requisition
        )
        if form.is_valid() and formset.is_valid():
            requisition = form.save(commit=False)
            is_urgent = form.cleaned_data["urgency"] == "yes"
            requisition.is_urgent = is_urgent
            requisition.urgency_source = (
                Requisition.UrgencySource.END_USER if is_urgent else ""
            )
            requisition.save()
            formset.instance = requisition
            lines = formset.save(commit=False)
            for deleted in formset.deleted_objects:
                deleted.delete()
            for index, line in enumerate(lines, start=1):
                line.requisition = requisition
                line.line_no = index
                if line.item_type == RequisitionLine.ItemType.NON_STANDARD:
                    material = Material.objects.create(
                        tenant=tenant,
                        code=f"NS-{requisition.reference}-{index:02d}"[:60],
                        name=(line.description or "Non-standard item")[:200],
                        unit=line.unit or "pc",
                        is_non_standard=True,
                    )
                    line.material = material
                    record_event(
                        actor=request.user,
                        tenant=tenant,
                        action="material.non_standard_created",
                        entity_type="material",
                        entity_id=material.code,
                        summary=f"Created non-standard material for {requisition.reference}",
                        after={
                            "material_id": material.id,
                            "requisition": requisition.reference,
                            "unit": material.unit,
                        },
                    )
                line.save()
            record_event(
                actor=request.user,
                tenant=tenant,
                action="requisition.created",
                entity_type="requisition",
                entity_id=requisition.reference,
                summary=f"Created {requisition.reference}",
                after={
                    "status": requisition.status,
                    "lines": len(lines),
                },
            )
            save_action = request.POST.get("save_action", "draft")
            if save_action == "submit":
                try:
                    submit_requisition(
                        requisition,
                        request.user,
                        form.cleaned_data.get("justification", ""),
                    )
                except ValidationError as exc:
                    messages.error(request, "; ".join(exc.messages))
                    messages.success(
                        request,
                        f"{requisition.reference} saved as a draft.",
                    )
                else:
                    messages.success(
                        request,
                        (
                            f"{requisition.reference} submitted directly to Purchasing."
                            if requisition.is_urgent
                            else f"{requisition.reference} submitted for review."
                        ),
                    )
            else:
                messages.success(
                    request, f"{requisition.reference} saved as a draft."
                )
            return redirect(requisition)
    else:
        form = RequisitionForm(tenant=tenant, instance=requisition)
        formset = RequisitionLineFormSet(tenant=tenant, instance=requisition)
    return render(
        request,
        "requisitions/form.html",
        {
            "form": form,
            "formset": formset,
            "currency": tenant.default_currency,
        },
    )


@login_required
def requisition_detail(request, public_id):
    tenant = _tenant(request)
    requisition = get_object_or_404(
        Requisition.objects.select_related("requester").prefetch_related(
            "lines__material", "events__actor"
        ),
        public_id=public_id,
        tenant=tenant,
    )
    _require_requisition_detail(request.user, requisition)
    can_approve = requisition.status in {
        Requisition.Status.SUBMITTED,
        Requisition.Status.IN_REVIEW,
    } and has_any_role(
        request.user,
        {
            "procurement-odm",
            "procurement-site-lead",
            "procurement-strategic-lead",
        },
    )
    is_owner = requisition.requester_id == request.user.id
    return render(
        request,
        "requisitions/detail.html",
        {
            "requisition": requisition,
            "can_approve": can_approve,
            "can_edit": requisition.can_edit and is_owner,
            "can_submit": requisition.can_edit and is_owner,
            "can_cancel": is_owner
            and requisition.status
            not in {Requisition.Status.APPROVED, Requisition.Status.CANCELLED},
            "total_estimated": sum(
                (line.line_total for line in requisition.lines.all()),
                start=Decimal("0"),
            ),
        },
    )


@login_required
@require_POST
def requisition_action(request, public_id):
    tenant = _tenant(request)
    requisition = get_object_or_404(Requisition, public_id=public_id, tenant=tenant)
    _require_requisition_detail(request.user, requisition)
    action = request.POST.get("action", "")
    note = request.POST.get("note", "").strip()
    try:
        if action == "submit":
            if requisition.requester_id != request.user.id and not is_staff(
                request.user
            ):
                raise PermissionDenied
            submit_requisition(requisition, request.user, note)
        elif action == "approve":
            if not has_any_role(
                request.user,
                {
                    "procurement-odm",
                    "procurement-site-lead",
                    "procurement-strategic-lead",
                },
            ) and not is_staff(request.user):
                raise PermissionDenied
            approve_requisition(requisition, request.user, note)
        elif action == "return":
            if not has_any_role(
                request.user,
                {
                    "procurement-odm",
                    "procurement-site-lead",
                    "procurement-strategic-lead",
                },
            ) and not is_staff(request.user):
                raise PermissionDenied
            return_requisition(requisition, request.user, note)
        elif action == "reject":
            if not has_any_role(
                request.user,
                {
                    "procurement-odm",
                    "procurement-site-lead",
                    "procurement-strategic-lead",
                },
            ) and not is_staff(request.user):
                raise PermissionDenied
            reject_requisition(requisition, request.user, note)
        elif action == "cancel":
            if requisition.requester_id != request.user.id and not is_staff(
                request.user
            ):
                raise PermissionDenied
            cancel_requisition(requisition, request.user, note)
        else:
            raise ValidationError("Unknown action.")
    except (ValidationError, PermissionDenied) as exc:
        messages.error(request, "; ".join(getattr(exc, "messages", [str(exc)])))
    else:
        messages.success(request, f"{requisition.reference}: {action} completed.")
    return redirect(requisition)


@login_required
@require_POST
def api_justification_draft(request):
    _require_requisition_create(request.user)
    _tenant(request)
    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JsonResponse({"error": "Invalid request."}, status=400)
    if not isinstance(payload, dict):
        return JsonResponse({"error": "Invalid request."}, status=400)

    lines = payload.get("lines")
    if not isinstance(lines, list):
        lines = []
    try:
        justification, provider = draft_justification(
            lines=lines,
            urgency=str(payload.get("urgency") or "no"),
            needed_by=str(payload.get("needed_by") or ""),
            current=str(payload.get("current") or ""),
        )
    except AIProviderError as exc:
        return JsonResponse({"error": str(exc)}, status=502)
    return JsonResponse(
        {"justification": justification, "provider": provider}
    )


@login_required
@require_POST
def api_spec_draft(request):
    _require_requisition_create(request.user)
    _tenant(request)
    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JsonResponse({"error": "Invalid request."}, status=400)
    if not isinstance(payload, dict):
        return JsonResponse({"error": "Invalid request."}, status=400)

    try:
        specification, provider = draft_specification(
            item_name=str(payload.get("name") or ""),
            item_code=str(payload.get("code") or ""),
            item_type=str(payload.get("item_type") or "standard"),
            unit=str(payload.get("unit") or ""),
            description=str(payload.get("description") or ""),
            quantity=str(payload.get("quantity") or ""),
            estimated_unit_price=str(payload.get("estimated_unit_price") or ""),
            current=str(payload.get("current") or ""),
        )
    except AIProviderError as exc:
        return JsonResponse({"error": str(exc)}, status=502)
    return JsonResponse(
        {"specification": specification, "provider": provider}
    )
