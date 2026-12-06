from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.paginator import Paginator
from django.db.models import F, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST, require_http_methods

from accounts.roles import role_by_slug
from accounts.views import render_access_denied

from . import services
from .conf import setting
from .forms import (
    AccountingReviewForm,
    AcknowledgeIssueForm,
    DeliveryForm,
    DemonstrationForm,
    InvoiceForm,
    IssueSlipForm,
    MaterialNeedForm,
    ODMDecisionForm,
    POApprovalForm,
    POReviewForm,
    PurchaseOrderForm,
    PurchaseRequestForm,
    QuotationForm,
    QuotationSelectionForm,
    StockAdjustmentForm,
    StockAdjustmentRequestForm,
)
from .models import (
    AIReview,
    Attachment,
    ClientDecision,
    ComplianceCheck,
    Delivery,
    Invoice,
    IssueSlip,
    Material,
    MaterialNeed,
    PurchaseOrder,
    PurchaseRequest,
    Quotation,
    SapPosting,
    StockAdjustment,
)
from .units import format_quantity
from .modules import (
    MODULES,
    ROLE_LABELS,
    default_module_for_user,
    modules_for_user,
    role_slugs_for_user,
)
from .policies import (
    can_acknowledge_issue,
    can_create_module,
    can_view_need,
    has_all_capabilities,
    has_capability,
    module_access_for_user,
    scope_queryset,
    scoped_model_queryset,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _role_context(user):
    role_slugs = role_slugs_for_user(user)
    if not role_slugs:
        return None
    return {"label": ", ".join(ROLE_LABELS[slug] for slug in role_slugs)}


def _base(request, module_key):
    """Return (permitted_module, nav_modules) or (None, nav_modules)."""
    nav_modules = modules_for_user(request.user)
    permitted = next((m for m in nav_modules if m["key"] == module_key), None)
    return permitted, nav_modules


def _module_definition_or_404(module):
    definition = next((e for e in MODULES if e["key"] == module), None)
    if definition is None:
        raise Http404("Unknown module.")
    return definition


def _get_scoped_or_404(user, module, reference):
    queryset = scoped_model_queryset(user, module)
    lookup = "code" if module == "stock" else "reference"
    return get_object_or_404(queryset, **{lookup: reference})


def _get_need_or_404(user, reference):
    need = get_object_or_404(MaterialNeed, reference=reference)
    if not can_view_need(user, need):
        raise Http404
    return need


def _chain_links(user, links):
    """Only expose linked records the user may actually open."""

    visible = []
    for module_key, reference in links:
        if not reference or module_access_for_user(user, module_key) is None:
            continue
        lookup = "code" if module_key == "stock" else "reference"
        if scoped_model_queryset(user, module_key).filter(
            **{lookup: reference}
        ).exists():
            visible.append({"module_key": module_key, "reference": reference})
    return visible


def _form_error_message(form):
    parts = []
    for field_name, errors in form.errors.items():
        if field_name == "__all__":
            label = ""
        else:
            label = form.fields[field_name].label if field_name in form.fields else ""
        for error in errors:
            parts.append(f"{label}: {error}" if label else str(error))
    return "; ".join(parts) or "The submitted values are not valid."


def _action_form(*, form, action_url, submit_label, title, description=""):
    return {
        "form": form,
        "action_url": action_url,
        "submit_label": submit_label,
        "title": title,
        "description": description,
    }


def _hardening_actions(request, module, obj):
    """Links to the exception-path forms, shown only when the status allows."""

    actions = []
    if module == "needs":
        if has_capability(request.user, "close_need") and obj.status not in {
            MaterialNeed.Status.CLOSED,
            MaterialNeed.Status.CANCELLED,
        }:
            actions.append(
                {
                    "label": "Close need",
                    "url": reverse("need_close", args=[obj.reference]),
                }
            )
        if has_capability(request.user, "cancel_need") and obj.status not in {
            MaterialNeed.Status.CLOSED,
            MaterialNeed.Status.CANCELLED,
        }:
            actions.append(
                {
                    "label": "Cancel need",
                    "url": reverse("need_cancel", args=[obj.reference]),
                }
            )
        if has_capability(request.user, "reopen_need") and obj.status in {
            MaterialNeed.Status.CONVERTED,
            MaterialNeed.Status.PARTIALLY_ISSUED,
            MaterialNeed.Status.CLOSED,
            MaterialNeed.Status.CANCELLED,
        }:
            actions.append(
                {
                    "label": "Reopen need",
                    "url": reverse("need_reopen", args=[obj.reference]),
                }
            )
    elif module == "requests":
        if has_capability(request.user, "revise_request") and obj.status in {
            PurchaseRequest.Status.RETURNED,
            PurchaseRequest.Status.REJECTED,
        }:
            actions.append(
                {
                    "label": "Revise and resubmit",
                    "url": reverse("request_revise", args=[obj.reference]),
                }
            )
        if has_capability(request.user, "cancel_request") and obj.status not in {
            PurchaseRequest.Status.CANCELLED,
            PurchaseRequest.Status.SUPERSEDED,
        }:
            actions.append(
                {
                    "label": "Cancel request",
                    "url": reverse("request_cancel", args=[obj.reference]),
                }
            )
    elif module == "orders":
        if has_capability(request.user, "revise_order") and obj.status in {
            PurchaseOrder.Status.REJECTED,
            PurchaseOrder.Status.DRAFT,
        }:
            actions.append(
                {
                    "label": "Revise order",
                    "url": reverse("order_revise", args=[obj.reference]),
                }
            )
        if has_capability(request.user, "cancel_order") and obj.status not in {
            PurchaseOrder.Status.CANCELLED,
            PurchaseOrder.Status.SUPERSEDED,
            PurchaseOrder.Status.DELIVERED,
        }:
            actions.append(
                {
                    "label": (
                        "Close remaining quantity"
                        if obj.status == PurchaseOrder.Status.PARTIALLY_DELIVERED
                        else "Cancel order"
                    ),
                    "url": reverse("order_cancel", args=[obj.reference]),
                }
            )
        if has_capability(request.user, "record_po_reference") and obj.status == PurchaseOrder.Status.APPROVED:
            actions.append(
                {
                    "label": "Dispatch to supplier",
                    "url": reverse("order_dispatch", args=[obj.reference]),
                }
            )
            actions.append(
                {
                    "label": "Supplier acknowledged",
                    "url": reverse("order_acknowledge", args=[obj.reference]),
                }
            )
    elif module == "deliveries":
        if has_capability(request.user, "inspect_delivery") and obj.status == Delivery.Status.PENDING_INSPECTION:
            actions.append(
                {
                    "label": "Accept delivery",
                    "url": reverse("delivery_accept", args=[obj.reference]),
                }
            )
            actions.append(
                {
                    "label": "Reject delivery",
                    "url": reverse("delivery_reject", args=[obj.reference]),
                }
            )
        if has_capability(request.user, "return_delivery") and obj.status in {
            Delivery.Status.ACCEPTED,
            Delivery.Status.PARTIALLY_ACCEPTED,
        }:
            actions.append(
                {
                    "label": "Return to supplier",
                    "url": reverse("delivery_return", args=[obj.reference]),
                }
            )
        if (
            has_capability(request.user, "inspect_delivery")
            and obj.quantity_rejected > 0
            and not obj.rejection_disposition
        ):
            actions.append(
                {
                    "label": "Record rejected quantity disposition",
                    "url": reverse("delivery_disposition", args=[obj.reference]),
                }
            )
    elif module == "issues":
        if has_capability(request.user, "resolve_issue_dispute") and obj.status == IssueSlip.Status.DISPUTED:
            actions.append(
                {
                    "label": "Resolve dispute",
                    "url": reverse("issue_resolve", args=[obj.reference]),
                }
            )
        if has_capability(request.user, "cancel_issue") and obj.status in {
            IssueSlip.Status.ISSUED,
            IssueSlip.Status.DISPUTED,
        }:
            actions.append(
                {
                    "label": "Cancel issue",
                    "url": reverse("issue_cancel", args=[obj.reference]),
                }
            )
    elif module == "invoices":
        if has_capability(request.user, "reopen_invoice") and obj.status in {
            Invoice.Status.DISPUTED,
            Invoice.Status.ON_HOLD,
            Invoice.Status.RETURNED,
        }:
            actions.append(
                {
                    "label": "Reopen invoice",
                    "url": reverse("invoice_reopen", args=[obj.reference]),
                }
            )
        if has_capability(request.user, "cancel_invoice") and obj.status != Invoice.Status.CANCELLED:
            actions.append(
                {
                    "label": "Cancel invoice",
                    "url": reverse("invoice_cancel", args=[obj.reference]),
                }
            )
        if has_capability(request.user, "approve_invoice_payment") and obj.status == Invoice.Status.MATCHED and obj.payment_status in {"not_ready", "awaiting_approval"}:
            actions.append(
                {
                    "label": "Approve payment",
                    "url": reverse("invoice_payment_approve", args=[obj.reference]),
                }
            )
        if has_capability(request.user, "mark_invoice_paid") and obj.payment_status == "approved":
            actions.append(
                {
                    "label": "Record payment",
                    "url": reverse("invoice_payment_record", args=[obj.reference]),
                }
            )
        if has_capability(request.user, "review_invoice") and obj.payment_status != "cancelled":
            actions.append(
                {
                    "label": "Record credit note",
                    "url": reverse("invoice_credit_note", args=[obj.reference]),
                }
            )
    elif module == "stock":
        if has_capability(request.user, "manage_stock"):
            actions.append(
                {
                    "label": "Request stock adjustment",
                    "url": reverse("stock_adjustment_request"),
                }
            )
            actions.append(
                {
                    "label": "Reconcile stock report",
                    "url": reverse("stock_reconcile"),
                }
            )
    if module in {"needs", "requests", "orders", "deliveries", "invoices"} and has_capability(
        request.user, "manage_attachments"
    ):
        actions.append(
            {
                "label": "Attach evidence",
                "url": reverse("attachment_add", args=[module, obj.reference]),
            }
        )
    return actions


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------

def _task_meta(obj):
    due = getattr(obj, "needed_by", None)
    if due:
        days = (due - timezone.localdate()).days
        if days < 0:
            return f"Overdue by {abs(days)} day{'s' if abs(days) != 1 else ''}", "danger"
        if days == 0:
            return "Due today", "warn"
        if days <= 3:
            return f"Due in {days} day{'s' if days != 1 else ''}", "warn"
        return f"Due {due:%d %b}", ""
    created = (
        getattr(obj, "created_at", None)
        or getattr(obj, "requested_at", None)
        or getattr(obj, "issued_at", None)
    )
    if created:
        return f"Created {timezone.localtime(created):%d %b}", ""
    return "", ""


def _work_items(user, role_slugs):
    """Return (actionable items, total count) for the user's current role."""
    items = []
    total = 0

    def add(
        module,
        queryset,
        subtitle,
        action_label="Review",
        title_getter=None,
        url_builder=None,
    ):
        nonlocal total
        total += queryset.count()
        for item in queryset[:5]:
            reference = (
                title_getter(item)
                if title_getter is not None
                else getattr(item, "reference", None) or getattr(item, "code", "")
            )
            if not reference:
                continue
            meta, tone = _task_meta(item)
            items.append(
                {
                    "module": module,
                    "title": reference,
                    "subtitle": subtitle,
                    "meta": meta,
                    "tone": tone,
                    "url": (
                        url_builder(item)
                        if url_builder is not None
                        else reverse("need_detail", args=[module, reference])
                    ),
                    "action_label": action_label,
                }
            )

    if "pr-creator" in role_slugs:
        add(
            "needs",
            scope_queryset(
                user,
                "needs",
                MaterialNeed.objects.filter(status=MaterialNeed.Status.OPEN).order_by(
                    "needed_by", "created_at"
                ),
            ),
            "Material need available for request preparation",
            "Prepare request",
        )
        add(
            "requests",
            PurchaseRequest.objects.filter(
                created_by=user,
                status__in=[
                    PurchaseRequest.Status.RETURNED,
                    PurchaseRequest.Status.REJECTED,
                ],
            ),
            "Purchase request returned for revision",
            "Revise request",
        )
    if "odm" in role_slugs:
        add(
            "requests",
            PurchaseRequest.objects.filter(
                status=PurchaseRequest.Status.PENDING_ODM
            ),
            "Purchase request awaiting your decision",
            "Decide",
        )
    if "procurement-specialist" in role_slugs:
        add(
            "requests",
            PurchaseRequest.objects.filter(
                status=PurchaseRequest.Status.APPROVED,
                purchase_orders__isnull=True,
            ),
            "Approved request ready for quotation / order",
            "Prepare order",
        )
        add(
            "orders",
            PurchaseOrder.objects.filter(
                status__in=[
                    PurchaseOrder.Status.DRAFT,
                    PurchaseOrder.Status.REJECTED,
                ]
            ),
            "Order returned for revision",
            "Revise order",
        )
    if "procurement-site-lead" in role_slugs:
        add(
            "orders",
            PurchaseOrder.objects.filter(status=PurchaseOrder.Status.SITE_REVIEW),
            "Purchase order awaiting your first review",
            "Review",
        )
    if "procurement-strategic-lead" in role_slugs:
        add(
            "orders",
            PurchaseOrder.objects.filter(
                status=PurchaseOrder.Status.STRATEGIC_APPROVAL
            ),
            "Purchase order awaiting your final approval",
            "Approve",
        )
    if "sic-stockroom-gr-creator" in role_slugs:
        add(
            "orders",
            PurchaseOrder.objects.filter(
                status__in=[
                    PurchaseOrder.Status.APPROVED,
                    PurchaseOrder.Status.PARTIALLY_DELIVERED,
                ]
            ),
            "Approved order awaiting a delivery record",
            "Record delivery",
        )
    if "dct" in role_slugs:
        add(
            "invoices",
            Invoice.objects.filter(status=Invoice.Status.LOGGED),
            "Invoice awaiting handoff to Accounting",
            "Hand off",
        )
    if "accounting-finance" in role_slugs:
        add(
            "invoices",
            Invoice.objects.filter(status=Invoice.Status.HANDED_OFF),
            "Invoice awaiting your review",
            "Review",
        )
    if "enduser-maintenance-lead" in role_slugs:
        add(
            "issues",
            scope_queryset(
                user,
                "issues",
                IssueSlip.objects.filter(status=IssueSlip.Status.ISSUED),
            ),
            "Issue slip awaiting your acknowledgement",
            "Acknowledge",
        )
    if "stockroom-lead" in role_slugs:
        add(
            "deliveries",
            Delivery.objects.filter(status=Delivery.Status.PENDING_INSPECTION),
            "Delivery awaiting your inspection",
            "Inspect",
        )
        add(
            "issues",
            IssueSlip.objects.filter(status=IssueSlip.Status.DISPUTED),
            "Issue dispute awaiting resolution",
            "Resolve",
        )
        add(
            "stock",
            StockAdjustment.objects.filter(status=StockAdjustment.Status.PENDING),
            "Stock adjustment awaiting approval",
            "Approve",
            title_getter=lambda item: f"ADJ-{item.pk}",
            url_builder=lambda item: reverse(
                "stock_adjustment_detail", args=[item.pk]
            ),
        )
    return items[:10], total


def _awaiting_count(user, role_slugs):
    return _work_items(user, role_slugs)[1]


NEW_ACTION_LABELS = {
    "needs": "New request",
    "requests": "New purchase request",
    "quotations": "New quotation",
    "orders": "New purchase order",
    "deliveries": "Record delivery",
    "issues": "Record issue",
    "invoices": "Log invoice",
    "stock": "Request stock adjustment",
}


@login_required
def dashboard(request):
    modules = modules_for_user(request.user)
    role_slugs = role_slugs_for_user(request.user)

    if request.user.is_superuser:
        return redirect("admin:index")
    if "system-administrator" in role_slugs:
        return redirect("system_admin_dashboard")
    if not modules:
        return render_access_denied(request)

    accessible = {module["key"] for module in modules}
    role = None
    description = None
    if role_slugs:
        role = {"label": ", ".join(ROLE_LABELS[slug] for slug in role_slugs)}
        if len(role_slugs) == 1:
            role_definition = role_by_slug(role_slugs[0])
            if role_definition:
                description = role_definition["purpose"]

    work_cache_key = f"sia:work-items:{request.user.pk}:{','.join(role_slugs)}"
    cached_work = cache.get(work_cache_key)
    if cached_work is None:
        work_items, action_count = _work_items(request.user, role_slugs)
        cache.set(work_cache_key, (work_items, action_count), 20)
    else:
        work_items, action_count = cached_work

    stock_alerts = None
    if "stock" in accessible:
        stock_alerts = Material.objects.filter(
            stock_on_hand__lte=F("reorder_level")
        ).count()

    focus_module = next(
        (m for m in modules if m["access"] == "act"),
        modules[0] if modules else None,
    )
    recent_columns = []
    recent_rows = []
    if focus_module is not None:
        recent_columns = _MODULE_COLUMNS.get(focus_module["key"], [])
        row_context = _module_row_context(request.user)
        recent_rows = [
            _row_for_module(focus_module["key"], obj, row_context)
            for obj in _module_queryset(request.user, focus_module["key"])[:5]
        ]

    action_module = next(
        (
            m
            for m in modules
            if m["access"] == "act" and can_create_module(request.user, m["key"])
        ),
        None,
    )
    if action_module is not None:
        primary_action = {
            "label": NEW_ACTION_LABELS.get(action_module["key"], "New record"),
            "url": reverse("form_page", args=[action_module["key"]]),
        }
    else:
        review_module = next(
            (m for m in modules if m["access"] == "act"),
            modules[0] if modules else None,
        )
        primary_action = (
            {
                "label": f"Review {review_module['label'].lower()}",
                "url": review_module["url"],
            }
            if review_module is not None
            else None
        )

    return render(request, "operations/dashboard.html", {
        "role": role,
        "role_description": description,
        "records_connected": True,
        "work_items": work_items,
        "action_count": action_count,
        "stock_alerts": stock_alerts,
        "recent_module": focus_module,
        "recent_columns": recent_columns,
        "recent_rows": recent_rows,
        "crumb_parent": "Workspace",
        "crumb_current": "My work",
        "nav_modules": modules,
        "active_module": None,
        "primary_action": primary_action,
    })


# ---------------------------------------------------------------------------
# Records list
# ---------------------------------------------------------------------------

_MODULE_COLUMNS = {
    "needs": [
        {"label": "Reference", "kind": "reference"},
        {"label": "Type"},
        {"label": "Material"},
        {"label": "Quantity", "kind": "number"},
        {"label": "Needed by"},
        {"label": "Status"},
    ],
    "requests": [
        {"label": "Reference", "kind": "reference"},
        {"label": "Linked need", "kind": "reference"},
        {"label": "Quantity", "kind": "number"},
        {"label": "PR reference"},
        {"label": "Status"},
    ],
    "quotations": [
        {"label": "Reference", "kind": "reference"},
        {"label": "Supplier"},
        {"label": "Total", "kind": "number"},
        {"label": "Selected"},
    ],
    "orders": [
        {"label": "Reference", "kind": "reference"},
        {"label": "Supplier"},
        {"label": "Quantity", "kind": "number"},
        {"label": "Total", "kind": "number"},
        {"label": "Status"},
    ],
    "deliveries": [
        {"label": "Reference", "kind": "reference"},
        {"label": "Purchase order", "kind": "reference"},
        {"label": "Qty received", "kind": "number"},
        {"label": "GR reference"},
        {"label": "Date"},
    ],
    "stock": [
        {"label": "Code", "kind": "reference"},
        {"label": "Material"},
        {"label": "Type"},
        {"label": "On hand", "kind": "number"},
        {"label": "Unit"},
        {"label": "Reorder level", "kind": "number"},
    ],
    "issues": [
        {"label": "Reference", "kind": "reference"},
        {"label": "Material"},
        {"label": "Qty issued", "kind": "number"},
        {"label": "Status"},
    ],
    "invoices": [
        {"label": "Reference", "kind": "reference"},
        {"label": "Invoice no."},
        {"label": "Amount", "kind": "number"},
        {"label": "Status"},
    ],
}


def _module_row_context(user):
    roles = set(role_slugs_for_user(user))
    return {
        "user_id": user.pk,
        "roles": roles,
        "requests_access": module_access_for_user(user, "requests"),
        "orders_access": module_access_for_user(user, "orders"),
        "can_prepare_requests": has_all_capabilities(
            user, "prepare_pr", "record_pr_reference"
        ),
    }


def _need_reference_only(need, ctx):
    """Mirror can_view_need without a per-row query."""

    if need is None:
        return True
    roles = ctx["roles"]
    if roles & {"odm", "procurement-specialist"}:
        return False
    if "enduser-maintenance-lead" in roles and need.created_by_id == ctx["user_id"]:
        return False
    if "pr-creator" in roles and need.status == MaterialNeed.Status.OPEN:
        return False
    return not (
        ctx["can_prepare_requests"] and ctx["requests_access"] is not None
    )


def _module_queryset(user, module_key):
    if module_key == "needs":
        return scope_queryset(
            user,
            module_key,
            MaterialNeed.objects.select_related("material"),
        )
    if module_key == "requests":
        return scope_queryset(
            user,
            module_key,
            PurchaseRequest.objects.select_related(
                "material_need", "material_need__material"
            ),
        )
    if module_key == "quotations":
        return scope_queryset(
            user, module_key, Quotation.objects.select_related("supplier")
        )
    if module_key == "orders":
        return scope_queryset(
            user,
            module_key,
            PurchaseOrder.objects.select_related(
                "supplier",
                "purchase_request__material_need",
                "purchase_request__material_need__material",
            ),
        )
    if module_key == "deliveries":
        return scope_queryset(
            user,
            module_key,
            Delivery.objects.select_related(
                "purchase_order__purchase_request__material_need"
            ),
        )
    if module_key == "stock":
        return scope_queryset(user, module_key, Material.objects.all())
    if module_key == "issues":
        return scope_queryset(
            user, module_key, IssueSlip.objects.select_related("material")
        )
    if module_key == "invoices":
        return scope_queryset(user, module_key, Invoice.objects.all())
    return MaterialNeed.objects.none()


def _status_search_q(status_choices, query):
    codes = [
        code
        for code, label in status_choices
        if query in code or query in label.lower()
    ]
    return Q(status__in=codes) if codes else Q(pk__in=[])


def _module_search_q(module_key, query):
    """Translate the free-text row filter into a database predicate."""

    if not query:
        return Q()
    q = query.lower()
    if module_key == "needs":
        return (
            Q(reference__icontains=q)
            | Q(item_type__icontains=q)
            | Q(material__name__icontains=q)
            | Q(material__code__icontains=q)
            | _status_search_q(MaterialNeed.Status.choices, q)
        )
    if module_key == "requests":
        return (
            Q(reference__icontains=q)
            | Q(material_need__reference__icontains=q)
            | Q(sap_pr_number__icontains=q)
            | _status_search_q(PurchaseRequest.Status.choices, q)
        )
    if module_key == "quotations":
        condition = Q(reference__icontains=q) | Q(supplier__name__icontains=q)
        if q == "yes":
            condition |= Q(is_selected=True)
        elif q == "no":
            condition |= Q(is_selected=False)
        return condition
    if module_key == "orders":
        return (
            Q(reference__icontains=q)
            | Q(supplier__name__icontains=q)
            | _status_search_q(PurchaseOrder.Status.choices, q)
        )
    if module_key == "deliveries":
        return (
            Q(reference__icontains=q)
            | Q(purchase_order__reference__icontains=q)
            | Q(sap_gr_number__icontains=q)
            | _status_search_q(Delivery.Status.choices, q)
        )
    if module_key == "stock":
        condition = (
            Q(code__icontains=q) | Q(name__icontains=q) | Q(unit__icontains=q)
        )
        if "non-standard" in q or "non standard" in q:
            condition |= Q(is_non_standard=True)
        return condition
    if module_key == "issues":
        return (
            Q(reference__icontains=q)
            | Q(material__name__icontains=q)
            | Q(material__code__icontains=q)
            | _status_search_q(IssueSlip.Status.choices, q)
        )
    if module_key == "invoices":
        return (
            Q(reference__icontains=q)
            | Q(invoice_number__icontains=q)
            | _status_search_q(Invoice.Status.choices, q)
        )
    return Q(pk__in=[])


def _row_for_module(module_key, obj, ctx):
    if module_key == "needs":
        return [
            {"kind": "reference", "value": obj.reference},
            {"kind": "text", "value": obj.item_type_label},
            {"kind": "text", "value": str(obj.material)},
            {
                "kind": "number",
                "value": format_quantity(obj.quantity, obj.unit or obj.material.unit),
            },
            {"kind": "text", "value": str(obj.needed_by) if obj.needed_by else "—"},
            {"kind": "status", "value": obj.get_status_display()},
        ]
    if module_key == "requests":
        return [
            {"kind": "reference", "value": obj.reference},
            {
                "kind": "reference",
                "value": obj.material_need.reference,
                "module_key": "needs",
                "reference_only": _need_reference_only(obj.material_need, ctx),
            },
            {
                "kind": "number",
                "value": format_quantity(
                    obj.material_need.quantity,
                    obj.material_need.unit or obj.material_need.material.unit,
                ),
            },
            {"kind": "text", "value": obj.sap_pr_number or "—"},
            {"kind": "status", "value": obj.get_status_display()},
        ]
    if module_key == "quotations":
        return [
            {"kind": "reference", "value": obj.reference},
            {"kind": "text", "value": str(obj.supplier)},
            {"kind": "number", "value": str(obj.total_amount)},
            {"kind": "text", "value": "Yes" if obj.is_selected else "No"},
        ]
    if module_key == "orders":
        return [
            {"kind": "reference", "value": obj.reference},
            {"kind": "text", "value": str(obj.supplier)},
            {
                "kind": "number",
                "value": format_quantity(
                    obj.purchase_request.material_need.quantity,
                    obj.purchase_request.material_need.unit
                    or obj.purchase_request.material_need.material.unit,
                ),
            },
            {"kind": "number", "value": str(obj.total_amount)},
            {"kind": "status", "value": obj.get_status_display()},
        ]
    if module_key == "deliveries":
        return [
            {"kind": "reference", "value": obj.reference},
            {
                "kind": "reference",
                "value": obj.purchase_order.reference,
                "module_key": "orders",
                "reference_only": ctx["orders_access"] is None,
            },
            {
                "kind": "number",
                "value": (
                    f"{obj.quantity_received} "
                    f"{obj.purchase_order.purchase_request.material_need.unit}"
                ).strip(),
            },
            {"kind": "text", "value": obj.sap_gr_number or "—"},
            {"kind": "text", "value": str(obj.delivery_date)},
        ]
    if module_key == "stock":
        return [
            {"kind": "reference", "value": obj.code},
            {"kind": "text", "value": obj.name},
            {
                "kind": "text",
                "value": "Non-standard" if obj.is_non_standard else "Standard",
            },
            {"kind": "number", "value": str(obj.stock_on_hand)},
            {"kind": "text", "value": obj.unit},
            {"kind": "number", "value": str(obj.reorder_level)},
        ]
    if module_key == "issues":
        return [
            {"kind": "reference", "value": obj.reference},
            {"kind": "text", "value": str(obj.material)},
            {
                "kind": "number",
                "value": f"{obj.quantity_issued} {obj.material.unit}".strip(),
            },
            {"kind": "status", "value": obj.get_status_display()},
        ]
    if module_key == "invoices":
        return [
            {"kind": "reference", "value": obj.reference},
            {"kind": "text", "value": obj.invoice_number},
            {"kind": "number", "value": str(obj.amount)},
            {"kind": "status", "value": obj.get_status_display()},
        ]
    return []


@login_required
def records_home(request):
    module = default_module_for_user(request.user)
    if module is None:
        return render_access_denied(request)
    return redirect("records", module=module["key"])


@login_required
def records(request, module):
    _module_definition_or_404(module)
    permitted_module, nav_modules = _base(request, module)
    if permitted_module is None:
        return render_access_denied(request)

    query = request.GET.get("q", "").strip()
    queryset = _module_queryset(request.user, module)
    if query:
        queryset = queryset.filter(_module_search_q(module, query))
    page_obj = Paginator(queryset, setting("PAGE_SIZE")).get_page(
        request.GET.get("page")
    )
    row_context = _module_row_context(request.user)
    rows = [
        _row_for_module(module, obj, row_context)
        for obj in page_obj.object_list
    ]
    can_create = can_create_module(request.user, module)
    return render(request, "operations/records.html", {
        "module": permitted_module,
        "columns": _MODULE_COLUMNS.get(module, []),
        "rows": rows,
        "page_obj": page_obj,
        "record_count": page_obj.paginator.count,
        "query": request.GET.get("q", ""),
        "records_connected": True,
        "data_source": "PostgreSQL",
        "title": "No records yet",
        "body": "No records are visible for this module.",
        "can_create": can_create,
        "new_url": reverse("form_page", args=[module]) if can_create else "",
        "new_label": NEW_ACTION_LABELS.get(module, "New record"),
        "role": _role_context(request.user),
        "crumb_parent": "Workspace",
        "crumb_current": permitted_module["label"],
        "nav_modules": nav_modules,
        "active_module": module,
    })


# ---------------------------------------------------------------------------
# Record detail
# ---------------------------------------------------------------------------

@login_required
def need_detail(request, module, reference):
    _module_definition_or_404(module)
    permitted_module, nav_modules = _base(request, module)
    if permitted_module is None:
        return render_access_denied(request)

    ctx = {
        "module": permitted_module,
        "reference": reference,
        "role": _role_context(request.user),
        "crumb_parent": permitted_module["label"],
        "crumb_current": reference,
        "nav_modules": nav_modules,
        "active_module": module,
        "chain": [],
        "reference_only_links": [],
        "actions": [],
        "action_message": "",
        "action_form": None,
        "ledger": [],
        "ai_enabled": setting("AI_REVIEW_ENABLED"),
        "rules_enabled": setting("RULES_ENABLED"),
        "can_request_ai": has_capability(request.user, "request_ai_review"),
        "can_run_compliance": has_capability(
            request.user, "acknowledge_compliance"
        ),
        "open_client_decisions": ClientDecision.objects.filter(
            status=ClientDecision.Status.OPEN
        ).order_by("due_at", "key")[:3],
    }
    try:
        hardening_obj = _get_scoped_or_404(request.user, module, reference)
    except Http404:
        hardening_obj = None
    if hardening_obj is not None:
        ctx["hardening_actions"] = _hardening_actions(
            request, module, hardening_obj
        )
        object_type = hardening_obj.__class__.__name__
        object_id = str(hardening_obj.pk)
        ctx["ai_reviews"] = AIReview.objects.filter(
            object_type=object_type, object_id=object_id
        ).select_related("requested_by", "decided_by")[:5]
        ctx["compliance_checks"] = ComplianceCheck.objects.filter(
            object_type=object_type, object_id=object_id
        ).order_by("-checked_at")[:20]
        ctx["sap_postings"] = SapPosting.objects.filter(
            object_type=object_type, object_id=object_id
        ).order_by("-requested_at")[:5]
        ctx["attachments"] = Attachment.objects.filter(
            object_type=object_type, object_id=object_id
        ).order_by("-uploaded_at")[:20]

    if module == "needs":
        return _detail_need(request, reference, ctx)
    if module == "requests":
        return _detail_pr(request, reference, ctx)
    if module == "quotations":
        return _detail_quotation(request, reference, ctx)
    if module == "orders":
        return _detail_po(request, reference, ctx)
    if module == "deliveries":
        return _detail_delivery(request, reference, ctx)
    if module == "stock":
        return _detail_stock(request, reference, ctx)
    if module == "issues":
        return _detail_issue(request, reference, ctx)
    if module == "invoices":
        return _detail_invoice(request, reference, ctx)

    raise Http404("Unknown module.")


def _detail_need(request, reference, ctx):
    obj = _get_need_or_404(request.user, reference)
    is_non_standard = obj.item_type == MaterialNeed.ItemType.NON_STANDARD
    unit = obj.unit or obj.material.unit
    sap_display = (
        "Not applicable - non-standard item"
        if is_non_standard
        else (obj.sap_material_code or "Not recorded")
    )
    ctx["status"] = obj.get_status_display()
    ctx["fields"] = [
        {"label": "Reference", "value": obj.reference},
        {"label": "Item type", "value": obj.item_type_label},
        {"label": "Department", "value": str(obj.department)},
        {"label": "Material", "value": str(obj.material)},
        {"label": "SAP material code", "value": sap_display},
        {"label": "Area / machine", "value": obj.area or "—"},
        {"label": "Description", "value": obj.description or "—"},
        {"label": "Specification", "value": obj.specification or "—"},
        {"label": "Quantity", "value": format_quantity(obj.quantity, unit)},
        {"label": "Unit", "value": unit},
        {"label": "Needed by", "value": str(obj.needed_by) if obj.needed_by else "—"},
        {"label": "Purpose", "value": obj.purpose or "—"},
        {"label": "Status", "value": obj.get_status_display()},
        {"label": "Raised by", "value": obj.created_by.get_full_name() or obj.created_by.username},
        {"label": "Created", "value": obj.created_at.strftime("%Y-%m-%d %H:%M")},
    ]
    ctx["chain"] = _chain_links(
        request.user,
        [("requests", pr.reference) for pr in obj.purchase_requests.all()],
    )
    ctx["action_message"] = (
        "Needs are read-only after submission. Create a new need for a different requirement."
    )
    return render(request, "operations/need_detail.html", ctx)


def _detail_pr(request, reference, ctx):
    obj = _get_scoped_or_404(request.user, "requests", reference)
    ctx["status"] = obj.get_status_display()
    ctx["fields"] = [
        {"label": "Reference", "value": obj.reference},
        {"label": "Linked need", "value": obj.material_need.reference},
        {"label": "PR reference", "value": obj.sap_pr_number or "Not recorded"},
        {"label": "Status", "value": obj.get_status_display()},
        {"label": "Decision notes", "value": obj.decision_notes or "—"},
        {"label": "Created by", "value": obj.created_by.username},
        {"label": "Decided by", "value": obj.decided_by.username if obj.decided_by else "—"},
        {"label": "Created", "value": obj.created_at.strftime("%Y-%m-%d %H:%M")},
    ]
    linked_need = obj.material_need
    if can_view_need(request.user, linked_need):
        ctx["chain"] = [
            {"module_key": "needs", "reference": linked_need.reference},
        ]
    else:
        ctx["reference_only_links"] = [
            {
                "module_key": "needs",
                "reference": linked_need.reference,
                "label": "Material Need",
                "note": "Reference only — not available to your role",
            }
        ]

    if has_capability(request.user, "record_pr_decision") and obj.status == PurchaseRequest.Status.PENDING_ODM:
        ctx["action_form"] = _action_form(
            form=ODMDecisionForm(),
            action_url=reverse("request_decide", args=[obj.reference]),
            submit_label="Record decision",
            title="ODM decision",
            description="You may approve, return, or reject this request. Request fields stay read-only.",
        )
    elif obj.status == PurchaseRequest.Status.APPROVED:
        ctx["action_message"] = "This request is approved and queued for sourcing."
    elif obj.status == PurchaseRequest.Status.RETURNED:
        if has_capability(request.user, "revise_request"):
            ctx["action_message"] = (
                "This request was returned for correction. Revise it to create a "
                "linked replacement request; the returned record stays in history."
            )
            ctx["actions"] = [
                {
                    "label": "Revise and resubmit",
                    "url": reverse("request_revise", args=[obj.reference]),
                }
            ]
        else:
            ctx["action_message"] = (
                "This request was returned for correction. A PR Creator must revise "
                "and resubmit it; the returned record stays in history."
            )
    elif obj.status == PurchaseRequest.Status.REJECTED:
        if has_capability(request.user, "revise_request"):
            ctx["action_message"] = (
                "This request was rejected. You may revise it with a reason or cancel it."
            )
            ctx["actions"] = [
                {
                    "label": "Revise and resubmit",
                    "url": reverse("request_revise", args=[obj.reference]),
                }
            ]
        else:
            ctx["action_message"] = "This request was rejected and is closed."
    else:
        ctx["action_message"] = "No actions are available for this record in its current status."
    return render(request, "operations/need_detail.html", ctx)


def _detail_quotation(request, reference, ctx):
    obj = _get_scoped_or_404(request.user, "quotations", reference)
    ctx["status"] = "Selected" if obj.is_selected else "Not selected"
    ctx["fields"] = [
        {"label": "Reference", "value": obj.reference},
        {"label": "Purchase request", "value": obj.purchase_request.reference},
        {"label": "Supplier", "value": str(obj.supplier)},
        {"label": "Unit price", "value": str(obj.unit_price)},
        {"label": "Total amount", "value": str(obj.total_amount)},
        {"label": "Lead time (days)", "value": str(obj.lead_time_days) if obj.lead_time_days else "—"},
        {"label": "Payment terms", "value": obj.payment_terms or "—"},
        {"label": "Warranty", "value": obj.warranty or "—"},
        {"label": "Score", "value": str(obj.score) if obj.score is not None else "—"},
        {"label": "Selected", "value": "Yes" if obj.is_selected else "No"},
        {"label": "Selected by", "value": obj.selected_by.username if obj.selected_by else "—"},
        {"label": "Selection notes", "value": obj.selection_notes or "—"},
        {"label": "Notes", "value": obj.notes or "—"},
    ]
    ctx["chain"] = _chain_links(
        request.user,
        [("requests", obj.purchase_request.reference)],
    )

    can_select = (
        has_capability(request.user, "manage_quotations")
        and obj.purchase_request.status == PurchaseRequest.Status.APPROVED
        and not PurchaseOrder.objects.filter(purchase_request=obj.purchase_request).exists()
    )
    if can_select:
        ctx["action_form"] = _action_form(
            form=QuotationSelectionForm(),
            action_url=reverse("quotation_select", args=[obj.reference]),
            submit_label="Select this quotation" if not obj.is_selected else "Update selection notes",
            title="Select the winning quotation",
            description="Only one quotation can be selected for a request. The PO must use it.",
        )
    else:
        ctx["action_message"] = "Quotation records are read-only in the current state."
    return render(request, "operations/need_detail.html", ctx)


def _detail_po(request, reference, ctx):
    obj = _get_scoped_or_404(request.user, "orders", reference)
    ctx["status"] = obj.get_status_display()
    need = obj.purchase_request.material_need
    unit = need.unit or need.material.unit
    ordered_quantity = obj.quantity_ordered or need.quantity
    delivered_quantity = sum(
        (
            delivery.quantity_accepted - delivery.quantity_returned
            for delivery in obj.deliveries.filter(
                status__in=[
                    Delivery.Status.ACCEPTED,
                    Delivery.Status.PARTIALLY_ACCEPTED,
                    Delivery.Status.RETURNED,
                ]
            )
        ),
        start=0,
    )
    expected_delivery = None
    if obj.quotation and obj.quotation.lead_time_days:
        baseline = obj.sent_at or obj.approved_at
        if baseline is not None:
            expected_delivery = (baseline + timedelta(days=obj.quotation.lead_time_days)).date()
    ctx["fields"] = [
        {"label": "Reference", "value": obj.reference},
        {"label": "Purchase request", "value": obj.purchase_request.reference},
        {"label": "Supplier", "value": str(obj.supplier)},
        {"label": "PO reference", "value": obj.sap_po_number or "Not recorded"},
        {"label": "Quantity ordered", "value": format_quantity(ordered_quantity, unit)},
        {"label": "Unit price", "value": f"{obj.unit_price} {obj.currency}".strip()},
        {"label": "Total amount", "value": f"{obj.total_amount} {obj.currency}".strip()},
        {"label": "Accepted quantity", "value": format_quantity(delivered_quantity, unit)},
        {"label": "Dispatch", "value": obj.get_dispatch_status_display()},
        {"label": "Expected delivery", "value": expected_delivery or "Not calculated"},
        {"label": "Status", "value": obj.get_status_display()},
        {"label": "Created by", "value": obj.created_by.username},
        {"label": "Reviewed by", "value": obj.reviewed_by.username if obj.reviewed_by else "—"},
        {"label": "Review notes", "value": obj.review_notes or "—"},
        {"label": "Approved by", "value": obj.approved_by.username if obj.approved_by else "—"},
        {"label": "Approval notes", "value": obj.approval_notes or "—"},
    ]
    ctx["chain"] = _chain_links(
        request.user,
        [
            ("requests", obj.purchase_request.reference),
            ("quotations", obj.quotation.reference if obj.quotation else ""),
        ],
    )

    if has_capability(request.user, "review_po") and obj.status == PurchaseOrder.Status.SITE_REVIEW:
        ctx["action_form"] = _action_form(
            form=POReviewForm(),
            action_url=reverse("order_review", args=[obj.reference]),
            submit_label="Record first review",
            title="First-stage review (Site Lead)",
            description="Endorsing sends the order to the Strategic Lead. Returning sends it back to the specialist.",
        )
    elif has_capability(request.user, "approve_po") and obj.status == PurchaseOrder.Status.STRATEGIC_APPROVAL:
        ctx["action_form"] = _action_form(
            form=POApprovalForm(),
            action_url=reverse("order_approve", args=[obj.reference]),
            submit_label="Record final decision",
            title="Final approval (Strategic Lead)",
            description="Approval is only available after the first-stage review.",
        )
    elif has_capability(request.user, "record_po_reference") and obj.status == PurchaseOrder.Status.DRAFT:
        ctx["action_form"] = _action_form(
            form=None,
            action_url=reverse("order_resubmit", args=[obj.reference]),
            submit_label="Resubmit for first review",
            title="Returned order",
            description="This order was returned by the Site Lead. Resubmit it for a new first review.",
        )
    else:
        ctx["action_message"] = "No actions are available for this record in its current status for your role."
    return render(request, "operations/need_detail.html", ctx)


def _detail_delivery(request, reference, ctx):
    obj = _get_scoped_or_404(request.user, "deliveries", reference)
    need = obj.purchase_order.purchase_request.material_need
    unit = need.unit or need.material.unit
    ctx["status"] = obj.get_status_display()
    ctx["fields"] = [
        {"label": "Reference", "value": obj.reference},
        {"label": "Purchase order", "value": obj.purchase_order.reference},
        {"label": "Status", "value": obj.get_status_display()},
        {"label": "Quantity received", "value": f"{obj.quantity_received} {unit}".strip()},
        {"label": "Quantity accepted", "value": f"{obj.quantity_accepted} {unit}".strip()},
        {"label": "Quantity rejected", "value": f"{obj.quantity_rejected} {unit}".strip()},
        {"label": "Quantity returned", "value": f"{obj.quantity_returned} {unit}".strip()},
        {
            "label": "Rejected disposition",
            "value": obj.get_rejection_disposition_display() if obj.rejection_disposition else "Pending",
        },
        {"label": "Disposition notes", "value": obj.rejection_disposition_notes or "—"},
        {"label": "Delivery date", "value": str(obj.delivery_date)},
        {"label": "GR reference", "value": obj.sap_gr_number or "Deferred / not recorded"},
        {"label": "Batch", "value": obj.batch_number or "—"},
        {"label": "Expiry", "value": str(obj.expiry_date) if obj.expiry_date else "—"},
        {"label": "Inspection notes", "value": obj.inspection_notes or "—"},
        {"label": "Remarks", "value": obj.remarks or "—"},
        {"label": "Received by", "value": obj.received_by.username},
        {"label": "Inspected by", "value": obj.inspected_by.username if obj.inspected_by else "Pending"},
    ]
    ctx["chain"] = _chain_links(
        request.user,
        [("orders", obj.purchase_order.reference)],
    )
    if obj.status == Delivery.Status.PENDING_INSPECTION:
        ctx["action_message"] = "Awaiting inspection. Stock has not been posted yet."
    elif obj.status == Delivery.Status.ACCEPTED:
        ctx["action_message"] = "Accepted. Stock was posted on acceptance."
    elif obj.status == Delivery.Status.PARTIALLY_ACCEPTED:
        ctx["action_message"] = "Partially accepted. Only the accepted quantity was posted to stock."
    elif obj.status == Delivery.Status.REJECTED:
        ctx["action_message"] = "Rejected. No stock was posted; procurement must resolve the delivery."
    elif obj.status == Delivery.Status.RETURNED:
        ctx["action_message"] = "Returned to supplier. The accepted stock was reversed."
    return render(request, "operations/need_detail.html", ctx)


def _detail_stock(request, reference, ctx):
    obj = _get_scoped_or_404(request.user, "stock", reference)
    ctx["status"] = "Stock item"
    ctx["fields"] = [
        {"label": "Code", "value": obj.code},
        {"label": "Material", "value": obj.name},
        {"label": "Type", "value": "Non-standard" if obj.is_non_standard else "Standard"},
        {"label": "Unit", "value": obj.unit},
        {"label": "Stock on hand", "value": str(obj.stock_on_hand)},
        {"label": "Reorder level", "value": str(obj.reorder_level)},
    ]
    movements = obj.stock_movements.select_related("actor", "delivery", "issue")[:25]
    ctx["ledger"] = [
        {
            "created_at": movement.created_at,
            "actor": movement.actor.username if movement.actor else "System",
            "delta": f"{movement.delta:+}",
            "reason": movement.get_reason_display(),
            "note": movement.note or "—",
            "source": (
                movement.delivery.reference
                if movement.delivery
                else movement.issue.reference
                if movement.issue
                else "—"
            ),
        }
        for movement in movements
    ]
    ctx["action_message"] = "Stock changes are recorded through controlled stock transactions."
    return render(request, "operations/need_detail.html", ctx)


def _detail_issue(request, reference, ctx):
    obj = _get_scoped_or_404(request.user, "issues", reference)
    ctx["status"] = obj.get_status_display()
    ctx["fields"] = [
        {"label": "Reference", "value": obj.reference},
        {"label": "Material", "value": str(obj.material)},
        {"label": "Quantity issued", "value": f"{obj.quantity_issued} {obj.material.unit}".strip()},
        {"label": "Department", "value": str(obj.department) if obj.department else "—"},
        {"label": "Linked need", "value": obj.material_need.reference if obj.material_need else "—"},
        {"label": "Status", "value": obj.get_status_display()},
        {"label": "Issued by", "value": obj.issued_by.username},
        {"label": "Issued at", "value": obj.issued_at.strftime("%Y-%m-%d %H:%M")},
        {"label": "Acknowledged by", "value": obj.acknowledged_by.username if obj.acknowledged_by else "Pending"},
        {"label": "Condition notes", "value": obj.condition_notes or "—"},
        {"label": "Disputed quantity", "value": str(obj.quantity_disputed or 0)},
        {"label": "Resolution", "value": obj.get_resolution_display() if obj.resolution else "—"},
        {"label": "Resolution notes", "value": obj.resolution_notes or "—"},
        {"label": "Resolved by", "value": obj.resolved_by.username if obj.resolved_by else "—"},
    ]
    links = []
    if obj.material_need:
        links.append(("needs", obj.material_need.reference))
    ctx["chain"] = _chain_links(request.user, links)

    if can_acknowledge_issue(request.user, obj) and obj.status == IssueSlip.Status.ISSUED:
        ctx["action_form"] = _action_form(
            form=AcknowledgeIssueForm(),
            action_url=reverse("issue_acknowledge", args=[obj.reference]),
            submit_label="Record acknowledgement",
            title="Acknowledge or dispute this issue",
            description="A dispute records a condition problem and keeps the event in the audit trail.",
        )
    elif obj.status == IssueSlip.Status.ACKNOWLEDGED:
        ctx["action_message"] = "This issue has been acknowledged by the requester."
    elif obj.status == IssueSlip.Status.DISPUTED:
        ctx["action_message"] = (
            "This issue is disputed. A Stockroom Lead must resolve it by restocking, "
            "replacing, writing off, or accepting the item."
        )
    elif obj.status == IssueSlip.Status.RESOLVED:
        ctx["action_message"] = "This dispute has been resolved and the resolution is audited."
    elif obj.status == IssueSlip.Status.CANCELLED:
        ctx["action_message"] = "This issue was cancelled. The stock treatment is recorded in the cancellation audit."
    else:
        ctx["action_message"] = "No actions are available for this record."
    return render(request, "operations/need_detail.html", ctx)


def _detail_invoice(request, reference, ctx):
    obj = _get_scoped_or_404(request.user, "invoices", reference)
    ctx["status"] = obj.get_status_display()
    ctx["fields"] = [
        {"label": "Reference", "value": obj.reference},
        {"label": "Invoice number", "value": obj.invoice_number},
        {"label": "Supplier", "value": obj.supplier.name if obj.supplier else "—"},
        {"label": "Invoice date", "value": str(obj.invoice_date) if obj.invoice_date else "—"},
        {"label": "Amount", "value": f"{obj.amount} {obj.currency}".strip()},
        {"label": "Quantity invoiced", "value": str(obj.quantity_invoiced)},
        {"label": "Status", "value": obj.get_status_display()},
        {"label": "Match status", "value": obj.match_status or "Not computed"},
        {"label": "Payment status", "value": obj.get_payment_status_display()},
        {"label": "Payment reference", "value": obj.payment_reference or "—"},
        {"label": "Purchase order", "value": obj.purchase_order.reference},
        {"label": "Delivery / GR", "value": obj.delivery.reference if obj.delivery else "—"},
        {"label": "Logged by", "value": obj.logged_by.username},
        {"label": "Handed off by", "value": obj.handed_off_by.username if obj.handed_off_by else "—"},
        {"label": "Reviewed by", "value": obj.reviewed_by.username if obj.reviewed_by else "—"},
        {"label": "DCT remarks", "value": obj.remarks or "—"},
        {"label": "Review remarks", "value": obj.review_remarks or "—"},
    ]
    match = obj.matches.order_by("-computed_at").first()
    if match is not None:
        ctx["fields"].extend(
            [
                {"label": "Match result", "value": match.result},
                {"label": "Ordered value", "value": str(match.ordered_value)},
                {"label": "Accepted value", "value": str(match.accepted_value)},
                {"label": "Invoiced value", "value": str(match.invoiced_value)},
                {"label": "Price variance", "value": str(match.price_variance)},
                {"label": "Quantity variance", "value": str(match.quantity_variance)},
                {"label": "Tolerance", "value": str(match.tolerance)},
                {"label": "Match computed", "value": match.computed_at.strftime("%Y-%m-%d %H:%M")},
            ]
        )
    links = [("orders", obj.purchase_order.reference)]
    if obj.delivery:
        links.append(("deliveries", obj.delivery.reference))
    ctx["chain"] = _chain_links(request.user, links)

    if has_capability(request.user, "log_invoice") and obj.status in {
        Invoice.Status.RETURNED,
        Invoice.Status.DISPUTED,
    }:
        ctx["actions"] = [
            {
                "label": "Correct invoice",
                "url": reverse("invoice_correct", args=[obj.reference]),
            }
        ]
        ctx["action_message"] = (
            "Accounting returned this invoice. Correct the details and hand it off again."
        )
    elif has_capability(request.user, "record_handoff") and obj.status == Invoice.Status.LOGGED:
        ctx["action_form"] = _action_form(
            form=None,
            action_url=reverse("invoice_handoff", args=[obj.reference]),
            submit_label="Hand off to Accounting",
            title="Invoice handoff",
            description="This records DCT's handoff. Accounting records the separate review outcome.",
        )
    elif has_capability(request.user, "review_invoice") and obj.status == Invoice.Status.HANDED_OFF:
        ctx["action_form"] = _action_form(
            form=AccountingReviewForm(),
            action_url=reverse("invoice_review", args=[obj.reference]),
            submit_label="Record review outcome",
            title="Accounting review",
            description="Record matched, disputed, on hold, or returned. Matching is computed against the PO and accepted receipts.",
        )
    else:
        ctx["action_message"] = "No actions are available for this record in its current status for your role."
    return render(request, "operations/need_detail.html", ctx)


# ---------------------------------------------------------------------------
# Form page - creation handlers
# ---------------------------------------------------------------------------

@login_required
@require_http_methods(["GET", "POST"])
def form_page(request, module):
    _module_definition_or_404(module)
    permitted_module, nav_modules = _base(request, module)
    if permitted_module is None or not can_create_module(request.user, module):
        return render_access_denied(request)

    handlers = {
        "needs": _create_need,
        "requests": _create_pr,
        "quotations": _create_quotation,
        "orders": _create_po,
        "deliveries": _create_delivery,
        "stock": _create_stock_adjustment,
        "issues": _create_issue,
        "invoices": _create_invoice,
    }
    handler = handlers.get(module)
    if handler is None:
        form = DemonstrationForm(request.POST if request.method == "POST" else None)
        return _render_form(request, permitted_module, nav_modules, form)
    return handler(request, permitted_module, nav_modules)


def _render_form(request, permitted_module, nav_modules, form, extra_ctx=None):
    ctx = {
        "module": permitted_module,
        "form": form,
        "cancel_url": permitted_module["url"],
        "role": _role_context(request.user),
        "crumb_parent": permitted_module["label"],
        "crumb_current": "New record",
        "nav_modules": nav_modules,
        "active_module": permitted_module["key"],
    }
    if extra_ctx:
        ctx.update(extra_ctx)
    return render(request, "operations/form_page.html", ctx)


def _create_need(request, permitted_module, nav_modules):
    initial = {"item_type": MaterialNeed.ItemType.STANDARD}
    profile = getattr(request.user, "profile", None)
    if profile is not None and profile.department_id:
        initial["department"] = profile.department
    if request.method != "POST":
        last_need = (
            MaterialNeed.objects.filter(created_by=request.user)
            .order_by("-created_at")
            .first()
        )
        if last_need is not None:
            if last_need.area:
                initial.setdefault("area", last_need.area)
            if last_need.purpose:
                initial.setdefault("purpose", last_need.purpose)
            if last_need.specification:
                initial.setdefault("specification", last_need.specification)
        initial.setdefault("needed_by", timezone.localdate() + timedelta(days=7))

    form = MaterialNeedForm(request.POST if request.method == "POST" else None, initial=initial)

    if request.method == "POST" and form.is_valid():
        try:
            obj = services.create_material_need(
                request.user,
                department=form.cleaned_data["department"],
                item_type=form.cleaned_data["item_type"],
                material=form.cleaned_data.get("material"),
                quantity=form.cleaned_data["quantity"],
                area=form.cleaned_data["area"],
                description=form.cleaned_data.get("description", ""),
                specification=form.cleaned_data["specification"],
                unit=form.cleaned_data.get("unit", ""),
                needed_by=form.cleaned_data["needed_by"],
                purpose=form.cleaned_data["purpose"],
            )
        except services.WorkflowError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, "Material need submitted.")
            return redirect("need_detail", module="needs", reference=obj.reference)

    return _render_form(
        request,
        permitted_module,
        nav_modules,
        form,
        extra_ctx={"crumb_current": "New material need"},
    )


@login_required
@require_http_methods(["GET", "POST"])
def pr_corrected_copy(request, reference):
    purchase_request = _get_scoped_or_404(request.user, "requests", reference)
    if purchase_request.status != PurchaseRequest.Status.RETURNED:
        raise Http404
    source_need = purchase_request.material_need
    if (
        not has_capability(request.user, "create_need")
        or source_need.created_by_id != request.user.id
    ):
        return render_access_denied(request)

    permitted_module, nav_modules = _base(request, "needs")
    if permitted_module is None:
        return render_access_denied(request)

    material = None
    if source_need.item_type == MaterialNeed.ItemType.STANDARD:
        candidate = source_need.material
        if (
            candidate is not None
            and not candidate.is_non_standard
            and Material.objects.filter(
                pk=candidate.pk, is_non_standard=False
            ).exists()
        ):
            material = candidate

    initial = {
        "item_type": source_need.item_type,
        "material": material,
        "department": source_need.department,
        "area": source_need.area,
        "description": source_need.description,
        "unit": source_need.unit or source_need.material.unit,
        "specification": source_need.specification,
        "quantity": source_need.quantity,
        "needed_by": source_need.needed_by,
        "purpose": source_need.purpose,
    }
    form = MaterialNeedForm(
        request.POST if request.method == "POST" else None,
        initial=initial,
    )

    if request.method == "POST" and form.is_valid():
        try:
            new_need = services.create_material_need(
                request.user,
                department=form.cleaned_data["department"],
                item_type=form.cleaned_data["item_type"],
                material=form.cleaned_data.get("material"),
                quantity=form.cleaned_data["quantity"],
                area=form.cleaned_data["area"],
                description=form.cleaned_data.get("description", ""),
                specification=form.cleaned_data["specification"],
                unit=form.cleaned_data.get("unit", ""),
                needed_by=form.cleaned_data["needed_by"],
                purpose=form.cleaned_data["purpose"],
                source_reference=purchase_request.reference,
            )
        except services.WorkflowError as error:
            form.add_error(None, str(error))
        else:
            messages.success(
                request,
                "Corrected Material Need submitted. The returned request and "
                "original need were not changed.",
            )
            return redirect(
                "need_detail", module="needs", reference=new_need.reference
            )

    return _render_form(
        request,
        permitted_module,
        nav_modules,
        form,
        extra_ctx={
            "cancel_url": reverse(
                "need_detail", args=["requests", purchase_request.reference]
            ),
            "crumb_parent": permitted_module["label"],
            "crumb_current": "Create corrected copy",
            "form_notice": (
                "This creates a new Material Need. The returned PR and original "
                "Material Need stay unchanged. PR Creator must reference the "
                "returned PR in the replacement PR notes. Source returned PR: "
                f"{purchase_request.reference}."
            ),
        },
    )


def _create_pr(request, permitted_module, nav_modules):
    initial = {}
    need_ref = request.GET.get("need")
    if need_ref:
        need = MaterialNeed.objects.filter(
            reference=need_ref, status=MaterialNeed.Status.OPEN
        ).first()
        if need:
            initial["material_need"] = need
    form = PurchaseRequestForm(request.POST if request.method == "POST" else None, initial=initial)
    if request.method == "POST" and form.is_valid():
        try:
            obj = services.create_purchase_request(
                request.user,
                material_need=form.cleaned_data["material_need"],
                sap_pr_number=form.cleaned_data["sap_pr_number"],
                notes=form.cleaned_data["decision_notes"],
            )
        except services.WorkflowError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, "Purchase request prepared.")
            return redirect("need_detail", module="requests", reference=obj.reference)
    return _render_form(request, permitted_module, nav_modules, form)


def _create_quotation(request, permitted_module, nav_modules):
    initial = {}
    pr_ref = request.GET.get("pr")
    if pr_ref:
        purchase_request = PurchaseRequest.objects.filter(
            reference=pr_ref, status=PurchaseRequest.Status.APPROVED
        ).first()
        if purchase_request:
            initial["purchase_request"] = purchase_request
    form = QuotationForm(request.POST if request.method == "POST" else None, initial=initial)
    if request.method == "POST" and form.is_valid():
        try:
            obj = services.create_quotation(
                request.user,
                purchase_request=form.cleaned_data["purchase_request"],
                supplier=form.cleaned_data["supplier"],
                unit_price=form.cleaned_data["unit_price"],
                total_amount=form.cleaned_data["total_amount"],
                currency=form.cleaned_data["currency"],
                valid_until=form.cleaned_data["valid_until"],
                lead_time_days=form.cleaned_data["lead_time_days"],
                payment_terms=form.cleaned_data["payment_terms"],
                warranty=form.cleaned_data["warranty"],
                score=form.cleaned_data["score"],
                notes=form.cleaned_data["notes"],
            )
        except services.WorkflowError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, "Quotation recorded.")
            return redirect("need_detail", module="quotations", reference=obj.reference)
    return _render_form(request, permitted_module, nav_modules, form)


def _create_po(request, permitted_module, nav_modules):
    initial = {}
    pr_ref = request.GET.get("pr")
    if pr_ref:
        purchase_request = PurchaseRequest.objects.filter(
            reference=pr_ref, status=PurchaseRequest.Status.APPROVED
        ).first()
        if purchase_request:
            initial["purchase_request"] = purchase_request
    form = PurchaseOrderForm(request.POST if request.method == "POST" else None, initial=initial)
    if request.method == "POST" and form.is_valid():
        try:
            obj = services.create_purchase_order(
                request.user,
                purchase_request=form.cleaned_data["purchase_request"],
                quotation=form.cleaned_data["quotation"],
                sap_po_number=form.cleaned_data["sap_po_number"],
                total_amount=form.cleaned_data["total_amount"],
                amount_override_reason=form.cleaned_data["amount_override_reason"],
            )
        except services.WorkflowError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, "Purchase order started and sent for first review.")
            return redirect("need_detail", module="orders", reference=obj.reference)
    return _render_form(request, permitted_module, nav_modules, form)


def _create_delivery(request, permitted_module, nav_modules):
    initial = {}
    po_ref = request.GET.get("po")
    if po_ref:
        purchase_order = PurchaseOrder.objects.filter(
            reference=po_ref,
            status__in=[
                PurchaseOrder.Status.APPROVED,
                PurchaseOrder.Status.PARTIALLY_DELIVERED,
            ],
        ).first()
        if purchase_order:
            initial["purchase_order"] = purchase_order
    form = DeliveryForm(request.POST if request.method == "POST" else None, initial=initial)
    if request.method == "POST" and form.is_valid():
        try:
            obj = services.record_delivery(
                request.user,
                purchase_order=form.cleaned_data["purchase_order"],
                quantity_received=form.cleaned_data["quantity_received"],
                delivery_date=form.cleaned_data["delivery_date"],
                gr_reference=form.cleaned_data["sap_gr_number"],
                remarks=form.cleaned_data["remarks"],
            )
        except services.WorkflowError as error:
            form.add_error(None, str(error))
        else:
            messages.success(
                request,
                "Delivery recorded and awaiting inspection. Stock is not posted yet.",
            )
            return redirect("need_detail", module="deliveries", reference=obj.reference)
    return _render_form(request, permitted_module, nav_modules, form)


def _create_stock_adjustment(request, permitted_module, nav_modules):
    form = StockAdjustmentRequestForm(
        request.POST if request.method == "POST" else None
    )
    if request.method == "POST" and form.is_valid():
        try:
            adjustment = services.request_stock_adjustment(
                request.user,
                material=form.cleaned_data["material"],
                delta=form.cleaned_data["delta"],
                reason_code=form.cleaned_data["reason_code"],
                note=form.cleaned_data["note"],
                batch=form.cleaned_data["batch"],
            )
        except services.WorkflowError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, "Stock adjustment submitted.")
            return redirect("stock_adjustment_detail", pk=adjustment.pk)
    return _render_form(request, permitted_module, nav_modules, form)


def _create_issue(request, permitted_module, nav_modules):
    form = IssueSlipForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            obj = services.record_issue(
                request.user,
                material=form.cleaned_data["material"],
                quantity=form.cleaned_data["quantity_issued"],
                department=form.cleaned_data["department"],
                material_need=form.cleaned_data["material_need"],
            )
        except services.WorkflowError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, "Issue slip recorded.")
            return redirect("need_detail", module="issues", reference=obj.reference)
    return _render_form(request, permitted_module, nav_modules, form)


def _create_invoice(request, permitted_module, nav_modules):
    initial = {}
    po_ref = request.GET.get("po")
    if po_ref:
        purchase_order = PurchaseOrder.objects.filter(
            reference=po_ref,
            status__in=[
                PurchaseOrder.Status.APPROVED,
                PurchaseOrder.Status.PARTIALLY_DELIVERED,
                PurchaseOrder.Status.DELIVERED,
            ],
        ).first()
        if purchase_order:
            initial["purchase_order"] = purchase_order
    form = InvoiceForm(request.POST if request.method == "POST" else None, initial=initial)
    if request.method == "POST" and form.is_valid():
        try:
            obj = services.log_invoice(
                request.user,
                purchase_order=form.cleaned_data["purchase_order"],
                delivery=form.cleaned_data["delivery"],
                invoice_number=form.cleaned_data["invoice_number"],
                amount=form.cleaned_data["amount"],
                remarks=form.cleaned_data["remarks"],
                invoice_date=form.cleaned_data["invoice_date"],
                quantity_invoiced=form.cleaned_data["quantity_invoiced"],
                currency=form.cleaned_data["currency"],
            )
        except services.WorkflowError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, "Invoice logged.")
            return redirect("need_detail", module="invoices", reference=obj.reference)
    return _render_form(request, permitted_module, nav_modules, form)


# ---------------------------------------------------------------------------
# State-changing action endpoints (POST only)
# ---------------------------------------------------------------------------

@login_required
@require_POST
def request_decide(request, reference):
    if not has_capability(request.user, "record_pr_decision"):
        return render_access_denied(request)
    obj = _get_scoped_or_404(request.user, "requests", reference)
    form = ODMDecisionForm(request.POST)
    if not form.is_valid():
        messages.error(request, _form_error_message(form))
        return redirect("need_detail", module="requests", reference=reference)
    try:
        services.decide_purchase_request(
            request.user,
            purchase_request=obj,
            decision=form.cleaned_data["decision"],
            notes=form.cleaned_data["decision_notes"],
        )
    except services.WorkflowError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "ODM decision recorded.")
    return redirect("need_detail", module="requests", reference=reference)


@login_required
@require_POST
def order_review(request, reference):
    if not has_capability(request.user, "review_po"):
        return render_access_denied(request)
    obj = _get_scoped_or_404(request.user, "orders", reference)
    form = POReviewForm(request.POST)
    if not form.is_valid():
        messages.error(request, _form_error_message(form))
        return redirect("need_detail", module="orders", reference=reference)
    try:
        services.review_purchase_order(
            request.user,
            purchase_order=obj,
            decision=form.cleaned_data["decision"],
            notes=form.cleaned_data["notes"],
        )
    except services.WorkflowError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "First-stage review recorded.")
    return redirect("need_detail", module="orders", reference=reference)


@login_required
@require_POST
def order_approve(request, reference):
    if not has_capability(request.user, "approve_po"):
        return render_access_denied(request)
    obj = _get_scoped_or_404(request.user, "orders", reference)
    form = POApprovalForm(request.POST)
    if not form.is_valid():
        messages.error(request, _form_error_message(form))
        return redirect("need_detail", module="orders", reference=reference)
    try:
        services.approve_purchase_order(
            request.user,
            purchase_order=obj,
            decision=form.cleaned_data["decision"],
            notes=form.cleaned_data["notes"],
        )
    except services.WorkflowError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Final approval decision recorded.")
    return redirect("need_detail", module="orders", reference=reference)


@login_required
@require_POST
def order_resubmit(request, reference):
    if not has_capability(request.user, "record_po_reference"):
        return render_access_denied(request)
    obj = _get_scoped_or_404(request.user, "orders", reference)
    try:
        services.resubmit_purchase_order(request.user, purchase_order=obj)
    except services.WorkflowError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Order resubmitted for first review.")
    return redirect("need_detail", module="orders", reference=reference)


@login_required
@require_POST
def quotation_select(request, reference):
    if not has_capability(request.user, "manage_quotations"):
        return render_access_denied(request)
    obj = _get_scoped_or_404(request.user, "quotations", reference)
    form = QuotationSelectionForm(request.POST)
    if not form.is_valid():
        messages.error(request, _form_error_message(form))
        return redirect("need_detail", module="quotations", reference=reference)
    try:
        services.select_quotation(
            request.user,
            quotation=obj,
            notes=form.cleaned_data["notes"],
        )
    except services.WorkflowError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Quotation selection recorded.")
    return redirect("need_detail", module="quotations", reference=reference)


@login_required
@require_POST
def issue_acknowledge(request, reference):
    if not (
        has_capability(request.user, "acknowledge_issue")
        or has_capability(request.user, "manage_stock")
        or has_capability(request.user, "resolve_issue_dispute")
    ):
        return render_access_denied(request)
    obj = _get_scoped_or_404(request.user, "issues", reference)
    form = AcknowledgeIssueForm(request.POST)
    if not form.is_valid():
        messages.error(request, _form_error_message(form))
        return redirect("need_detail", module="issues", reference=reference)
    try:
        services.acknowledge_issue(
            request.user,
            issue=obj,
            decision=form.cleaned_data["decision"],
            remark=form.cleaned_data["remark"],
            quantity_disputed=form.cleaned_data.get("quantity_disputed"),
        )
    except services.WorkflowError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Acknowledgement recorded.")
    return redirect("need_detail", module="issues", reference=reference)


@login_required
@require_POST
def invoice_handoff(request, reference):
    if not has_capability(request.user, "record_handoff"):
        return render_access_denied(request)
    obj = _get_scoped_or_404(request.user, "invoices", reference)
    if not obj.purchase_order.deliveries.filter(
        status__in=[
            Delivery.Status.ACCEPTED,
            Delivery.Status.PARTIALLY_ACCEPTED,
            Delivery.Status.RETURNED,
        ]
    ).exists():
        messages.warning(
            request,
            "No accepted delivery is recorded. Accounting matching will fail until goods are received.",
        )
    try:
        services.handoff_invoice(request.user, invoice=obj)
    except services.WorkflowError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Invoice handed off to Accounting.")
    return redirect("need_detail", module="invoices", reference=reference)


@login_required
@require_POST
def invoice_review(request, reference):
    if not has_capability(request.user, "review_invoice"):
        return render_access_denied(request)
    obj = _get_scoped_or_404(request.user, "invoices", reference)
    form = AccountingReviewForm(request.POST)
    if not form.is_valid():
        messages.error(request, _form_error_message(form))
        return redirect("need_detail", module="invoices", reference=reference)
    try:
        services.review_invoice(
            request.user,
            invoice=obj,
            outcome=form.cleaned_data["outcome"],
            remarks=form.cleaned_data["remarks"],
            override_match=form.cleaned_data["override_match"],
            override_reason=form.cleaned_data["override_reason"],
        )
    except services.WorkflowError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Accounting review recorded.")
    return redirect("need_detail", module="invoices", reference=reference)
