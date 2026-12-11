"""Small permission helpers used by views and service guards."""

from functools import wraps

from django.core.exceptions import PermissionDenied


ROLE_ADMIN = "system-administrator"
ROLE_REQUESTOR = "requestor"
ROLE_ODM = "procurement-odm"
ROLE_SITE_LEAD = "procurement-site-lead"
ROLE_STRATEGIC_LEAD = "procurement-strategic-lead"
ROLE_PROCUREMENT = "procurement-specialist"
ROLE_STOCKROOM = "stockroom"
ROLE_STOCKROOM_LEAD = "stockroom-lead"
ROLE_INVOICE_INTAKE = "invoice-intake-coordinator"
ROLE_FINANCE = "finance"


def has_any_role(user, roles):
    from .access import primary_role

    return primary_role(user) in roles


def role_required(*roles):
    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if not has_any_role(request.user, roles):
                raise PermissionDenied
            return view(request, *args, **kwargs)

        return wrapper

    return decorator


def staff_required(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        from .access import is_admin_user

        if not is_admin_user(request.user):
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return wrapper
