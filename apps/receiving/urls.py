from django.urls import path

from . import views

app_name = "receiving"

urlpatterns = [
    path("", views.receiving_home, name="home"),
    path("my-deliveries/", views.my_deliveries, name="my_deliveries"),
    path("new/<uuid:public_id>/", views.delivery_create, name="create"),
    path("<uuid:public_id>/inspect/", views.delivery_inspect, name="inspect"),
    path("<uuid:public_id>/inspect/notes-draft/", views.inspection_notes_draft, name="inspection_notes_draft"),
    path(
        "<uuid:public_id>/end-user-action/",
        views.end_user_action,
        name="end_user_action",
    ),
    path("<uuid:public_id>/", views.delivery_detail, name="detail"),
]
