from django.urls import path

from . import views

app_name = "invoicing"

urlpatterns = [
    path("", views.invoice_home, name="home"),
    path("new/", views.invoice_create, name="create"),
    path("<uuid:public_id>/", views.invoice_detail, name="detail"),
    path("<uuid:public_id>/action/", views.invoice_action, name="action"),
]
