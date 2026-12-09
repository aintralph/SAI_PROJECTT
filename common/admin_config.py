from django.contrib.admin.apps import AdminConfig


class SAIAdminConfig(AdminConfig):
    default_site = "common.admin_site.SAIAdminSite"
