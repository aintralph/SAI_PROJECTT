import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.catalog.models import Supplier
from apps.requisitions.models import Requisition

from .ai.anonymizer import SupplierAnonymizer
from .models import (
    AIGeneration,
    Correspondence,
    CorrespondenceRecipient,
    MessageTemplate,
)
from .services import (
    approve_correspondence,
    compose_correspondence,
    facts_for_requisition,
    record_feedback,
    refine_correspondence,
    review_correspondence,
    save_human_version,
    send_correspondence,
)


def _tenant(request):
    profile = getattr(request.user, "profile", None)
    if profile is None or profile.tenant_id is None:
        raise PermissionDenied("Your account is not assigned to a tenant.")
    return profile.tenant


def _correspondence_for(request, public_id):
    return get_object_or_404(
        Correspondence.objects.select_related("created_by", "approved_by").prefetch_related(
            "versions__ai_reviews", "recipients", "events__actor"
        ),
        public_id=public_id,
        tenant=_tenant(request),
    )


def _payload(correspondence):
    version = correspondence.latest_version
    review = (
        version.ai_reviews.order_by("-created_at").first() if version else None
    )
    return {
        "id": correspondence.public_id,
        "subject": correspondence.subject,
        "body": correspondence.body,
        "status": correspondence.status,
        "status_label": correspondence.get_status_display(),
        "created_at": correspondence.created_at.isoformat(),
        "version": version.version_no if version else 0,
        "review": (
            {
                "verdict": review.verdict,
                "issues": review.issues,
                "suggested_edits": review.suggested_edits,
            }
            if review
            else None
        ),
        "generation_id": review.generation_id if review else None,
    }


def _json(request):
    try:
        return json.loads(request.body or "{}")
    except json.JSONDecodeError as exc:
        raise ValidationError("Request body must be valid JSON.") from exc


@login_required
def correspondence_index(request):
    tenant = _tenant(request)
    correspondence = (
        Correspondence.objects.filter(tenant=tenant)
        .select_related("created_by")
        .order_by("-created_at")[:50]
    )
    requisitions = (
        Requisition.objects.filter(tenant=tenant)
        .exclude(status=Requisition.Status.CANCELLED)
        .order_by("-created_at")[:100]
    )
    suppliers = list(
        Supplier.objects.filter(tenant=tenant, is_active=True).order_by("name")
    )
    anonymizer = SupplierAnonymizer(tenant)
    for supplier in suppliers:
        supplier.display_alias = anonymizer.alias_for(supplier)
    templates = MessageTemplate.objects.filter(
        tenant__in=[tenant, None], is_active=True
    ).order_by("name")
    return render(
        request,
        "correspondence/index.html",
        {
            "correspondence": correspondence,
            "requisitions": requisitions,
            "suppliers": suppliers,
            "templates": templates,
            "selected_entity": request.GET.get("entity_id", ""),
            "selected_template": request.GET.get("template", "general_message"),
        },
    )


@login_required
def correspondence_detail(request, public_id):
    correspondence = _correspondence_for(request, public_id)
    return render(
        request,
        "correspondence/detail.html",
        {"correspondence": correspondence},
    )


@login_required
@require_POST
def correspondence_edit(request, public_id):
    correspondence = _correspondence_for(request, public_id)
    subject = request.POST.get("subject", "").strip()
    body = request.POST.get("body", "").strip()
    try:
        save_human_version(correspondence, request.user, subject=subject, body=body)
        messages.success(request, "A new human-edited version was saved.")
    except ValidationError as exc:
        messages.error(request, "; ".join(exc.messages))
    return redirect(correspondence.get_absolute_url())


@login_required
@require_POST
def api_draft(request):
    data = _json(request)
    tenant = _tenant(request)
    entity_type = str(data.get("entity_type") or "general").strip()
    template_key = str(data.get("template_key") or "general_message").strip()
    tone = str(data.get("tone") or "professional").strip()
    channel = str(data.get("channel") or Correspondence.Channel.EMAIL).strip()
    supplier = None
    supplier_id = data.get("supplier_id")
    if supplier_id:
        supplier = get_object_or_404(Supplier, pk=supplier_id, tenant=tenant)
    recipient = None
    if data.get("recipient_email"):
        recipient = {
            "recipient_type": CorrespondenceRecipient.Type.EXTERNAL,
            "name": str(data.get("recipient_name") or ""),
            "email": str(data.get("recipient_email") or ""),
            "role": str(data.get("recipient_role") or ""),
        }
    if entity_type == "requisition":
        requisition = get_object_or_404(
            Requisition.objects.select_related("requester").prefetch_related("lines"),
            public_id=data.get("entity_id"),
            tenant=tenant,
        )
        facts = facts_for_requisition(
            requisition,
            action=str(data.get("action") or "general"),
            note=str(data.get("note") or ""),
        )
        recipient = {
            "recipient_type": CorrespondenceRecipient.Type.USER,
            "name": requisition.requester.get_full_name()
            or requisition.requester.get_username(),
            "email": requisition.requester.email or "",
            "role": "requestor",
        }
        entity_id = requisition.id
    else:
        facts = data.get("facts") or {}
        if not isinstance(facts, dict):
            return JsonResponse({"error": "facts must be an object."}, status=400)
        facts.setdefault("reference", str(data.get("reference") or ""))
        facts.setdefault("note", str(data.get("note") or ""))
        entity_id = str(data.get("entity_id") or "general")
    try:
        correspondence = compose_correspondence(
            tenant=tenant,
            actor=request.user,
            entity_type=entity_type,
            entity_id=entity_id,
            template_key=template_key,
            facts=facts,
            recipient=recipient,
            channel=channel,
            tone=tone,
            supplier=supplier,
        )
    except ValidationError as exc:
        return JsonResponse({"error": "; ".join(exc.messages)}, status=400)
    return JsonResponse(_payload(correspondence), status=201)


@login_required
@require_POST
def api_review(request):
    data = _json(request)
    correspondence = _correspondence_for(request, data.get("correspondence_id"))
    try:
        review_correspondence(correspondence, request.user)
    except ValidationError as exc:
        return JsonResponse({"error": "; ".join(exc.messages)}, status=400)
    return JsonResponse(_payload(correspondence))


@login_required
@require_POST
def api_refine(request):
    data = _json(request)
    correspondence = _correspondence_for(request, data.get("correspondence_id"))
    try:
        refine_correspondence(
            correspondence,
            request.user,
            instruction=str(data.get("instruction") or ""),
            tone=str(data.get("tone") or ""),
        )
    except ValidationError as exc:
        return JsonResponse({"error": "; ".join(exc.messages)}, status=400)
    return JsonResponse(_payload(correspondence))


@login_required
@require_POST
def api_approve(request):
    data = _json(request)
    correspondence = _correspondence_for(request, data.get("correspondence_id"))
    try:
        approve_correspondence(correspondence, request.user)
    except ValidationError as exc:
        return JsonResponse({"error": "; ".join(exc.messages)}, status=400)
    return JsonResponse(_payload(correspondence))


@login_required
@require_POST
def api_send(request):
    data = _json(request)
    correspondence = _correspondence_for(request, data.get("correspondence_id"))
    try:
        send_correspondence(correspondence, request.user)
    except ValidationError as exc:
        return JsonResponse({"error": "; ".join(exc.messages)}, status=400)
    return JsonResponse(_payload(correspondence))


@login_required
@require_POST
def api_feedback(request):
    data = _json(request)
    tenant = _tenant(request)
    generation = get_object_or_404(
        AIGeneration, pk=data.get("generation_id"), tenant=tenant
    )
    record_feedback(
        generation=generation,
        user=request.user,
        accepted=bool(data.get("accepted")),
        rating=data.get("rating"),
        edited_text=str(data.get("edited_text") or ""),
        reason=str(data.get("reason") or ""),
    )
    return JsonResponse({"ok": True})
