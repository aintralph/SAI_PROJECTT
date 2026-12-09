from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import render

from common.access import can_view_audit

from .models import AuditEvent


@login_required
def audit_list(request):
    if not can_view_audit(request.user):
        raise PermissionDenied
    events = AuditEvent.objects.filter(tenant=request.user.profile.tenant).select_related("actor")[:200]
    return render(request, "audit/list.html", {"events": events})
