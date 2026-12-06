from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.root, name="root"),
    path("dashboard/", views.home, name="home"),
]
