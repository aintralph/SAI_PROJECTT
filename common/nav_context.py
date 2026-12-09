"""Navigation/template flags derived from the central access policy."""

from django.urls import reverse

from apps.integrations.supplier_demo import demo_enabled
from common import access
from common.roles import ROLE_DEFINITIONS


ROLE_TABS = {
    access.ROLE_ADMIN: ("Audit trail", "Administration"),
    access.ROLE_REQUESTOR: ("My requisitions", "Stock availability", "My stock issues"),
    access.ROLE_ODM: ("Requisitions",),
    access.ROLE_PROCUREMENT: ("Procurement",),
    access.ROLE_SITE_LEAD: ("PO endorsements",),
    access.ROLE_STRATEGIC_LEAD: ("PO approvals",),
    access.ROLE_STOCKROOM: ("Receiving", "Stock issues", "Inventory"),
    access.ROLE_STOCKROOM_LEAD: ("Stock balances", "Replenishment", "Stock issues"),
    access.ROLE_INVOICE_INTAKE: ("Invoice intake",),
    access.ROLE_FINANCE: ("Invoice review",),
}
ROLE_LABELS = dict(ROLE_DEFINITIONS)

# Route, glyph, accent, and additional routes in the same navigation section.
TAB_LINKS = {
    "Dashboard": ("dashboard:home", "dashboard", "blue", ("dashboard",)),
    "My tasks": ("workflow:tasks", "tasks", "amber", ("workflow",)),
    "Audit trail": ("audit:list", "audit", "cyan", ()),
    "History": ("audit:history", "audit", "blue", ()),
    "Administration": ("admin:index", "admin", "purple", ("admin",)),
    "My requisitions": ("requisitions:list", "request", "orange", ("requisitions",)),
    "Requisitions": ("requisitions:list", "request", "orange", ("requisitions",)),
    "My deliveries": ("receiving:my_deliveries", "deliveries", "cyan", ()),
    "Procurement": ("sourcing:home", "purchasing", "orange", ("sourcing", "purchasing")),
    "PO endorsements": ("purchasing:list", "purchasing", "green", ("purchasing",)),
    "PO approvals": ("purchasing:list", "approved", "green", ("purchasing",)),
    "Receiving": ("receiving:home", "receiving", "cyan", ("receiving",)),
    "Stock availability": ("inventory:home", "stock", "green", ()),
    "Inventory": ("inventory:home", "stock", "green", ()),
    "Stock balances": ("inventory:home", "stock", "green", ("inventory:minimum_stock",)),
    "My stock issues": ("inventory:issue_list", "issue", "orange", ("inventory:issue_create", "inventory:issue_detail")),
    "Stock issues": ("inventory:issue_list", "issue", "orange", ("inventory:issue_detail",)),
    "Replenishment": ("inventory:replenishment_list", "approved", "amber", ("inventory:stock_request",)),
    "Stock adjustments": ("inventory:adjustment_list", "approved", "amber", ()),
    "Invoice intake": ("invoicing:home", "invoice", "purple", ("invoicing",)),
    "Invoice review": ("invoicing:home", "invoice", "purple", ("invoicing",)),
}


def navigation(request, role):
    if not role:
        return []
    tabs = ROLE_TABS[role]
    has_tasks = role != access.ROLE_ADMIN
    if role == access.ROLE_ADMIN and not access.is_admin_user(request.user):
        tabs = ("Audit trail",)
    if role == access.ROLE_REQUESTOR and access.can_view_own_deliveries(request.user):
        tabs += ("My deliveries",)
    if role == access.ROLE_STOCKROOM_LEAD and access.can_approve_adjustment(request.user):
        tabs += ("Stock adjustments",)
    labels = ("Dashboard", "My tasks", *tabs) if has_tasks else ("Dashboard", *tabs)
    match = request.resolver_match
    links = []
    for label in (*labels, "History"):
        route, icon, tone, related = TAB_LINKS[label]
        active = match and (match.view_name == route or match.view_name in related or match.namespace in related)
        links.append({"label": label, "url": reverse(route), "icon": icon, "tone": tone, "active": active})
    return links


def nav_access(request):
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {}
    role = access.primary_role(user)
    return {
        "primary_role": role,
        "demo_workspace": bool(role and demo_enabled(user.profile.tenant)),
        "role_label": ROLE_LABELS.get(role, "Access unassigned"),
        "navigation": navigation(request, role),
        "is_procurement_workspace": role == access.ROLE_PROCUREMENT,
        "is_system_administrator": role == access.ROLE_ADMIN,
        "can_view_requisitions": access.can_view_requisition_list(user),
        "can_create_requisition": access.can_create_requisition(user),
        "can_view_sourcing": access.can_view_sourcing(user),
        "can_manage_sourcing": access.can_manage_sourcing(user),
        "can_procure": access.can_view_purchasing(user),
        "can_view_purchasing": access.can_view_purchasing(user),
        "can_view_receiving": access.can_view_receiving(user),
        "can_receive": access.can_view_receiving(user),
        "can_record_delivery": access.can_record_delivery(user),
        "can_inspect": access.can_inspect_delivery(user),
        "can_view_inventory": access.can_view_inventory(user),
        "can_manage_inventory": access.can_manage_inventory(user),
        "can_request_issue": access.can_request_issue(user),
        "can_record_issue": access.can_record_issue(user),
        "can_resolve_issue": access.can_resolve_issue_dispute(user),
        "can_request_adjustment": access.can_request_adjustment(user),
        "can_approve_adjustment": access.can_approve_adjustment(user),
        "can_request_replenishment": access.can_request_replenishment(user),
        "can_approve_replenishment": access.can_approve_replenishment(user),
        "can_view_own_deliveries": access.can_view_own_deliveries(user),
        "can_manage_invoice": access.can_manage_invoice(user),
        "can_review_finance": access.can_review_finance(user),
        "can_view_invoicing": access.can_view_invoicing(user),
        "can_view_audit": access.can_view_audit(user),
        "is_audit_staff": access.is_admin_user(user),
        "is_procurement_site_lead": access.has_role(
            user, access.ROLE_SITE_LEAD
        ),
        "is_procurement_strategic_lead": access.has_role(
            user, access.ROLE_STRATEGIC_LEAD
        ),
    }
