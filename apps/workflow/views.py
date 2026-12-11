from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import render
from django.urls import reverse

from apps.inventory.models import IssueRequest, ReplenishmentRequest
from apps.invoicing.models import Invoice
from apps.purchasing.models import PurchaseOrder
from apps.receiving.models import Delivery
from apps.requisitions.models import Requisition
from apps.sourcing.models import RFQ
from common import access

from .models import WorkflowTask
from .visibility import visible_tasks


_ENTITY_FALLBACK_URLS = {
    "requisition": ("requisitions:detail", "requisitions:list", Requisition),
    "replenishment_proposal": ("inventory:proposal_detail", "inventory:proposal_list", ReplenishmentRequest),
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
    public_id = None
    if task.entity_id.isascii() and task.entity_id.isdecimal() and len(task.entity_id) <= 18:
        public_id = (
            model.objects.filter(pk=int(task.entity_id), tenant_id=task.tenant_id)
            .values_list("public_id", flat=True)
            .first()
        )
    if public_id:
        return reverse(detail_name, args=[public_id])
    return reverse(list_name)


TASK_HEADINGS = {
    access.ROLE_REQUESTOR: "Request follow-ups",
    access.ROLE_ODM: "Requisitions to review",
    access.ROLE_PROCUREMENT: "Sourcing tasks",
    access.ROLE_SITE_LEAD: "Orders to endorse",
    access.ROLE_STRATEGIC_LEAD: "Orders to decide",
    access.ROLE_STOCKROOM: "Stockroom tasks",
    access.ROLE_STOCKROOM_LEAD: "Stockroom oversight tasks",
    access.ROLE_INVOICE_INTAKE: "Invoice handoff tasks",
    access.ROLE_FINANCE: "Finance tasks",
}

TASK_ACTIONS = {
    "requisition_review": "Review requisition",
    "replenishment_pr_draft": "View replenishment proposal",
    "requisition_correction": "Revise requisition",
    "urgent_requisition": "Review urgent request",
    "collect_quotations": "Open RFQ",
    "po_approval": "Review PO",
    "po_revision": "Revise quotation",
    "issue_request": "Issue stock",
    "issue_acknowledgement": "Acknowledge or dispute",
    "issue_dispute": "Review dispute",
    "issue_replenishment_review": "Review missing stock",
    "stock_adjustment_approval": "Review adjustment",
    "replenishment_approval": "Review replenishment",
    "invoice_handoff": "Prepare handoff",
    "invoice_review": "Review invoice",
    "invoice_correction": "Review invoice correction",
    "payment_recording": "Record payment",
}


@login_required
def task_list(request):
    role = access.primary_role(request.user)
    if not role:
        raise PermissionDenied
    tasks = list(visible_tasks(request.user).select_related("owner")[:200])
    for task in tasks:
        task.review_url = _task_review_url(task)
        task.action_label = TASK_ACTIONS.get(task.task_type, "Open task")
    return render(
        request, "workflow/tasks.html", {"tasks": tasks, "heading": TASK_HEADINGS.get(role, "My tasks")}
    )
