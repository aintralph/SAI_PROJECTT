"""Single source of truth for application role capabilities.

Django groups remain the canonical role assignment. This module maps those
roles to capabilities and exposes the small, composable predicates used by
navigation, views, services, dashboards, and templates.

Security rules:
* ``is_staff`` / ``is_superuser`` never grant workflow capabilities. They only
  further restrict administration after a primary role has been established.
* Services must call these helpers too; hiding a button is not authorization.
"""

from __future__ import annotations

from decimal import Decimal

from django.conf import settings
from django.db.models import Q

from common.permissions import (
    ROLE_ADMIN,
    ROLE_FINANCE,
    ROLE_INVOICE_INTAKE,
    ROLE_ODM,
    ROLE_PROCUREMENT,
    ROLE_REQUESTOR,
    ROLE_SITE_LEAD,
    ROLE_STOCKROOM,
    ROLE_STOCKROOM_LEAD,
    ROLE_STRATEGIC_LEAD,
)

# ---------------------------------------------------------------------------
# Capabilities
# ---------------------------------------------------------------------------

CAP_MANAGE_USERS = "manage_users"
CAP_VIEW_AUDIT = "view_audit"
CAP_VIEW_OPERATIONS = "view_operations"

CAP_CREATE_REQUISITION = "create_requisition"
CAP_MANAGE_OWN_REQUISITION = "manage_own_requisition"
CAP_VIEW_OWN_REQUISITIONS = "view_own_requisitions"
CAP_VIEW_ALL_REQUISITIONS = "view_all_requisitions"
CAP_APPROVE_REQUISITION = "approve_requisition"

CAP_VIEW_SOURCING = "view_sourcing"
CAP_MANAGE_SOURCING = "manage_sourcing"
CAP_VIEW_PURCHASING = "view_purchasing"
CAP_MANAGE_PO = "manage_po"
CAP_REVIEW_PO = "review_po"
CAP_APPROVE_PO = "approve_po"

CAP_VIEW_RECEIVING = "view_receiving"
CAP_RECORD_DELIVERY = "record_delivery"
CAP_INSPECT_DELIVERY = "inspect_delivery"
CAP_ACKNOWLEDGE_DELIVERY = "acknowledge_delivery"
CAP_VIEW_RECEIPT_REFERENCE = "view_receipt_reference"

CAP_VIEW_INVENTORY = "view_inventory"
CAP_MANAGE_INVENTORY = "manage_inventory"
CAP_POST_STOCK = "post_stock"
CAP_REQUEST_ISSUE = "request_issue"
CAP_RECORD_ISSUE = "record_issue"
CAP_ACKNOWLEDGE_ISSUE = "acknowledge_issue"
CAP_RESOLVE_ISSUE = "resolve_issue_dispute"
CAP_REQUEST_ADJUSTMENT = "request_stock_adjustment"
CAP_APPROVE_ADJUSTMENT = "approve_stock_adjustment"
CAP_REQUEST_REPLENISHMENT = "request_replenishment"
CAP_APPROVE_REPLENISHMENT = "approve_replenishment"

CAP_VIEW_INVOICING = "view_invoicing"
CAP_MANAGE_INVOICE_INTAKE = "manage_invoice_intake"
CAP_REVIEW_FINANCE = "review_finance"
CAP_APPROVE_PAYMENT = "approve_payment"
CAP_RECORD_PAYMENT = "record_payment"
CAP_VIEW_PO_REFERENCE = "view_po_reference"


ROLE_CAPABILITIES = {
    ROLE_ADMIN: frozenset(
        {
            CAP_MANAGE_USERS,
            CAP_VIEW_AUDIT,
            # Read-only operational visibility. No approval or posting caps.
            CAP_VIEW_OPERATIONS,
            CAP_VIEW_PO_REFERENCE,
            CAP_VIEW_RECEIPT_REFERENCE,
        }
    ),
    ROLE_REQUESTOR: frozenset(
        {
            CAP_CREATE_REQUISITION,
            CAP_MANAGE_OWN_REQUISITION,
            CAP_VIEW_OWN_REQUISITIONS,
            CAP_VIEW_INVENTORY,
            CAP_REQUEST_ISSUE,
            CAP_ACKNOWLEDGE_ISSUE,
        }
    ),
    ROLE_ODM: frozenset(
        {
            CAP_VIEW_ALL_REQUISITIONS,
            CAP_APPROVE_REQUISITION,
        }
    ),
    ROLE_PROCUREMENT: frozenset(
        {
            CAP_VIEW_ALL_REQUISITIONS,
            CAP_VIEW_SOURCING,
            CAP_MANAGE_SOURCING,
            CAP_VIEW_PURCHASING,
            CAP_MANAGE_PO,
            CAP_VIEW_RECEIVING,
            CAP_VIEW_INVENTORY,
        }
    ),
    ROLE_SITE_LEAD: frozenset(
        {
            CAP_VIEW_ALL_REQUISITIONS,
            CAP_VIEW_SOURCING,
            CAP_VIEW_PURCHASING,
            CAP_REVIEW_PO,
            CAP_VIEW_RECEIVING,
        }
    ),
    ROLE_STRATEGIC_LEAD: frozenset(
        {
            CAP_VIEW_ALL_REQUISITIONS,
            CAP_VIEW_SOURCING,
            CAP_VIEW_PURCHASING,
            CAP_APPROVE_PO,
            CAP_VIEW_RECEIVING,
        }
    ),
    ROLE_STOCKROOM: frozenset(
        {
            CAP_VIEW_RECEIVING,
            CAP_RECORD_DELIVERY,
            CAP_INSPECT_DELIVERY,
            CAP_VIEW_INVENTORY,
            CAP_MANAGE_INVENTORY,
            CAP_POST_STOCK,
            CAP_RECORD_ISSUE,
            CAP_REQUEST_ADJUSTMENT,
            CAP_REQUEST_REPLENISHMENT,
        }
    ),
    ROLE_STOCKROOM_LEAD: frozenset(
        {CAP_VIEW_INVENTORY, CAP_RESOLVE_ISSUE, CAP_VIEW_OWN_REQUISITIONS}
    ),
    ROLE_INVOICE_INTAKE: frozenset(
        {
            CAP_VIEW_INVOICING,
            CAP_MANAGE_INVOICE_INTAKE,
            CAP_VIEW_PO_REFERENCE,
            CAP_VIEW_RECEIPT_REFERENCE,
        }
    ),
    ROLE_FINANCE: frozenset(
        {
            CAP_VIEW_INVOICING,
            CAP_REVIEW_FINANCE,
            CAP_VIEW_PO_REFERENCE,
            CAP_VIEW_RECEIPT_REFERENCE,
        }
    ),
}

ALL_ROLE_CODES = frozenset(ROLE_CAPABILITIES)


def primary_role(user):
    """Resolve exactly one known role in an active tenant. Ignore unrelated groups."""
    if not getattr(user, "is_authenticated", False) or not user.is_active:
        return None
    if hasattr(user, "_sai_request_role"):
        return user._sai_request_role
    profile = getattr(user, "profile", None)
    if not profile or not profile.tenant.is_active:
        return None
    roles = list(
        user.groups.filter(name__in=ALL_ROLE_CODES).values_list("name", flat=True)[:2]
    )
    return roles[0] if len(roles) == 1 else None


def user_capabilities(user) -> frozenset[str]:
    role = primary_role(user)
    caps = ROLE_CAPABILITIES.get(role, frozenset())
    if (
        role == ROLE_REQUESTOR
        and user.profile.tenant.code in settings.SAI_DELIVERY_ACK_TENANTS
    ):
        return caps | {CAP_ACKNOWLEDGE_DELIVERY}
    if role in {ROLE_STOCKROOM, ROLE_STOCKROOM_LEAD}:
        # Legacy approval workflows require confirmed tenant policy.
        confirmed = user.profile.tenant.code in settings.SAI_STOCKROOM_APPROVAL_TENANTS
        if role == ROLE_STOCKROOM and not confirmed:
            return caps - {CAP_REQUEST_ADJUSTMENT, CAP_REQUEST_REPLENISHMENT}
        if role == ROLE_STOCKROOM_LEAD and confirmed:
            return caps | {
                CAP_APPROVE_ADJUSTMENT,
                CAP_APPROVE_REPLENISHMENT,
                CAP_RESOLVE_ISSUE,
                CAP_POST_STOCK,
                CAP_VIEW_OWN_REQUISITIONS,
            }
    if role == ROLE_FINANCE:
        authorized = settings.SAI_PAYMENT_OFFICERS.get(user.profile.tenant.code, ())
        if user.pk in authorized:
            return caps | {CAP_APPROVE_PAYMENT, CAP_RECORD_PAYMENT}
    return caps


def has_capability(user, capability) -> bool:
    return capability in user_capabilities(user)


def has_any_capability(user, *capabilities) -> bool:
    granted = user_capabilities(user)
    return any(capability in granted for capability in capabilities)


def is_admin_user(user) -> bool:
    return primary_role(user) == ROLE_ADMIN and user.is_staff


def has_role(user, role) -> bool:
    return primary_role(user) == role


# ---------------------------------------------------------------------------
# Requisitions
# ---------------------------------------------------------------------------


def can_create_requisition(user) -> bool:
    return has_capability(user, CAP_CREATE_REQUISITION)


def _is_requisition_owner(user, requisition) -> bool:
    if requisition is None or not getattr(user, "is_authenticated", False):
        return False
    return requisition.requester_id == user.id


def can_view_requisition(user, requisition) -> bool:
    if requisition is None:
        return False
    caps = user_capabilities(user)
    if CAP_VIEW_ALL_REQUISITIONS in caps or CAP_VIEW_OPERATIONS in caps:
        return True
    if not (CAP_VIEW_OWN_REQUISITIONS in caps or CAP_MANAGE_OWN_REQUISITION in caps):
        return False
    return _is_requisition_owner(user, requisition)


def can_view_requisition_list(user) -> bool:
    return has_any_capability(
        user,
        CAP_VIEW_ALL_REQUISITIONS,
        CAP_VIEW_OWN_REQUISITIONS,
        CAP_CREATE_REQUISITION,
        CAP_VIEW_OPERATIONS,
    )


def can_manage_requisition(user, requisition) -> bool:
    """Edit/submit rights. Only the requester may change a PR."""

    if requisition is None or not _is_requisition_owner(user, requisition):
        return False
    if not has_any_capability(user, CAP_MANAGE_OWN_REQUISITION, CAP_CREATE_REQUISITION):
        return False
    return requisition.status in {
        requisition.Status.DRAFT,
        requisition.Status.RETURNED,
    }


def can_submit_requisition(user, requisition) -> bool:
    return can_manage_requisition(user, requisition)


def can_cancel_requisition(user, requisition) -> bool:
    if requisition is None or not _is_requisition_owner(user, requisition):
        return False
    if not has_any_capability(user, CAP_MANAGE_OWN_REQUISITION, CAP_CREATE_REQUISITION):
        return False
    return requisition.status not in {
        requisition.Status.APPROVED,
        requisition.Status.CANCELLED,
    }


def can_approve_requisition(user) -> bool:
    return has_capability(user, CAP_APPROVE_REQUISITION)


def can_view_sourcing(user) -> bool:
    return has_any_capability(
        user,
        CAP_VIEW_SOURCING,
        CAP_MANAGE_SOURCING,
        CAP_VIEW_OPERATIONS,
    )


def can_manage_sourcing(user) -> bool:
    return has_capability(user, CAP_MANAGE_SOURCING)


def can_view_purchasing(user) -> bool:
    return has_any_capability(
        user,
        CAP_VIEW_PURCHASING,
        CAP_MANAGE_PO,
        CAP_REVIEW_PO,
        CAP_APPROVE_PO,
        CAP_VIEW_OPERATIONS,
    )


def can_view_purchase_order(user, purchase_order) -> bool:
    if purchase_order is None:
        return False
    if can_view_purchasing(user):
        return True
    return (
        purchase_order.status in purchase_order.APPROVED_STATUSES
        and has_any_capability(
            user,
            CAP_VIEW_PO_REFERENCE,
            CAP_VIEW_RECEIPT_REFERENCE,
            CAP_VIEW_RECEIVING,
        )
    )


def can_manage_po(user) -> bool:
    return has_capability(user, CAP_MANAGE_PO)


def strategic_po_limits(user):
    if not has_capability(user, CAP_APPROVE_PO):
        return {}
    return {
        currency: Decimal(str(limit))
        for currency, limit in settings.SAI_STRATEGIC_PO_LIMITS.get(
            user.profile.tenant.code, {}
        ).items()
    }


def po_approval_queue(user, queryset):
    status = queryset.model.Status
    if has_capability(user, CAP_REVIEW_PO):
        return queryset.filter(status=status.PENDING_SITE_LEAD)
    limits = strategic_po_limits(user)
    if not limits:
        return queryset.none()
    authority = Q()
    for currency, limit in limits.items():
        authority |= Q(currency=currency, total__lte=limit)
    return queryset.filter(authority, status=status.PENDING_STRATEGIC_LEAD)


def can_approve_po(user, purchase_order) -> bool:
    """Return True only for the role assigned to the PO's current step."""

    if purchase_order is None or not primary_role(user):
        return False
    if purchase_order.tenant_id != user.profile.tenant_id:
        return False
    if purchase_order.status == purchase_order.Status.PENDING_SITE_LEAD:
        return has_capability(user, CAP_REVIEW_PO)
    if purchase_order.status == purchase_order.Status.PENDING_STRATEGIC_LEAD:
        limit = strategic_po_limits(user).get(purchase_order.currency)
        return limit is not None and purchase_order.total <= limit
    return False


# ---------------------------------------------------------------------------
# Receiving / end-user acceptance
# ---------------------------------------------------------------------------


def can_view_receiving(user) -> bool:
    return has_any_capability(
        user,
        CAP_VIEW_RECEIVING,
        CAP_RECORD_DELIVERY,
        CAP_INSPECT_DELIVERY,
        CAP_VIEW_OPERATIONS,
    )


def can_record_delivery(user) -> bool:
    return has_capability(user, CAP_RECORD_DELIVERY)


def can_inspect_delivery(user) -> bool:
    return has_capability(user, CAP_INSPECT_DELIVERY)


def _delivery_requisition(delivery):
    if delivery is None:
        return None
    po = getattr(delivery, "purchase_order", None)
    return getattr(po, "requisition", None) if po is not None else None


def can_view_delivery(user, delivery) -> bool:
    if delivery is None:
        return False
    if can_view_receiving(user):
        return True
    if has_capability(user, CAP_VIEW_RECEIPT_REFERENCE):
        return delivery.status in delivery.ACCEPTED_STATUSES
    if has_capability(user, CAP_ACKNOWLEDGE_DELIVERY):
        return _is_requisition_owner(user, _delivery_requisition(delivery))
    return False


def can_acknowledge_delivery(user, delivery) -> bool:
    if delivery is None or not has_capability(user, CAP_ACKNOWLEDGE_DELIVERY):
        return False
    return _is_requisition_owner(user, _delivery_requisition(delivery))


def can_view_own_deliveries(user) -> bool:
    return has_capability(user, CAP_ACKNOWLEDGE_DELIVERY)


# ---------------------------------------------------------------------------
# Inventory / issues / replenishment / adjustments
# ---------------------------------------------------------------------------


def can_view_inventory(user) -> bool:
    return has_any_capability(
        user,
        CAP_VIEW_INVENTORY,
        CAP_MANAGE_INVENTORY,
        CAP_REQUEST_ISSUE,
        CAP_RECORD_ISSUE,
        CAP_RESOLVE_ISSUE,
        CAP_APPROVE_ADJUSTMENT,
        CAP_APPROVE_REPLENISHMENT,
        CAP_VIEW_OPERATIONS,
    )


def can_manage_inventory(user) -> bool:
    return has_any_capability(
        user,
        CAP_MANAGE_INVENTORY,
        CAP_RECORD_ISSUE,
        CAP_APPROVE_ADJUSTMENT,
        CAP_APPROVE_REPLENISHMENT,
    )


def can_post_stock(user) -> bool:
    return has_capability(user, CAP_POST_STOCK)


def can_request_issue(user) -> bool:
    return has_capability(user, CAP_REQUEST_ISSUE)


def can_record_issue(user) -> bool:
    return has_capability(user, CAP_RECORD_ISSUE)


def can_acknowledge_issue(user) -> bool:
    return has_capability(user, CAP_ACKNOWLEDGE_ISSUE)


def can_resolve_issue_dispute(user) -> bool:
    return has_capability(user, CAP_RESOLVE_ISSUE)


def can_request_replenishment(user) -> bool:
    return has_capability(user, CAP_REQUEST_REPLENISHMENT)


def can_approve_replenishment(user) -> bool:
    return has_capability(user, CAP_APPROVE_REPLENISHMENT)


def can_request_adjustment(user) -> bool:
    return has_capability(user, CAP_REQUEST_ADJUSTMENT)


def can_approve_adjustment(user) -> bool:
    return has_capability(user, CAP_APPROVE_ADJUSTMENT)


def can_view_issue_request(user, issue_request) -> bool:
    if issue_request is None:
        return False
    caps = user_capabilities(user)
    if (
        CAP_VIEW_OPERATIONS in caps
        or CAP_RECORD_ISSUE in caps
        or CAP_APPROVE_ADJUSTMENT in caps
    ):
        return True
    if CAP_RESOLVE_ISSUE in caps:
        return issue_request.status in {
            issue_request.Status.DISPUTED,
            issue_request.Status.RESOLVED,
        }
    return CAP_REQUEST_ISSUE in caps and issue_request.requester_id == getattr(
        user, "id", None
    )


def can_view_replenishment(user, request) -> bool:
    if request is None:
        return False
    caps = user_capabilities(user)
    if CAP_APPROVE_REPLENISHMENT in caps or CAP_VIEW_OPERATIONS in caps:
        return True
    return CAP_REQUEST_REPLENISHMENT in caps and request.requested_by_id == getattr(
        user, "id", None
    )


def can_view_stock_adjustment(user, adjustment) -> bool:
    if adjustment is None:
        return False
    caps = user_capabilities(user)
    if (
        CAP_APPROVE_ADJUSTMENT in caps
        or CAP_VIEW_OPERATIONS in caps
        or CAP_POST_STOCK in caps
    ):
        return True
    return False


# ---------------------------------------------------------------------------
# Invoicing / finance
# ---------------------------------------------------------------------------


def can_view_invoicing(user) -> bool:
    return has_any_capability(
        user,
        CAP_VIEW_INVOICING,
        CAP_MANAGE_INVOICE_INTAKE,
        CAP_REVIEW_FINANCE,
        CAP_APPROVE_PAYMENT,
        CAP_RECORD_PAYMENT,
        CAP_VIEW_OPERATIONS,
    )


def can_manage_invoice(user) -> bool:
    return has_capability(user, CAP_MANAGE_INVOICE_INTAKE)


def can_review_finance(user) -> bool:
    return has_any_capability(
        user, CAP_REVIEW_FINANCE, CAP_APPROVE_PAYMENT, CAP_RECORD_PAYMENT
    )


def can_approve_payment(user) -> bool:
    return has_capability(user, CAP_APPROVE_PAYMENT)


def can_record_payment(user) -> bool:
    return has_capability(user, CAP_RECORD_PAYMENT)


def can_view_invoice(user, invoice) -> bool:
    if invoice is None:
        return False
    return has_any_capability(
        user,
        CAP_MANAGE_INVOICE_INTAKE,
        CAP_REVIEW_FINANCE,
        CAP_APPROVE_PAYMENT,
        CAP_RECORD_PAYMENT,
        CAP_VIEW_OPERATIONS,
    )


def can_view_audit(user) -> bool:
    return has_capability(user, CAP_VIEW_AUDIT)
