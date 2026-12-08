"""Navigation/template flags derived from the central access policy."""

from common import access


def nav_access(request):
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {}
    roles = access.user_roles(user)
    is_procurement_workspace = access.has_role(
        user, access.ROLE_PROCUREMENT
    ) and not access.has_any_capability(
        user,
        access.CAP_APPROVE_REQUISITION,
        access.CAP_REVIEW_PO,
        access.CAP_APPROVE_PO,
        access.CAP_MANAGE_USERS,
        access.CAP_RECORD_DELIVERY,
        access.CAP_INSPECT_DELIVERY,
        access.CAP_REQUEST_ISSUE,
    )
    return {
        "nav_roles": roles,
        "is_procurement_workspace": is_procurement_workspace,
        "is_system_administrator": access.has_role(
            user, access.ROLE_ADMIN
        ),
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
