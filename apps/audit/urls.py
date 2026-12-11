from django.urls import path

from . import views

app_name = "audit"

urlpatterns = [
    path("history/", views.history, name="history"),
    path("", views.audit_list, name="list"),
]
