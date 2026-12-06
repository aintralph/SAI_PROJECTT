"""Root URL configuration."""

from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("apps.identity.urls")),
    path("", include("apps.dashboard.urls")),
    path("requisitions/", include("apps.requisitions.urls")),
    path("sourcing/", include("apps.sourcing.urls")),
    path("purchasing/", include("apps.purchasing.urls")),
    path("receiving/", include("apps.receiving.urls")),
    path("inventory/", include("apps.inventory.urls")),
    path("tasks/", include("apps.workflow.urls")),
    path("correspondence/", include("apps.correspondence.urls")),
    path("audit/", include("apps.audit.urls")),
]
