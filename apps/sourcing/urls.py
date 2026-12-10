from django.urls import path

from . import views

app_name = "sourcing"

urlpatterns = [
    path("", views.sourcing_home, name="home"),
    path("rfq/new/", views.rfq_create, name="rfq_create"),
    path("rfq/notes-draft/", views.api_rfq_notes_draft, name="api_rfq_notes_draft"),
    path("rfq/<uuid:public_id>/supplier-brief/", views.supplier_brief, name="supplier_brief"),
    path("rfq/<uuid:public_id>/outreach/", views.record_outreach, name="record_outreach"),
    path("rfq/<uuid:public_id>/criteria/", views.rfq_edit_criteria, name="rfq_edit_criteria"),
    path("rfq/<uuid:public_id>/", views.rfq_detail, name="rfq_detail"),
    path(
        "rfq/<uuid:public_id>/quotations/new/",
        views.quotation_create,
        name="quotation_create",
    ),
    path("rfq/<uuid:public_id>/award/", views.award, name="award"),
]
