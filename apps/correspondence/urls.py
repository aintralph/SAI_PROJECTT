from django.urls import path

from . import views

app_name = "correspondence"

urlpatterns = [
    path("", views.correspondence_index, name="index"),
    path("<uuid:public_id>/", views.correspondence_detail, name="detail"),
    path("<uuid:public_id>/edit/", views.correspondence_edit, name="edit"),
    path("api/draft/", views.api_draft, name="api_draft"),
    path("api/review/", views.api_review, name="api_review"),
    path("api/refine/", views.api_refine, name="api_refine"),
    path("api/approve/", views.api_approve, name="api_approve"),
    path("api/send/", views.api_send, name="api_send"),
    path("api/feedback/", views.api_feedback, name="api_feedback"),
]
