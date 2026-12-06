from django.urls import path

from . import views

app_name = "requisitions"

urlpatterns = [
    path("", views.requisition_list, name="list"),
    path("new/", views.requisition_create, name="create"),
    path("<uuid:public_id>/", views.requisition_detail, name="detail"),
    path("<uuid:public_id>/actions/", views.requisition_action, name="action"),
]
