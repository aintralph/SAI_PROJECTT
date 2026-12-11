from django.urls import path

from . import proposal_views, views

app_name = "inventory"

urlpatterns = [
    path("", views.inventory_home, name="home"),
    path("minimum/<uuid:public_id>/", views.minimum_stock, name="minimum_stock"),
    path("stock-request/", views.stock_request, name="stock_request"),
    path("replenishment-proposals/", proposal_views.proposal_list, name="proposal_list"),
    path("replenishment-proposals/new/", proposal_views.create, name="proposal_create"),
    path("replenishment-proposals/<uuid:public_id>/", proposal_views.proposal_detail, name="proposal_detail"),
    path("replenishment-proposals/<uuid:public_id>/draft/", proposal_views.proposal_draft, name="proposal_draft"),
    path("replenishment-proposals/<uuid:public_id>/quantity/", proposal_views.proposal_quantity, name="proposal_quantity"),
    path("replenishment-proposals/<uuid:public_id>/verify/", proposal_views.proposal_verify, name="proposal_verify"),
    path("replenishments/", views.replenishment_list, name="replenishment_list"),
    path(
        "replenishments/<uuid:public_id>/action/",
        views.replenishment_action,
        name="replenishment_action",
    ),
    path("issues/", views.issue_list, name="issue_list"),
    path("issues/new/", views.issue_create, name="issue_create"),
    path("issues/<uuid:public_id>/", views.issue_detail, name="issue_detail"),
    path(
        "issues/<uuid:public_id>/action/",
        views.issue_action,
        name="issue_action",
    ),
    path("adjustments/", views.adjustment_list, name="adjustment_list"),
    path("adjustments/new/", views.adjustment_create, name="adjustment_create"),
    path(
        "adjustments/<uuid:public_id>/action/",
        views.adjustment_action,
        name="adjustment_action",
    ),
]
