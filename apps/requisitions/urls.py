from django.urls import path

from . import views

app_name = "requisitions"

urlpatterns = [
    path("", views.requisition_list, name="list"),
    path("new/", views.requisition_create, name="create"),
    path("api/spec-draft/", views.api_spec_draft, name="api_spec_draft"),
    path(
        "api/justification-draft/",
        views.api_justification_draft,
        name="api_justification_draft",
    ),
    path("<uuid:public_id>/", views.requisition_detail, name="detail"),
    path("<uuid:public_id>/actions/", views.requisition_action, name="action"),
]
