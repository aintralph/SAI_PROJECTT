"""Root URL configuration."""

from django.contrib import admin
from django.urls import include, path

from common.writing_ai import assist_writing

admin.site.site_header = "SAI Platform administration"
admin.site.site_title = "SAI Platform admin"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("ai/writing/", assist_writing, name="ai_writing_assist"),
    path("accounts/", include("apps.identity.urls")),
    path("", include("apps.dashboard.urls")),
    path("requisitions/", include("apps.requisitions.urls")),
    path("sourcing/", include("apps.sourcing.urls")),
    path("purchasing/", include("apps.purchasing.urls")),
    path("receiving/", include("apps.receiving.urls")),
    path("inventory/", include("apps.inventory.urls")),
    path("invoices/", include("apps.invoicing.urls")),
    path("tasks/", include("apps.workflow.urls")),
    path("audit/", include("apps.audit.urls")),
]
