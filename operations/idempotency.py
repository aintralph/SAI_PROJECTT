"""Replay protection for state-changing endpoints."""

import hashlib
import json
from uuid import uuid4

from django.utils import timezone

from .models import IdempotencyKey


def request_key(request):
    supplied = (
        request.POST.get("idempotency_key")
        or request.headers.get("X-Idempotency-Key")
        or ""
    ).strip()
    if supplied:
        return supplied[:64]
    # Forms that have not opted in keep working; new forms render a key.
    return ""


def payload_hash(payload):
    canonical = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def claim(actor, *, key, action, request_hash="", object_type="", object_id=""):
    """Return (row, created). A completed row means the action already ran."""

    if not key:
        key = uuid4().hex
        created = True
        row = IdempotencyKey.objects.create(
            key=key,
            actor=actor if getattr(actor, "is_authenticated", False) else None,
            action=action,
            request_hash=request_hash,
            object_type=object_type,
            object_id=object_id,
        )
        return row, created

    row, created = IdempotencyKey.objects.get_or_create(
        key=key,
        defaults={
            "actor": actor if getattr(actor, "is_authenticated", False) else None,
            "action": action,
            "request_hash": request_hash,
            "object_type": object_type,
            "object_id": object_id,
        },
    )
    return row, created


def complete(row, *, status=200, reference=""):
    row.response_status = status
    row.response_reference = reference
    row.completed_at = timezone.now()
    row.save(update_fields=["response_status", "response_reference", "completed_at"])
    return row


def already_completed(row):
    return bool(row and row.completed_at)
