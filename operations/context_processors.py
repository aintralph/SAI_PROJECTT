from uuid import uuid4

from .policies import has_capability


def idempotency_key(request):
    return {"idempotency_key": uuid4().hex}


def control_access(request):
    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return {}
    return {
        "can_view_audit": has_capability(request.user, "view_audit"),
        "can_view_sap": has_capability(request.user, "view_sap_queue"),
        "can_view_exceptions": has_capability(request.user, "view_exceptions"),
        "can_manage_decisions": has_capability(
            request.user, "manage_client_decisions"
        ),
    }
