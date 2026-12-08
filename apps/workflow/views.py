from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import render
from django.urls import reverse

from apps.inventory.models import IssueRequest
from apps.invoicing.models import Invoice
from apps.purchasing.models import PurchaseOrder
from apps.receiving.models import Delivery
from apps.requisitions.models import Requisition
from apps.sourcing.models import RFQ

from .models import WorkflowTask


_ENTITY_FALLBACK_URLS = {
    "requisition": ("requisitions:detail", "requisitions:list", Requisition),
    "rfq": ("sourcing:rfq_detail", "sourcing:home", RFQ),
    "purchase_order": ("purchasing:detail", "purchasing:list", PurchaseOrder),
    "delivery": ("receiving:detail", "receiving:home", Delivery),
    "issue_request": (
        "inventory:issue_detail",
        "inventory:issue_list",
        IssueRequest,
    ),
    "invoice": ("invoicing:detail", "invoicing:home", Invoice),
}

_LIST_ONLY_URLS = {
    "replenishment_request": "inventory:replenishment_list",
    "stock_adjustment": "inventory:adjustment_list",
}


def _task_review_url(task: WorkflowTask) -> str:
    entity_type = task.entity_type
    if entity_type in _LIST_ONLY_URLS:
        return reverse(_LIST_ONLY_URLS[entity_type])

    spec = _ENTITY_FALLBACK_URLS.get(entity_type)
    if spec is None:
        return reverse("dashboard:home")

    detail_name, list_name, model = spec
    public_id = (task.payload or {}).get("public_id")
    if not public_id and str(task.entity_id).isdigit():
        public_id = (
            model.objects.filter(pk=int(task.entity_id))
            .values_list("public_id", flat=True)
            .first()
        )
    if public_id:
        return reverse(detail_name, args=[public_id])
    return reverse(list_name)


@login_required
def task_list(request):
    profile = getattr(request.user, "profile", None)
    tenant = profile.tenant if profile else None
    roles = list(request.user.groups.values_list("name", flat=True))
    tasks = WorkflowTask.objects.select_related("owner")
    if tenant:
        tasks = tasks.filter(tenant=tenant)
    tasks = list(
        tasks.filter(
            Q(owner=request.user) | Q(owner__isnull=True, role_name__in=roles),
            status__in=[WorkflowTask.Status.OPEN, WorkflowTask.Status.CLAIMED],
        )[:200]
    )
    for task in tasks:
        task.review_url = _task_review_url(task)
    return render(request, "workflow/tasks.html", {"tasks": tasks})
