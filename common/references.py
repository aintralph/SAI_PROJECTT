from uuid import uuid4

from django.utils import timezone


def generate_reference(prefix):
    """Human-readable reference with a short random suffix."""

    return f"{prefix}-{timezone.now().year}-{uuid4().hex[:6].upper()}"
