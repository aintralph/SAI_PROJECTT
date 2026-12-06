"""Correspondence lifecycle: compose, review, refine, approve, send."""

from hashlib import sha256
from datetime import date, datetime
from decimal import Decimal
import json
import logging
from types import SimpleNamespace
from uuid import uuid4

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from .ai.anonymizer import SupplierAnonymizer
from .ai.gateway import AIProviderError, NullProvider, get_provider, prompt_hash
from .ai.prompts import default_template, render_template_text
from .ai.validator import validate_correspondence
from .models import (
    AIFeedback,
    AIGeneration,
    AIReview,
    AIUsageDaily,
    Correspondence,
    CorrespondenceEvent,
    CorrespondenceRecipient,
    CorrespondenceVersion,
    MessageTemplate,
)

logger = logging.getLogger(__name__)


def _json_safe(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, dict):
        return {key: _json_safe(val) for key, val in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(val) for val in value]
    return value


def _record_usage(*, tenant, mode, result):
    """Track token and cost usage per tenant/day/mode/model."""

    usage, _ = AIUsageDaily.objects.get_or_create(
        tenant=tenant,
        usage_date=timezone.localdate(),
        mode=mode,
        provider=result.provider,
        model_name=result.model_name or "",
        defaults={
            "requests": 0,
            "tokens_in": 0,
            "tokens_out": 0,
            "cost": Decimal("0"),
        },
    )
    AIUsageDaily.objects.filter(pk=usage.pk).update(
        requests=F("requests") + 1,
        tokens_in=F("tokens_in") + result.tokens_in,
        tokens_out=F("tokens_out") + result.tokens_out,
        cost=F("cost") + Decimal(str(result.cost or 0)),
    )


def _template_for(tenant, key):
    template = MessageTemplate.objects.filter(
        tenant=tenant, key=key, is_active=True
    ).first()
    if template is not None:
        return template
    fallback = default_template(key)
    return SimpleNamespace(
        key=key,
        name=fallback["name"],
        channel=MessageTemplate.Channel.EMAIL,
        subject_template=fallback["subject"],
        body_template=fallback["body"],
        requires_approval=True,
    )


def _recipient_payload(user):
    if user is None:
        return None
    return {
        "recipient_type": CorrespondenceRecipient.Type.USER,
        "name": user.get_full_name() or user.get_username(),
        "email": user.email or "",
        "role": "requestor",
    }


def facts_for_requisition(requisition, action, note=""):
    lines = list(requisition.lines.select_related("material").all())
    line_summary = (
        "\n".join(
            f"- {line.get_item_type_display()}: {line.display_description} "
            f"({line.quantity} {line.unit})"
            + (f" — {line.specification}" if line.specification else "")
            for line in lines
        )
        or "- (no lines)"
    )
    first = lines[0] if lines else None
    return {
        "reference": requisition.reference,
        "requester_name": requisition.requester.get_full_name()
        or requisition.requester.get_username(),
        "department": requisition.department,
        "status": requisition.get_status_display(),
        "note": note or requisition.decision_note or "",
        "needed_by": requisition.needed_by or "",
        "line_summary": line_summary,
        "quantity": first.quantity if first else "",
        "supplier_alias": "",
        "action": action,
    }


def compose_for_requisition(*, requisition, actor, action, note=""):
    key = {
        "approved": "requisition_approved",
        "returned": "requisition_returned",
        "rejected": "requisition_rejected",
    }.get(action, "general_message")
    facts = facts_for_requisition(requisition, action, note)
    return compose_correspondence(
        tenant=requisition.tenant,
        actor=actor,
        entity_type="requisition",
        entity_id=requisition.id,
        template_key=key,
        facts=facts,
        recipient=_recipient_payload(requisition.requester),
        channel=Correspondence.Channel.EMAIL,
        tone="professional",
        language="en",
        supplier=None,
        source_action=f"requisition.{action}",
    )


@transaction.atomic
def compose_correspondence(
    *,
    tenant,
    actor,
    entity_type,
    entity_id,
    template_key="general_message",
    facts=None,
    recipient=None,
    channel=Correspondence.Channel.EMAIL,
    tone="professional",
    language="en",
    supplier=None,
    source_action="correspondence.composed",
):
    facts = _json_safe(dict(facts or {}))
    if not entity_type or entity_id in (None, ""):
        raise ValidationError("A correspondence must be linked to a record.")
    template = _template_for(tenant, template_key)
    anonymizer = SupplierAnonymizer(tenant)
    supplier_alias = anonymizer.alias_for(supplier) if supplier is not None else ""
    if supplier_alias:
        facts["supplier_alias"] = supplier_alias
    extra_names = []
    if supplier is not None:
        extra_names = [
            supplier.name,
            supplier.contact_name,
            supplier.contact_email,
            supplier.contact_phone,
        ]
    redacted_facts, redactions = anonymizer.redact_mapping(
        facts, supplier=supplier, extra_names=[]
    )
    subject_template = render_template_text(template.subject_template, redacted_facts)
    body_template = render_template_text(template.body_template, redacted_facts)

    provider = get_provider()
    generation_status = AIGeneration.Status.SUCCEEDED
    ai_error = ""
    try:
        result = provider.compose(
            template_key=template.key,
            subject=subject_template,
            body=body_template,
            facts=redacted_facts,
            tone=tone,
            channel=channel,
            language=language,
        )
    except AIProviderError as exc:
        ai_error = str(exc)
        logger.warning("AI compose failed; using template fallback: %s", ai_error)
        result = NullProvider().compose(
            template_key=template.key,
            subject=subject_template,
            body=body_template,
            facts=redacted_facts,
            tone=tone,
            channel=channel,
            language=language,
        )
        generation_status = AIGeneration.Status.FALLBACK
    output = result.output or {}
    subject = str(output.get("subject") or subject_template)
    body = str(output.get("body") or body_template)
    warnings = output.get("warnings") or []

    forbidden = [name for name in extra_names if name]
    verdict, issues = validate_correspondence(
        subject=subject,
        body=body,
        facts=redacted_facts,
        forbidden_terms=forbidden,
    )
    issues = list(warnings) + issues
    correspondence = Correspondence.objects.create(
        tenant=tenant,
        type=Correspondence.Type.EMAIL,
        channel=channel,
        direction=Correspondence.Direction.OUTBOUND,
        subject=subject,
        body=body,
        status=(
            Correspondence.Status.AI_DRAFTED
            if verdict != AIReview.Verdict.FAIL
            else Correspondence.Status.DRAFT
        ),
        language=language,
        tone=tone,
        entity_type=entity_type,
        entity_id=str(entity_id),
        template=template if isinstance(template, MessageTemplate) else None,
        created_by=actor,
        metadata={
            "facts": redacted_facts,
            "redactions": redactions,
            "supplier_alias": supplier_alias,
            "warnings": issues,
        },
    )
    if recipient:
        CorrespondenceRecipient.objects.create(
            correspondence=correspondence, **recipient
        )
    version = CorrespondenceVersion.objects.create(
        correspondence=correspondence,
        version_no=1,
        subject=subject,
        body=body,
        source=CorrespondenceVersion.Source.AI,
        created_by=actor,
    )
    generation = AIGeneration.objects.create(
        tenant=tenant,
        correspondence=correspondence,
        mode=AIGeneration.Mode.COMPOSE,
        provider=result.provider,
        model_name=result.model_name,
        prompt_hash=sha256(
            json.dumps(redacted_facts, sort_keys=True, default=str).encode("utf-8")
        ).hexdigest(),
        context_hash=sha256(
            json.dumps(redacted_facts, sort_keys=True, default=str).encode("utf-8")
        ).hexdigest(),
        context=redacted_facts,
        output_text=body,
        output_json=output,
        status=generation_status,
        error=ai_error,
        tokens_in=result.tokens_in,
        tokens_out=result.tokens_out,
        latency_ms=result.latency_ms,
        cost=result.cost,
    )
    AIReview.objects.create(
        tenant=tenant,
        correspondence_version=version,
        generation=generation,
        verdict=verdict,
        issues=issues,
        suggested_edits=[],
        policy_flags=[i for i in issues if i.get("code") == "policy_term"],
        reviewer_type="ai",
    )
    _record_usage(tenant=tenant, mode=AIGeneration.Mode.COMPOSE, result=result)
    CorrespondenceEvent.objects.create(
        correspondence=correspondence,
        actor=actor,
        action=source_action,
        note=ai_error,
        metadata={"generation_id": generation.id, "verdict": verdict},
    )
    return correspondence


@transaction.atomic
def review_correspondence(correspondence, actor):
    version = correspondence.latest_version
    if version is None:
        raise ValidationError("This correspondence has no version to review.")
    facts = correspondence.metadata.get("facts", {})
    provider = get_provider()
    try:
        result = provider.review(
            subject=version.subject, body=version.body, facts=facts
        )
        status = AIGeneration.Status.SUCCEEDED
        error = ""
    except AIProviderError as exc:
        logger.warning("AI review failed: %s", exc)
        result = NullProvider().review(
            subject=version.subject, body=version.body, facts=facts
        )
        status = AIGeneration.Status.FALLBACK
        error = str(exc)
    output = result.output or {}
    verdict, local_issues = validate_correspondence(
        subject=version.subject,
        body=version.body,
        facts=facts,
        forbidden_terms=[
            correspondence.metadata.get("supplier_name", ""),
        ],
    )
    issues = list(output.get("issues") or []) + local_issues
    if any(issue.get("severity") == "error" for issue in issues):
        verdict = AIReview.Verdict.FAIL
    generation = AIGeneration.objects.create(
        tenant=correspondence.tenant,
        correspondence=correspondence,
        mode=AIGeneration.Mode.REVIEW,
        provider=result.provider,
        model_name=result.model_name,
        context=facts,
        output_json=output,
        status=status,
        error=error,
        tokens_in=result.tokens_in,
        tokens_out=result.tokens_out,
        latency_ms=result.latency_ms,
        cost=result.cost,
    )
    AIReview.objects.create(
        tenant=correspondence.tenant,
        correspondence_version=version,
        generation=generation,
        verdict=verdict,
        issues=issues,
        suggested_edits=output.get("suggested_edits") or [],
        policy_flags=[i for i in issues if i.get("code") == "policy_term"],
        reviewer_type="ai",
    )
    _record_usage(
        tenant=correspondence.tenant, mode=AIGeneration.Mode.REVIEW, result=result
    )
    correspondence.status = (
        Correspondence.Status.REVIEWED
        if verdict != AIReview.Verdict.FAIL
        else Correspondence.Status.DRAFT
    )
    correspondence.save(update_fields=["status", "updated_at"])
    CorrespondenceEvent.objects.create(
        correspondence=correspondence,
        actor=actor,
        action="correspondence.reviewed",
        metadata={"verdict": verdict, "generation_id": generation.id},
    )
    return correspondence


@transaction.atomic
def refine_correspondence(correspondence, actor, *, instruction, tone=""):
    version = correspondence.latest_version
    if version is None:
        raise ValidationError("This correspondence has no version to refine.")
    if not (instruction or "").strip():
        raise ValidationError("Describe how the message should be refined.")
    facts = correspondence.metadata.get("facts", {})
    provider = get_provider()
    try:
        result = provider.refine(
            subject=version.subject,
            body=version.body,
            instruction=instruction,
            tone=tone or correspondence.tone,
        )
        status = AIGeneration.Status.SUCCEEDED
        error = ""
    except AIProviderError as exc:
        logger.warning("AI refine failed: %s", exc)
        result = NullProvider().refine(
            subject=version.subject,
            body=version.body,
            instruction=instruction,
            tone=tone or correspondence.tone,
        )
        status = AIGeneration.Status.FALLBACK
        error = str(exc)
    output = result.output or {}
    subject = str(output.get("subject") or version.subject)
    body = str(output.get("body") or version.body)
    verdict, issues = validate_correspondence(
        subject=subject,
        body=body,
        facts=facts,
        forbidden_terms=[correspondence.metadata.get("supplier_name", "")],
    )
    correspondence.subject = subject
    correspondence.body = body
    correspondence.tone = tone or correspondence.tone
    correspondence.status = (
        Correspondence.Status.AI_DRAFTED
        if verdict != AIReview.Verdict.FAIL
        else Correspondence.Status.DRAFT
    )
    correspondence.save(
        update_fields=["subject", "body", "tone", "status", "updated_at"]
    )
    next_version = version.version_no + 1
    new_version = CorrespondenceVersion.objects.create(
        correspondence=correspondence,
        version_no=next_version,
        subject=subject,
        body=body,
        source=CorrespondenceVersion.Source.AI,
        created_by=actor,
    )
    generation = AIGeneration.objects.create(
        tenant=correspondence.tenant,
        correspondence=correspondence,
        mode=AIGeneration.Mode.REFINE,
        provider=result.provider,
        model_name=result.model_name,
        context=facts,
        output_text=body,
        output_json=output,
        status=status,
        error=error,
        tokens_in=result.tokens_in,
        tokens_out=result.tokens_out,
        latency_ms=result.latency_ms,
        cost=result.cost,
    )
    AIReview.objects.create(
        tenant=correspondence.tenant,
        correspondence_version=new_version,
        generation=generation,
        verdict=verdict,
        issues=issues,
        reviewer_type="ai",
    )
    _record_usage(
        tenant=correspondence.tenant, mode=AIGeneration.Mode.REFINE, result=result
    )
    CorrespondenceEvent.objects.create(
        correspondence=correspondence,
        actor=actor,
        action="correspondence.refined",
        note=instruction,
        metadata={"generation_id": generation.id, "verdict": verdict},
    )
    return correspondence


@transaction.atomic
def save_human_version(correspondence, actor, *, subject, body):
    version = correspondence.latest_version
    correspondence.subject = subject
    correspondence.body = body
    correspondence.status = Correspondence.Status.DRAFT
    correspondence.save(
        update_fields=["subject", "body", "status", "updated_at"]
    )
    CorrespondenceVersion.objects.create(
        correspondence=correspondence,
        version_no=(version.version_no + 1) if version else 1,
        subject=subject,
        body=body,
        source=CorrespondenceVersion.Source.HUMAN,
        created_by=actor,
    )
    CorrespondenceEvent.objects.create(
        correspondence=correspondence,
        actor=actor,
        action="correspondence.edited",
    )
    return correspondence


@transaction.atomic
def approve_correspondence(correspondence, actor):
    if correspondence.status not in {
        Correspondence.Status.DRAFT,
        Correspondence.Status.AI_DRAFTED,
        Correspondence.Status.REVIEWED,
    }:
        raise ValidationError("This correspondence is not awaiting approval.")
    if (
        correspondence.created_by_id != actor.id
        and not getattr(actor, "is_staff", False)
        and not getattr(actor, "is_superuser", False)
    ):
        raise ValidationError("Only the owner or a reviewer can approve this message.")
    correspondence.status = Correspondence.Status.APPROVED
    correspondence.approved_by = actor
    correspondence.save(update_fields=["status", "approved_by", "updated_at"])
    CorrespondenceEvent.objects.create(
        correspondence=correspondence,
        actor=actor,
        action="correspondence.approved",
    )
    return correspondence


@transaction.atomic
def send_correspondence(correspondence, actor):
    if correspondence.status != Correspondence.Status.APPROVED:
        raise ValidationError("Approve the correspondence before sending it.")
    recipients = [
        recipient
        for recipient in correspondence.recipients.all()
        if recipient.email
    ]
    if not recipients:
        raise ValidationError("Add at least one recipient with an email address.")
    for recipient in recipients:
        send_mail(
            subject=correspondence.subject,
            message=correspondence.body,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[recipient.email],
            fail_silently=False,
        )
    correspondence.status = Correspondence.Status.SENT
    correspondence.sent_at = timezone.now()
    correspondence.external_message_id = uuid4().hex
    correspondence.save(
        update_fields=["status", "sent_at", "external_message_id", "updated_at"]
    )
    CorrespondenceEvent.objects.create(
        correspondence=correspondence,
        actor=actor,
        action="correspondence.sent",
        metadata={"recipients": [recipient.email for recipient in recipients]},
    )
    return correspondence


def record_feedback(*, generation, user, accepted, rating=None, edited_text="", reason=""):
    return AIFeedback.objects.create(
        generation=generation,
        user=user,
        accepted=accepted,
        rating=rating,
        edited_text=edited_text,
        reason=reason,
    )
