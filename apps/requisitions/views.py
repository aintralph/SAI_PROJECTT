from decimal import Decimal
import json
import logging
import re
from urllib.error import HTTPError, URLError

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Case, IntegerField, Q, Value, When
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.audit.services import record_event
from apps.catalog.models import Material
from apps.sourcing.forms import eligible_rfq_requisitions
from common.access import (
    CAP_MANAGE_SOURCING,
    CAP_VIEW_ALL_REQUISITIONS,
    CAP_VIEW_OPERATIONS,
    can_approve_requisition,
    can_cancel_requisition,
    can_create_requisition,
    can_manage_requisition,
    can_view_requisition,
    can_view_requisition_list,
    user_capabilities,
)
from common.ai import AIProviderError, AIResponseFormatError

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


logger = logging.getLogger(__name__)


def _require_requisition_access(user):
    if not can_view_requisition_list(user):
        raise PermissionDenied("Requisition access is required.")


def _require_requisition_create(user):
    if not can_create_requisition(user):
        raise PermissionDenied("Requisition creation access is required.")


def _require_requisition_detail(user, requisition):
    if not can_view_requisition(user, requisition):
        raise PermissionDenied("Requisition access is required.")


def _tenant(request):
    profile = getattr(request.user, "profile", None)
    if profile is None or profile.tenant_id is None:
        raise PermissionDenied("Your account is not assigned to a tenant.")
    return profile.tenant


@login_required
def requisition_list(request):
    _require_requisition_access(request.user)
    tenant = _tenant(request)
    is_odm = can_approve_requisition(request.user)
    queryset = Requisition.objects.filter(tenant=tenant).select_related("requester")
    if is_odm:
        queryset = queryset.order_by("-created_at", "-pk")
    else:
        queryset = queryset.annotate(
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
        ).order_by("urgency_rank", "-created_at")
    capabilities = user_capabilities(request.user)
    if not (
        CAP_VIEW_ALL_REQUISITIONS in capabilities
        or CAP_VIEW_OPERATIONS in capabilities
    ):
        queryset = queryset.filter(requester=request.user)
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
    items = list(queryset[:200])
    if not is_odm:
        sourceable_ids = set()
        if CAP_MANAGE_SOURCING in capabilities:
            sourceable_ids = set(eligible_rfq_requisitions(tenant).filter(
                pk__in=[req.pk for req in items],
            ).values_list("pk", flat=True))
        for req in items:
            if req.pk in sourceable_ids:
                req.action_label = "Source"
            elif can_manage_requisition(request.user, req):
                req.action_label = "Revise" if req.status == Requisition.Status.RETURNED else "Open draft"
            else:
                req.action_label = "View"
    return render(
        request,
        "requisitions/list.html",
        {
            "requisitions": items,
            "statuses": Requisition.Status.choices,
            "selected_status": status,
            "query": query,
            "is_odm": is_odm,
        },
    )


def _submission_message(requisition):
    if requisition.is_urgent:
        return (
            f"{requisition.reference} submitted to ODM for urgent review. "
            "ODM approval is required before sourcing."
        )
    return f"{requisition.reference} submitted for review."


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
                    messages.success(request, _submission_message(requisition))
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
    is_owner = requisition.requester_id == request.user.id
    can_edit = can_manage_requisition(request.user, requisition)
    can_approve = can_approve_requisition(request.user) and requisition.status in {
        Requisition.Status.SUBMITTED,
        Requisition.Status.IN_REVIEW,
    }
    return render(
        request,
        "requisitions/detail.html",
        {
            "requisition": requisition,
            "can_approve": can_approve,
            "can_create_rfq": (
                CAP_MANAGE_SOURCING in user_capabilities(request.user)
                and eligible_rfq_requisitions(tenant).filter(pk=requisition.pk).exists()
            ),
            "can_edit": can_edit,
            "can_submit": can_edit,
            "can_cancel": can_cancel_requisition(request.user, requisition),
            "is_owner": is_owner,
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
            submit_requisition(requisition, request.user, note)
        elif action == "approve":
            approve_requisition(requisition, request.user, note)
        elif action == "return":
            return_requisition(requisition, request.user, note)
        elif action == "reject":
            reject_requisition(requisition, request.user, note)
        elif action == "cancel":
            cancel_requisition(requisition, request.user, note)
        else:
            raise ValidationError("Unknown action.")
    except (ValidationError, PermissionDenied) as exc:
        messages.error(request, "; ".join(getattr(exc, "messages", [str(exc)])))
    else:
        if action == "submit":
            messages.success(request, _submission_message(requisition))
        else:
            messages.success(request, f"{requisition.reference}: {action} completed.")
    return redirect(requisition)


def _ai_lines_with_catalog(tenant, lines):
    selected = []
    for line in lines:
        if not isinstance(line, dict):
            continue
        material_id = None
        if line.get("item_type") != "non_standard" and line.get("material_id"):
            value = str(line["material_id"])
            if not re.fullmatch(r"[0-9]{1,19}", value) or not 0 < int(value) < 2**63:
                raise ValidationError("Select an available catalog material.")
            material_id = int(value)
        selected.append((line, material_id))

    materials = Material.objects.filter(
        tenant=tenant, is_active=True, is_non_standard=False,
    ).in_bulk({material_id for _, material_id in selected if material_id is not None})
    result = []
    for line, material_id in selected:
        context = {**line, "catalog_description": ""}
        if material_id is not None:
            material = materials.get(material_id)
            if material is None:
                raise ValidationError("Select an available catalog material.")
            context.update(
                name=material.name,
                code=material.code,
                item=str(material),
                unit=material.unit,
                description="",
                catalog_description=material.description,
            )
        result.append(context)
    return result


def _requisition_ai_error(request, field, exc):
    cause = exc.__cause__
    message = "AI couldn't finish the suggestion."
    if isinstance(exc, AIResponseFormatError):
        reason = "response_format"
        message = f"AI didn't return a usable {field}."
    elif isinstance(exc, TimeoutError) or (
        isinstance(cause, URLError) and isinstance(cause.reason, TimeoutError)
    ):
        reason = "timeout"
        message = "AI took too long to respond."
    elif isinstance(cause, HTTPError):
        reason = f"provider_http_{cause.code}"
    elif isinstance(cause, URLError):
        reason = "network_error"
    else:
        reason = "provider_error"
    logger.warning(
        "Requisition AI suggestion failed field=%s request_id=%s reason=%s",
        field,
        getattr(request, "request_id", None),
        reason,
    )
    return JsonResponse({"error": f"{message} Your text is still here. Try again."}, status=502)


@login_required
@require_POST
def api_justification_draft(request):
    _require_requisition_create(request.user)
    tenant = _tenant(request)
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
            lines=_ai_lines_with_catalog(tenant, lines[:25]),
            urgency=str(payload.get("urgency") or "no"),
            needed_by=str(payload.get("needed_by") or ""),
            current=str(payload.get("current") or ""),
        )
    except ValidationError as exc:
        return JsonResponse({"error": exc.messages[0]}, status=400)
    except (AIProviderError, TimeoutError) as exc:
        return _requisition_ai_error(request, "justification", exc)
    return JsonResponse(
        {"justification": justification, "provider": provider}
    )


@login_required
@require_POST
def api_spec_draft(request):
    _require_requisition_create(request.user)
    tenant = _tenant(request)
    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JsonResponse({"error": "Invalid request."}, status=400)
    if not isinstance(payload, dict):
        return JsonResponse({"error": "Invalid request."}, status=400)

    try:
        (line,) = _ai_lines_with_catalog(tenant, [payload])
        specification, provider = draft_specification(
            item_name=str(line.get("name") or ""),
            item_code=str(line.get("code") or ""),
            item_type=str(line.get("item_type") or "standard"),
            unit=str(line.get("unit") or ""),
            description=str(line.get("description") or ""),
            catalog_description=line["catalog_description"],
            quantity=str(line.get("quantity") or ""),
            current=str(payload.get("current") or ""),
        )
    except ValidationError as exc:
        return JsonResponse({"error": exc.messages[0]}, status=400)
    except (AIProviderError, TimeoutError) as exc:
        return _requisition_ai_error(request, "specification", exc)
    return JsonResponse(
        {"specification": specification, "provider": provider}
    )
