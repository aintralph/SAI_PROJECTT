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
    procurement_roles = {
        "procurement-specialist",
        "procurement-site-lead",
        "procurement-strategic-lead",
        "system-administrator",
    }
    return {
        "can_procure": bool(cached & procurement_roles)
        or request.user.is_staff
        or request.user.is_superuser,
        "can_receive": bool(
            cached
            & {
                "storekeeper",
                "stockroom-lead",
                "procurement-specialist",
                "procurement-site-lead",
                "procurement-strategic-lead",
                "system-administrator",
            }
        )
        or request.user.is_staff
        or request.user.is_superuser,
        "can_inspect": bool(
            cached
            & {
                "stockroom-lead",
                "storekeeper",
                "procurement-specialist",
                "procurement-site-lead",
                "procurement-strategic-lead",
                "system-administrator",
            }
        )
        or request.user.is_staff
        or request.user.is_superuser,
        "is_procurement_site_lead": "procurement-site-lead" in cached,
        "is_procurement_strategic_lead": "procurement-strategic-lead" in cached,
    }
