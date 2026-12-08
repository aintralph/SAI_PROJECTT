from common.permissions import (
    ROLE_ADMIN,
    ROLE_ODM,
    ROLE_PR_CREATOR,
    ROLE_PROCUREMENT,
    ROLE_REQUESTOR,
    ROLE_SITE_LEAD,
    ROLE_STOCKROOM,
    ROLE_STOCKROOM_LEAD,
    ROLE_STRATEGIC_LEAD,
)


def nav_access(request):
    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return {}
    cached = getattr(request.user, "_sai_role_names", None)
    if cached is None:
        cached = set(request.user.groups.values_list("name", flat=True))
        try:
            request.user._sai_role_names = cached
        except AttributeError:
            pass
    is_admin = request.user.is_staff or request.user.is_superuser
    procurement_roles = {
        ROLE_PROCUREMENT,
        ROLE_SITE_LEAD,
        ROLE_STRATEGIC_LEAD,
        ROLE_ADMIN,
    }
    requisition_view_roles = {
        ROLE_REQUESTOR,
        ROLE_PR_CREATOR,
        ROLE_ODM,
        ROLE_ADMIN,
    }
    requisition_create_roles = {
        ROLE_REQUESTOR,
        ROLE_PR_CREATOR,
        ROLE_ADMIN,
    }
    return {
        "can_view_requisitions": bool(cached & requisition_view_roles) or is_admin,
        "can_create_requisition": bool(cached & requisition_create_roles)
        or is_admin,
        "can_procure": bool(cached & procurement_roles) or is_admin,
        "can_receive": bool(
            cached
            & {
                ROLE_STOCKROOM,
                ROLE_STOCKROOM_LEAD,
                ROLE_PROCUREMENT,
                ROLE_SITE_LEAD,
                ROLE_STRATEGIC_LEAD,
                ROLE_ADMIN,
            }
        )
        or is_admin,
        "can_inspect": bool(
            cached
            & {
                ROLE_STOCKROOM_LEAD,
                ROLE_STOCKROOM,
                ROLE_PROCUREMENT,
                ROLE_SITE_LEAD,
                ROLE_STRATEGIC_LEAD,
                ROLE_ADMIN,
            }
        )
        or is_admin,
        "is_procurement_site_lead": ROLE_SITE_LEAD in cached,
        "is_procurement_strategic_lead": ROLE_STRATEGIC_LEAD in cached,
    }
