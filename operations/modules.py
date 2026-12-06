from django.urls import reverse

from accounts.roles import ROLE_ACCESS, ROLES

def _module(key, label, group):
    return {
        "key": key,
        "label": label,
        "group": group,
        "description": "Open the records for this module.",
        "url_name": "records",
        "access": {
            role_slug: access[key]
            for role_slug, access in ROLE_ACCESS.items()
            if key in access
        },
    }


MODULES = [
    _module("needs", "Material needs", "Requests"),
    _module("requests", "Purchase requests", "Requests"),
    _module("quotations", "Quotations", "Procurement"),
    _module("orders", "Purchase orders", "Procurement"),
    _module("deliveries", "Deliveries", "Stock"),
    _module("stock", "Stock on hand", "Stock"),
    _module("issues", "Issue slips", "Stock"),
    _module("invoices", "Invoices", "Finance"),
]


ROLE_LABELS = {role["slug"]: role["label"] for role in ROLES}

# Request-scoped access cache. A user object lives for one request, so caching
# its role slugs and capabilities avoids re-querying group membership for every
# helper call (navigation, context processors, policy checks, row rendering).
ROLE_SLUGS_CACHE_ATTR = "_sia_role_slugs"
CAPABILITIES_CACHE_ATTR = "_sia_capabilities"


def invalidate_user_access_cache(user):
    """Drop cached role/capability data after group membership changes."""

    for attr in (ROLE_SLUGS_CACHE_ATTR, CAPABILITIES_CACHE_ATTR):
        try:
            delattr(user, attr)
        except AttributeError:
            pass

DEFAULT_MODULE_BY_ROLE = {
    "enduser-maintenance-lead": "needs",
    "pr-creator": "requests",
    "odm": "requests",
    "procurement-specialist": "requests",
    "procurement-site-lead": "orders",
    "procurement-strategic-lead": "orders",
    "sic-stockroom-gr-creator": "deliveries",
    "stockroom-lead": "deliveries",
    "dct": "invoices",
    "accounting-finance": "invoices",
}


def role_slugs_for_user(user):
    if not getattr(user, "is_authenticated", False):
        return ()
    cached = getattr(user, ROLE_SLUGS_CACHE_ATTR, None)
    if cached is not None:
        return cached
    slugs = tuple(
        role_slug
        for role_slug in user.groups.values_list("name", flat=True)
        if role_slug in ROLE_ACCESS
    )
    try:
        setattr(user, ROLE_SLUGS_CACHE_ATTR, slugs)
    except AttributeError:
        pass
    return slugs


def _entry(module, access):
    return {
        "key": module["key"],
        "label": module["label"],
        "group": module["group"],
        "description": module["description"],
        "url_name": module["url_name"],
        "url": reverse(module["url_name"], args=[module["key"]]),
        "access": access,
    }


def modules_for_role(role_slug):
    access_by_key = ROLE_ACCESS.get(role_slug, {})
    return [
        _entry(module, access_by_key[module["key"]])
        for module in MODULES
        if module["key"] in access_by_key
    ]


def modules_for_user(user):
    access_by_key = {}
    for role_slug in role_slugs_for_user(user):
        for key, access in ROLE_ACCESS[role_slug].items():
            if access == "act" or key not in access_by_key:
                access_by_key[key] = access
    return [
        _entry(module, access_by_key[module["key"]])
        for module in MODULES
        if module["key"] in access_by_key
    ]


def default_module_for_user(user):
    modules = modules_for_user(user)
    if not modules:
        return None
    by_key = {module["key"]: module for module in modules}
    for role_slug in role_slugs_for_user(user):
        key = DEFAULT_MODULE_BY_ROLE.get(role_slug)
        if key in by_key:
            return by_key[key]
    return modules[0]
