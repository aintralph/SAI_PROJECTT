from django.contrib.auth.views import LoginView, LogoutView
from django.shortcuts import render
from django.contrib.auth.decorators import login_required

from .forms import SAILoginForm


class SAILoginView(LoginView):
    template_name = "identity/login.html"
    form_class = SAILoginForm
    redirect_authenticated_user = True


class SAILogoutView(LogoutView):
    next_page = "identity:login"


@login_required
def profile(request):
    profile = getattr(request.user, "profile", None)
    return render(request, "identity/profile.html", {"profile": profile})
