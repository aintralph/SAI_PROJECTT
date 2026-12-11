"""Role and tenant scope shared by the work queue and its dashboard count."""

from django.db.models import CharField, Q
from django.db.models.functions import Cast

from apps.purchasing.models import PurchaseOrder

from common.permissions import ROLE_INVOICE_INTAKE, ROLE_REQUESTOR, ROLE_STOCKROOM
from common import access
from common.access import primary_role
from .models import WorkflowTask


PERSONAL_TASK_ROLES = {
    "requisition_correction": ROLE_REQUESTOR,
    "replenishment_pr_draft": ROLE_REQUESTOR,
    "issue_acknowledgement": ROLE_REQUESTOR,
    "invoice_correction": ROLE_INVOICE_INTAKE,
    "replenishment_correction": ROLE_STOCKROOM,
}


def visible_tasks(user):
    role = primary_role(user)
    if not role:
        return WorkflowTask.objects.none()
    required = {
        "requisition_review": access.CAP_APPROVE_REQUISITION,
        "urgent_requisition": access.CAP_MANAGE_SOURCING,
        "collect_quotations": access.CAP_MANAGE_SOURCING,
        "po_revision": access.CAP_MANAGE_PO,
        "issue_request": access.CAP_RECORD_ISSUE,
        "issue_dispute": access.CAP_RESOLVE_ISSUE,
        "issue_replenishment_review": access.CAP_RECORD_ISSUE,
        "replenishment_approval": access.CAP_APPROVE_REPLENISHMENT,
        "stock_adjustment_approval": access.CAP_APPROVE_ADJUSTMENT,
        "invoice_handoff": access.CAP_MANAGE_INVOICE_INTAKE,
        "invoice_review": access.CAP_REVIEW_FINANCE,
        "payment_recording": access.CAP_RECORD_PAYMENT,
    }
    caps = access.user_capabilities(user)
    kinds = [kind for kind, cap in required.items() if cap in caps]
    task_kinds = Q(task_type__in=kinds)
    if caps.intersection({access.CAP_APPROVE_PO, access.CAP_REVIEW_PO}):
        approvable_pos = access.po_approval_queue(
            user, PurchaseOrder.objects.filter(tenant_id=user.profile.tenant_id)
        ).order_by().annotate(task_id=Cast("pk", CharField())).values("task_id")
        task_kinds |= Q(task_type="po_approval", entity_type="purchase_order", entity_id__in=approvable_pos)
    shared = Q(role_name=role) & task_kinds & (Q(owner=None) | Q(owner=user))
    personal_types = [kind for kind, assigned in PERSONAL_TASK_ROLES.items() if assigned == role]
    # Older personal tasks stored their owner and task type with an empty role.
    if not access.can_request_replenishment(user) and "replenishment_correction" in personal_types:
        personal_types.remove("replenishment_correction")
    personal = Q(owner=user, role_name__in=["", role], task_type__in=personal_types)
    return WorkflowTask.objects.filter(
        shared | personal,
        tenant_id=user.profile.tenant_id,
        status__in=[WorkflowTask.Status.OPEN, WorkflowTask.Status.CLAIMED],
    )
