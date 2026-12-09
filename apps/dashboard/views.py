from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.shortcuts import redirect, render
from django.urls import reverse

from apps.inventory.models import (
    IssueRequest,
    ReplenishmentRequest,
    StockAdjustment,
)
from apps.invoicing.models import Invoice
from apps.purchasing.models import PurchaseOrder
from apps.receiving.models import Delivery
from apps.requisitions.models import Requisition
from apps.sourcing.models import RFQ
from apps.workflow.models import WorkflowTask
from common.access import (
    CAP_APPROVE_PO,
    CAP_REVIEW_PO,
    CAP_VIEW_ALL_REQUISITIONS,
    CAP_VIEW_OPERATIONS,
    can_approve_adjustment,
    can_approve_replenishment,
    can_approve_requisition,
    can_inspect_delivery,
    can_manage_invoice,
    can_manage_sourcing,
    can_record_delivery,
    can_record_issue,
    can_record_payment,
    can_request_issue,
    can_review_finance,
    user_capabilities,
    user_roles,
)


def _queue_item(label, count, url):
    return {"label": label, "count": count, "url": url}


@login_required
def home(request):
    profile = getattr(request.user, "profile", None)
    tenant = profile.tenant if profile else None
    if tenant is None:
        return render(request, "dashboard/home.html", {"tenant": None})
    user = request.user
    capabilities = user_capabilities(user)
    roles = user_roles(user)
    is_odm = can_approve_requisition(user)
    requisitions = Requisition.objects.filter(tenant=tenant)
    tasks = WorkflowTask.objects.filter(
        tenant=tenant,
        status__in=[WorkflowTask.Status.OPEN, WorkflowTask.Status.CLAIMED],
    )
    my_tasks = tasks.filter(owner=user).count() + tasks.filter(
        owner__isnull=True, role_name__in=roles
    ).count()
    if can_manage_sourcing(user):
        stats = {
            "open_requisitions": requisitions.filter(
                status__in=[
                    Requisition.Status.APPROVED,
                    Requisition.Status.URGENT,
                ]
            ).count(),
            "approved_requisitions": RFQ.objects.filter(
                tenant=tenant,
                status__in=[
                    RFQ.Status.DRAFT,
                    RFQ.Status.ISSUED,
                    RFQ.Status.QUOTES_RECEIVED,
                ],
            ).count(),
            "my_tasks": my_tasks,
        }
        kpi_labels = {
            "first": "Ready to source",
            "second": "Active RFQs",
            "third": "My tasks",
        }
    else:
        stats = {
            "open_requisitions": requisitions.exclude(
                status__in=[
                    Requisition.Status.APPROVED,
                    Requisition.Status.CONVERTED,
                    Requisition.Status.REJECTED,
                    Requisition.Status.CANCELLED,
                ]
            ).count(),
            "approved_requisitions": requisitions.filter(
                status=Requisition.Status.APPROVED
            ).count(),
            "my_tasks": my_tasks,
        }
        kpi_labels = {
            "first": "Open requisitions",
            "second": "Approved requisitions",
            "third": "My tasks",
        }

    queue = []
    if is_odm:
        queue.append(
            _queue_item(
                "PRs awaiting ODM review",
                requisitions.filter(
                    status__in=[
                        Requisition.Status.SUBMITTED,
                        Requisition.Status.IN_REVIEW,
                    ]
                ).count(),
                reverse("workflow:tasks"),
            )
        )
    if can_manage_sourcing(user):
        queue.append(
            _queue_item(
                "Urgent requisitions for Purchasing",
                requisitions.filter(status=Requisition.Status.URGENT).count(),
                "/sourcing/#ready-to-source",
            )
        )
        queue.append(
            _queue_item(
                "Approved requisitions to source",
                requisitions.filter(status=Requisition.Status.APPROVED).count(),
                "/sourcing/#ready-to-source",
            )
        )
        queue.append(
            _queue_item(
                "Open RFQs awaiting quotes or award",
                RFQ.objects.filter(
                    tenant=tenant,
                    status__in=[
                        RFQ.Status.DRAFT,
                        RFQ.Status.ISSUED,
                        RFQ.Status.QUOTES_RECEIVED,
                    ],
                ).count(),
                "/sourcing/#rfqs",
            )
        )
        queue.append(
            _queue_item(
                "Approved POs ready to send",
                PurchaseOrder.objects.filter(
                    tenant=tenant,
                    status=PurchaseOrder.Status.APPROVED,
                ).count(),
                "/sourcing/#purchase-orders",
            )
        )
        queue.append(
            _queue_item(
                "Sent POs awaiting supplier acknowledgement",
                PurchaseOrder.objects.filter(
                    tenant=tenant,
                    status=PurchaseOrder.Status.SENT,
                ).count(),
                "/sourcing/#purchase-orders",
            )
        )
    if CAP_REVIEW_PO in capabilities:
        queue.append(
            _queue_item(
                "POs awaiting Site Lead review",
                PurchaseOrder.objects.filter(
                    tenant=tenant,
                    status=PurchaseOrder.Status.PENDING_SITE_LEAD,
                ).count(),
                "/purchasing/?status=pending_site_lead",
            )
        )
    if CAP_APPROVE_PO in capabilities:
        queue.append(
            _queue_item(
                "POs awaiting Strategic Lead approval",
                PurchaseOrder.objects.filter(
                    tenant=tenant,
                    status=PurchaseOrder.Status.PENDING_STRATEGIC_LEAD,
                ).count(),
                "/purchasing/?status=pending_strategic_lead",
            )
        )
    if can_inspect_delivery(user):
        queue.append(
            _queue_item(
                "Deliveries pending inspection",
                Delivery.objects.filter(
                    tenant=tenant,
                    status=Delivery.Status.PENDING_INSPECTION,
                ).count(),
                "/receiving/",
            )
        )
    if can_record_delivery(user):
        queue.append(
            _queue_item(
                "Purchase orders awaiting receipt",
                PurchaseOrder.objects.filter(
                    tenant=tenant,
                    status__in=[
                        PurchaseOrder.Status.SENT,
                        PurchaseOrder.Status.CONFIRMED,
                        PurchaseOrder.Status.PARTIALLY_RECEIVED,
                    ],
                ).count(),
                "/receiving/",
            )
        )
    if can_record_issue(user):
        queue.append(
            _queue_item(
                "Stock issues awaiting stockroom",
                IssueRequest.objects.filter(
                    tenant=tenant, status=IssueRequest.Status.PENDING
                ).count(),
                "/inventory/issues/",
            )
        )
    if can_request_issue(user):
        queue.append(
            _queue_item(
                "My deliveries awaiting acceptance",
                Delivery.objects.filter(
                    tenant=tenant,
                    purchase_order__requisition__requester=user,
                    end_user_status=Delivery.EndUserStatus.PENDING,
                    status__in=[
                        Delivery.Status.ACCEPTED,
                        Delivery.Status.PARTIALLY_ACCEPTED,
                        Delivery.Status.REJECTED,
                    ],
                ).count(),
                "/receiving/my-deliveries/",
            )
        )
        queue.append(
            _queue_item(
                "My stock issues awaiting acknowledgement",
                IssueRequest.objects.filter(
                    tenant=tenant,
                    requester=user,
                    status=IssueRequest.Status.ISSUED,
                ).count(),
                "/inventory/issues/",
            )
        )
    if can_approve_replenishment(user):
        queue.append(
            _queue_item(
                "Replenishments awaiting approval",
                ReplenishmentRequest.objects.filter(
                    tenant=tenant, status=ReplenishmentRequest.Status.PENDING
                ).count(),
                "/inventory/replenishments/",
            )
        )
    if can_approve_adjustment(user):
        queue.append(
            _queue_item(
                "Stock adjustments awaiting approval",
                StockAdjustment.objects.filter(
                    tenant=tenant, status=StockAdjustment.Status.PENDING
                ).count(),
                "/inventory/adjustments/",
            )
        )
    if can_manage_invoice(user):
        queue.append(
            _queue_item(
                "Invoices awaiting intake handoff",
                Invoice.objects.filter(
                    tenant=tenant, status=Invoice.Status.LOGGED
                ).count(),
                "/invoices/",
            )
        )
    if can_review_finance(user):
        queue.append(
            _queue_item(
                "Invoices awaiting finance review",
                Invoice.objects.filter(
                    tenant=tenant,
                    status__in=[
                        Invoice.Status.HANDED_OFF,
                        Invoice.Status.UNDER_REVIEW,
                        Invoice.Status.DISPUTED,
                        Invoice.Status.ON_HOLD,
                    ],
                ).count(),
                "/invoices/",
            )
        )
    if can_record_payment(user):
        queue.append(
            _queue_item(
                "Invoices approved for payment",
                Invoice.objects.filter(
                    tenant=tenant, status=Invoice.Status.APPROVED_FOR_PAYMENT
                ).count(),
                "/invoices/",
            )
        )
    if (
        CAP_VIEW_ALL_REQUISITIONS not in capabilities
        and CAP_VIEW_OPERATIONS not in capabilities
    ):
        queue.append(
            _queue_item(
                "My drafts and returned PRs",
                requisitions.filter(
                    requester=user,
                    status__in=[
                        Requisition.Status.DRAFT,
                        Requisition.Status.RETURNED,
                    ],
                ).count(),
                "/requisitions/?status=draft",
            )
        )

    if can_manage_sourcing(user) and not is_odm:
        visible_requisitions = requisitions.filter(
            status__in=[
                Requisition.Status.APPROVED,
                Requisition.Status.URGENT,
                Requisition.Status.SOURCING,
                Requisition.Status.CONVERTED,
            ]
        )
    elif (
        CAP_VIEW_ALL_REQUISITIONS in capabilities
        or CAP_VIEW_OPERATIONS in capabilities
    ):
        visible_requisitions = requisitions
    else:
        visible_requisitions = requisitions.filter(requester=user)
    status_rows = (
        visible_requisitions.values("status")
        .annotate(total=Count("id"))
        .order_by("status")
    )
    recent = visible_requisitions.select_related("requester").order_by(
        "-created_at", "-pk"
    )[:8]
    return render(
        request,
        "dashboard/home.html",
        {
            "tenant": tenant,
            "stats": stats,
            "kpi_labels": kpi_labels,
            "status_rows": status_rows,
            "recent": recent,
            "queue": queue,
            "is_odm": is_odm,
        },
    )


def root(request):
    return redirect("dashboard:home")
