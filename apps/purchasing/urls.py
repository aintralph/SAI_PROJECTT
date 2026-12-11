from django.urls import path

from . import views

app_name = "purchasing"

urlpatterns = [
    path("", views.po_list, name="list"),
    path("<uuid:public_id>/", views.po_detail, name="detail"),
    path("<uuid:public_id>/actions/", views.po_action, name="action"),
]
