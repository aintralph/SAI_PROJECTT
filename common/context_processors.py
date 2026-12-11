def user_profile(request):
    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return {}
    return {"profile": getattr(request.user, "profile", None)}
