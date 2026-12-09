from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.shortcuts import render

from common.access import can_view_audit, primary_role

from .models import AuditEvent


@login_required
def audit_list(request):
    if not can_view_audit(request.user):
        raise PermissionDenied
    events = AuditEvent.objects.filter(tenant=request.user.profile.tenant).select_related("actor")[:200]
    return render(request, "audit/list.html", {"events": events})

def activity_events(user):
    events = AuditEvent.objects.filter(tenant_id=user.profile.tenant_id).order_by("-created_at", "-pk")
    if not can_view_audit(user):
        events = events.filter(actor=user)
    return events.select_related("actor")


@login_required
def history(request):
    if not primary_role(request.user):
        raise PermissionDenied
    page = Paginator(activity_events(request.user), 30).get_page(request.GET.get("page"))
    return render(request, "audit/history.html", {
        "page": page, "show_actor": can_view_audit(request.user),
    })
