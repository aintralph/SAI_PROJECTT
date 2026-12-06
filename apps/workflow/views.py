from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import render

from .models import WorkflowTask


@login_required
def task_list(request):
    profile = getattr(request.user, "profile", None)
    tenant = profile.tenant if profile else None
    roles = list(request.user.groups.values_list("name", flat=True))
    tasks = WorkflowTask.objects.select_related("owner")
    if tenant:
        tasks = tasks.filter(tenant=tenant)
    tasks = tasks.filter(
        Q(owner=request.user) | Q(owner__isnull=True, role_name__in=roles),
        status__in=[WorkflowTask.Status.OPEN, WorkflowTask.Status.CLAIMED],
    )[:200]
    return render(request, "workflow/tasks.html", {"tasks": tasks})
