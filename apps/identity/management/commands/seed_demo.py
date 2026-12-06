from django.core.management.base import BaseCommand
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import transaction

from apps.catalog.models import Material, Supplier
from apps.correspondence.ai.prompts import DEFAULT_TEMPLATES
from apps.correspondence.models import MessageTemplate
from apps.identity.models import Site, Tenant
from apps.inventory.models import Warehouse

ROLES = [
    ("system-administrator", "System Administrator"),
    ("requestor", "Requestor"),
    ("procurement-odm", "ODM Reviewer"),
    ("procurement-specialist", "Procurement Specialist"),
    ("procurement-site-lead", "Procurement Site Lead"),
    ("procurement-strategic-lead", "Procurement Strategic Lead"),
    ("finance", "Finance"),
    ("storekeeper", "Storekeeper"),
    ("stockroom-lead", "Stockroom Lead"),
]

DEMO_USERS = [
    ("admin", "System Administrator", "system-administrator", True),
    ("requester", "Requestor", "requestor", False),
    ("procurement", "Procurement Specialist", "procurement-specialist", False),
    ("odm", "ODM Reviewer", "procurement-odm", False),
    ("sitelead", "Site Lead", "procurement-site-lead", False),
    ("strategiclead", "Strategic Lead", "procurement-strategic-lead", False),
    ("finance", "Finance", "finance", False),
    ("store", "Storekeeper", "storekeeper", False),
    ("stockroomlead", "Stockroom Lead", "stockroom-lead", False),
]


class Command(BaseCommand):
    help = "Create the default tenant, roles, catalog, and application users."

    def add_arguments(self, parser):
        parser.add_argument("--password", default="user12345")
        parser.add_argument("--admin-password", default="adminuser12345")
        parser.add_argument(
            "--skip-users",
            action="store_true",
            help="Create tenant, site, warehouse, roles, catalog, and templates only.",
        )

    def handle(self, *args, **options):
        password = options["password"]
        admin_password = options["admin_password"]
        tenant, _ = Tenant.objects.get_or_create(
            code="sai",
            defaults={"name": "Sample Project", "default_currency": "PHP"},
        )
        site, _ = Site.objects.get_or_create(
            tenant=tenant,
            code="laguna",
            defaults={"name": "Laguna Site"},
        )
        Warehouse.objects.get_or_create(
            tenant=tenant,
            code="laguna-wh",
            defaults={"site": site, "name": "Laguna Warehouse"},
        )
        supplier, _ = Supplier.objects.get_or_create(
            tenant=tenant,
            code="supplier-a",
            defaults={
                "name": "Supplier A",
                "contact_name": "Supplier A Contact",
                "contact_email": "supplier-a@example.invalid",
                "payment_terms": "30 days",
            },
        )
        Material.objects.get_or_create(
            tenant=tenant,
            code="MAT-001",
            defaults={
                "name": "Bearing assembly",
                "description": "Standard line spare part",
                "unit": "pc",
            },
        )
        Material.objects.get_or_create(
            tenant=tenant,
            code="MAT-002",
            defaults={
                "name": "Custom mounting bracket",
                "description": "Non-standard fabricated part",
                "unit": "pc",
                "is_non_standard": True,
            },
        )
        for key, data in DEFAULT_TEMPLATES.items():
            MessageTemplate.objects.get_or_create(
                tenant=tenant,
                key=key,
                defaults={
                    "name": data["name"],
                    "subject_template": data["subject"],
                    "body_template": data["body"],
                },
            )
        for slug, label in ROLES:
            Group.objects.get_or_create(name=slug)
        if options["skip_users"]:
            self.stdout.write(
                self.style.SUCCESS(
                    f"Initialized tenant {tenant.code}, site {site.code}, "
                    f"warehouse, catalog, templates, and {len(ROLES)} roles. "
                    "No users were created."
                )
            )
            return
        User = get_user_model()
        for username, full_name, role, is_staff in DEMO_USERS:
            user, created = User.objects.get_or_create(
                username=username,
                defaults={
                    "first_name": full_name.split(" ")[0],
                    "last_name": " ".join(full_name.split(" ")[1:]),
                    "email": f"{username}@sai.local",
                    "is_staff": is_staff,
                },
            )
            selected_password = (
                admin_password
                if username == "admin" or role == "system-administrator"
                else password
            )
            if created or selected_password:
                user.set_password(selected_password)
                user.save(update_fields=["password"])
            user.groups.add(Group.objects.get(name=role))
            profile = user.profile
            profile.tenant = tenant
            profile.site = site
            profile.department = full_name
            profile.save()
        self.stdout.write(
            self.style.SUCCESS(
                f"Initialized tenant {tenant.code}, {len(ROLES)} roles, and "
                f"{len(DEMO_USERS)} users. Normal password: {password}; "
                f"Admin password: {admin_password}"
            )
        )
