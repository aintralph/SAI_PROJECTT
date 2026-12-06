from django.urls import path

from . import views

app_name = "inventory"

urlpatterns = [
    path("", views.inventory_home, name="home"),
    path("stock-request/", views.stock_request, name="stock_request"),
]
