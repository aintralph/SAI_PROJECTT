from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.shortcuts import redirect, render

from apps.correspondence.models import Correspondence
from apps.purchasing.models import PurchaseOrder
from apps.receiving.models import Delivery
from apps.requisitions.models import Requisition
from apps.sourcing.models import RFQ
from apps.workflow.models import WorkflowTask


@login_required
def home(request):
    profile = getattr(request.user, "profile", None)
    tenant = profile.tenant if profile else None
    if tenant is None:
        return render(request, "dashboard/home.html", {"tenant": None})
    requisitions = Requisition.objects.filter(tenant=tenant)
    tasks = WorkflowTask.objects.filter(
        tenant=tenant,
        status__in=[WorkflowTask.Status.OPEN, WorkflowTask.Status.CLAIMED],
    )
    roles = set(request.user.groups.values_list("name", flat=True))
    my_tasks = tasks.filter(
        owner=request.user
    ).count() + tasks.filter(owner__isnull=True, role_name__in=roles).count()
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
        "correspondence_drafts": Correspondence.objects.filter(
            tenant=tenant,
            status__in=[
                Correspondence.Status.DRAFT,
                Correspondence.Status.AI_DRAFTED,
                Correspondence.Status.REVIEWED,
            ],
        ).count(),
    }
    queue = []
    if "procurement-odm" in roles or request.user.is_staff:
        queue.append(
            {
                "label": "PRs awaiting ODM review",
                "count": requisitions.filter(
                    status__in=[
                        Requisition.Status.SUBMITTED,
                        Requisition.Status.IN_REVIEW,
                    ]
                ).count(),
                "url": "/requisitions/?status=submitted",
            }
        )
    if "procurement-specialist" in roles or request.user.is_staff:
        queue.append(
            {
                "label": "Urgent requisitions for Purchasing",
                "count": requisitions.filter(
                    status=Requisition.Status.URGENT
                ).count(),
                "url": "/sourcing/",
            }
        )
        queue.append(
            {
                "label": "Approved requisitions to source",
                "count": requisitions.filter(
                    status=Requisition.Status.APPROVED
                ).count(),
                "url": "/sourcing/",
            }
        )
    if "procurement-site-lead" in roles or request.user.is_staff:
        queue.append(
            {
                "label": "POs awaiting Site Lead",
                "count": PurchaseOrder.objects.filter(
                    tenant=tenant,
                    status=PurchaseOrder.Status.PENDING_SITE_LEAD,
                ).count(),
                "url": "/purchasing/?status=pending_site_lead",
            }
        )
    if "procurement-strategic-lead" in roles or request.user.is_staff:
        queue.append(
            {
                "label": "POs awaiting Strategic Lead",
                "count": PurchaseOrder.objects.filter(
                    tenant=tenant,
                    status=PurchaseOrder.Status.PENDING_STRATEGIC_LEAD,
                ).count(),
                "url": "/purchasing/?status=pending_strategic_lead",
            }
        )
    if roles & {"storekeeper", "stockroom-lead"} or request.user.is_staff:
        queue.append(
            {
                "label": "Deliveries pending inspection",
                "count": Delivery.objects.filter(
                    tenant=tenant,
                    status=Delivery.Status.PENDING_INSPECTION,
                ).count(),
                "url": "/receiving/",
            }
        )
    if "requestor" in roles:
        queue.append(
            {
                "label": "My drafts and returned PRs",
                "count": requisitions.filter(
                    requester=request.user,
                    status__in=[
                        Requisition.Status.DRAFT,
                        Requisition.Status.RETURNED,
                    ],
                ).count(),
                "url": "/requisitions/?status=draft",
            }
        )
    status_rows = (
        requisitions.values("status")
        .annotate(total=Count("id"))
        .order_by("status")
    )
    recent = requisitions.select_related("requester").order_by("-created_at")[:8]
    recent_correspondence = (
        Correspondence.objects.filter(tenant=tenant)
        .select_related("created_by")
        .order_by("-created_at")[:6]
    )
    return render(
        request,
        "dashboard/home.html",
        {
            "tenant": tenant,
            "stats": stats,
            "status_rows": status_rows,
            "recent": recent,
            "recent_correspondence": recent_correspondence,
            "queue": queue,
        },
    )


def root(request):
    return redirect("dashboard:home")
