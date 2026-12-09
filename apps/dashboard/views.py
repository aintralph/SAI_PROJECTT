from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.urls import reverse

from apps.audit.models import AuditEvent
from apps.inventory.models import IssueRequest, StockBalance
from apps.invoicing.models import Invoice
from apps.purchasing.models import PurchaseOrder
from apps.receiving.models import Delivery
from apps.requisitions.models import Requisition
from apps.sourcing.forms import eligible_rfq_requisitions
from apps.sourcing.models import RFQ
from apps.workflow.visibility import visible_tasks
from common import access


HEADINGS = {
    access.ROLE_REQUESTOR: ("My requests", "Create a requisition, track it, or request an issue from available stock."),
    access.ROLE_ODM: ("Requisition review", "Open your review queue to approve, return, or reject submitted requisitions."),
    access.ROLE_PROCUREMENT: ("Procurement workspace", "Source approved requests, collect quotations, and dispatch approved orders."),
    access.ROLE_SITE_LEAD: ("Purchase order endorsements", "Review the supplier recommendation and endorse the PO package for Strategic Lead review."),
    access.ROLE_STRATEGIC_LEAD: ("Purchase order approvals", "Review endorsed POs and decide within your confirmed authority."),
    access.ROLE_STOCKROOM: ("Stockroom operations", "Record deliveries, inspect received items, and fulfill stock issues."),
    access.ROLE_STOCKROOM_LEAD: ("Stock balance overview", "Check available and reserved quantities by material and warehouse."),
    access.ROLE_INVOICE_INTAKE: ("Invoice intake", "Log supplier invoices and hand off their documents to Finance."),
    access.ROLE_FINANCE: ("Finance review", "Compare invoices with the purchase order and accepted receipts."),
    access.ROLE_ADMIN: ("Workspace administration", "Manage workspace accounts and inspect the audit trail."),
}


def _tile(label, url, icon, tone, count):
    return {"label": label, "url": url, "icon": icon, "tone": tone, "count": count}


@login_required
def home(request):
    user = request.user
    role = access.primary_role(user)
    if not role:
        return render(request, "dashboard/home.html")
    tenant = user.profile.tenant
    title, description = HEADINGS[role]
    context = {"title": title, "description": description}
    tiles = []
    if role in {access.ROLE_REQUESTOR, access.ROLE_ODM}:
        requisitions = Requisition.objects.filter(tenant=tenant)
        if role == access.ROLE_REQUESTOR:
            requisitions = requisitions.filter(requester=user)
            issues = IssueRequest.objects.filter(
                tenant=tenant, requester=user, status=IssueRequest.Status.ISSUED
            )
            tiles = [
                _tile("My drafts", reverse("requisitions:list") + "?status=draft",
                      "request", "blue", requisitions.filter(status=Requisition.Status.DRAFT).count()),
                _tile("Returned for revision", reverse("requisitions:list") + "?status=returned",
                      "tasks", "amber", requisitions.filter(status=Requisition.Status.RETURNED).count()),
                _tile("Stock issues to acknowledge", reverse("inventory:issue_list") + "?status=issued",
                      "issue", "green", issues.count()),
            ]
        else:
            tiles = [
                _tile("PRs awaiting ODM review", reverse("workflow:tasks"),
                      "tasks", "amber", visible_tasks(user).count()),
            ]
        context["recent"] = requisitions.select_related("requester").order_by("-created_at", "-pk")[:8]
    elif role == access.ROLE_PROCUREMENT:
        procurement = reverse("sourcing:home")
        ready = eligible_rfq_requisitions(tenant)
        context["sourcing_requests"] = ready.order_by("-is_urgent", "-created_at")[:8]
        tiles = [
            _tile("Ready to source", procurement + "#ready-to-source", "request", "blue",
                  ready.count()),
            _tile("Active RFQs", procurement + "#rfqs", "sourcing", "purple",
                  RFQ.objects.filter(
                      tenant=tenant, status__in=[RFQ.Status.DRAFT, RFQ.Status.ISSUED, RFQ.Status.QUOTES_RECEIVED],
                  ).count()),
            _tile("Approved POs to dispatch", procurement + "#purchase-orders", "purchasing", "green",
                  PurchaseOrder.objects.filter(tenant=tenant, status=PurchaseOrder.Status.APPROVED).count()),
        ]
    elif role in {access.ROLE_SITE_LEAD, access.ROLE_STRATEGIC_LEAD}:
        orders = PurchaseOrder.objects.filter(tenant=tenant).select_related("supplier")
        is_site_lead = role == access.ROLE_SITE_LEAD
        approval_queue = access.po_approval_queue(user, orders)
        context["orders"] = approval_queue[:8]
        context["orders_title"] = "Ready to endorse" if is_site_lead else "Ready for decision"
        tiles = [
            _tile(context["orders_title"], reverse("purchasing:list"), "purchasing", "blue", approval_queue.count()),
        ]
        if not is_site_lead:
            on_hold = orders.filter(status=PurchaseOrder.Status.PENDING_STRATEGIC_LEAD).exclude(
                pk__in=approval_queue.values("pk")
            )
            tiles.append(_tile("Awaiting confirmed authority", reverse("purchasing:list") + "?queue=authority",
                               "tasks", "amber", on_hold.count()))
    elif role == access.ROLE_STOCKROOM:
        receiving = reverse("receiving:home")
        pending = Delivery.objects.filter(
            tenant=tenant, status=Delivery.Status.PENDING_INSPECTION
        )
        context["inspection_queue"] = pending.select_related("supplier", "warehouse")[:8]
        tiles = [
            _tile("Deliveries to inspect", receiving + "#pending-inspection", "receiving", "amber",
                  pending.count()),
            _tile("Incoming orders", receiving + "#awaiting-receipt", "purchasing", "blue",
                  PurchaseOrder.objects.filter(tenant=tenant, status__in=PurchaseOrder.RECEIVING_STATUSES).count()),
            _tile("Stock requests to fulfill", reverse("inventory:issue_list") + "?status=pending", "issue", "green",
                  IssueRequest.objects.filter(tenant=tenant, status=IssueRequest.Status.PENDING).count()),
        ]
    elif role == access.ROLE_STOCKROOM_LEAD:
        context["balances"] = StockBalance.objects.filter(tenant=tenant).select_related("material", "warehouse").order_by(
            "material__name", "warehouse__name"
        )[:8]
        if access.can_approve_replenishment(user):
            tiles.append(_tile("Stockroom decisions", reverse("workflow:tasks"), "tasks", "amber", visible_tasks(user).count()))
    elif role in {access.ROLE_INVOICE_INTAKE, access.ROLE_FINANCE}:
        invoices = Invoice.objects.filter(tenant=tenant).select_related("supplier")
        invoice_list = reverse("invoicing:home")
        if role == access.ROLE_INVOICE_INTAKE:
            work = invoices.filter(status=Invoice.Status.LOGGED)
            context["invoices_title"] = "Awaiting handoff"
        else:
            work = invoices.filter(status__in=Invoice.REVIEW_STATUSES)
            context["invoices_title"] = "Invoices to review"
        context["recent_invoices"] = work[:8]
        tiles.append(_tile(context["invoices_title"], invoice_list, "invoice", "blue", work.count()))
        if access.can_record_payment(user):
            payment = invoices.filter(status=Invoice.Status.APPROVED_FOR_PAYMENT)
            tiles.append(_tile("Payments to record", invoice_list + "?status=approved_for_payment",
                               "approved", "green", payment.count()))
    elif role == access.ROLE_ADMIN:
        context["audit_events"] = AuditEvent.objects.filter(tenant=tenant).select_related("actor")[:8]
    context["tiles"] = tiles
    return render(request, "dashboard/home.html", context)


def root(request):
    return redirect("dashboard:home")
