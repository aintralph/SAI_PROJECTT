from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import render

from common.permissions import is_staff

from .models import AuditEvent


@login_required
def audit_list(request):
    if not is_staff(request.user):
        raise PermissionDenied
    profile = getattr(request.user, "profile", None)
    events = AuditEvent.objects.select_related("actor")
    if profile and profile.tenant_id:
        events = events.filter(tenant=profile.tenant)
    events = events[:200]
    return render(request, "audit/list.html", {"events": events})
