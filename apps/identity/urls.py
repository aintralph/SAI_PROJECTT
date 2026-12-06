from django.urls import path

from . import views

app_name = "identity"

urlpatterns = [
    path("login/", views.SAILoginView.as_view(), name="login"),
    path("logout/", views.SAILogoutView.as_view(), name="logout"),
    path("profile/", views.profile, name="profile"),
]
