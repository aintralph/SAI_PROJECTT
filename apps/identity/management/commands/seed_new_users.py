from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.catalog.models import Material, Supplier
from apps.identity.models import Site, Tenant
from apps.inventory.models import Warehouse
from common.roles import ROLE_DEFINITIONS as ROLES

USERS = [
    {
        "username": "sysadmin",
        "password": "adminuser12345",
        "first_name": "Alexis",
        "last_name": "Cruz",
        "email": "alexis.cruz@sai.local",
        "role": "system-administrator",
        "is_staff": True,
        "is_superuser": True,
        "department": "Information Technology",
        "employee_id": "EMP-2001",
        "phone": "+639170000001",
        "last_login_days": 0,
    },
    {
        "username": "jdelacruz",
        "password": "user12345",
        "first_name": "Juan",
        "last_name": "Dela Cruz",
        "email": "juan.delacruz@sai.local",
        "role": "requestor",
        "is_staff": False,
        "is_superuser": False,
        "department": "Maintenance",
        "employee_id": "EMP-1001",
        "phone": "+639170000002",
        "last_login_days": 1,
    },
    {
        "username": "msantos",
        "password": "user12345",
        "first_name": "Maria",
        "last_name": "Santos",
        "email": "maria.santos@sai.local",
        "role": "procurement-specialist",
        "is_staff": False,
        "is_superuser": False,
        "department": "Procurement",
        "employee_id": "EMP-3001",
        "phone": "+639170000003",
        "last_login_days": 2,
    },
    {
        "username": "areyes",
        "password": "user12345",
        "first_name": "Ana",
        "last_name": "Reyes",
        "email": "ana.reyes@sai.local",
        "role": "procurement-odm",
        "is_staff": False,
        "is_superuser": False,
        "department": "Operations",
        "employee_id": "EMP-3002",
        "phone": "+639170000004",
        "last_login_days": 3,
    },
    {
        "username": "rgarcia",
        "password": "user12345",
        "first_name": "Ramon",
        "last_name": "Garcia",
        "email": "ramon.garcia@sai.local",
        "role": "procurement-site-lead",
        "is_staff": False,
        "is_superuser": False,
        "department": "Procurement",
        "employee_id": "EMP-3003",
        "phone": "+639170000005",
        "last_login_days": 4,
    },
    {
        "username": "lmendoza",
        "password": "user12345",
        "first_name": "Liza",
        "last_name": "Mendoza",
        "email": "liza.mendoza@sai.local",
        "role": "procurement-strategic-lead",
        "is_staff": False,
        "is_superuser": False,
        "department": "Procurement",
        "employee_id": "EMP-3004",
        "phone": "+639170000006",
        "last_login_days": 5,
    },
    {
        "username": "ftorres",
        "password": "user12345",
        "first_name": "Franco",
        "last_name": "Torres",
        "email": "franco.torres@sai.local",
        "role": "finance",
        "is_staff": False,
        "is_superuser": False,
        "department": "Finance",
        "employee_id": "EMP-4001",
        "phone": "+639170000007",
        "last_login_days": 6,
    },
    {
        "username": "svillanueva",
        "password": "user12345",
        "first_name": "Sofia",
        "last_name": "Villanueva",
        "email": "sofia.villanueva@sai.local",
        "role": "stockroom",
        "is_staff": False,
        "is_superuser": False,
        "department": "Warehouse",
        "employee_id": "EMP-5001",
        "phone": "+639170000008",
        "last_login_days": 7,
    },
    {
        "username": "cbautista",
        "password": "user12345",
        "first_name": "Carlo",
        "last_name": "Bautista",
        "email": "carlo.bautista@sai.local",
        "role": "stockroom-lead",
        "is_staff": False,
        "is_superuser": False,
        "department": "Warehouse",
        "employee_id": "EMP-5002",
        "phone": "+639170000009",
        "last_login_days": 8,
    },
    {
        "username": "rflores",
        "password": "user12345",
        "first_name": "Rina",
        "last_name": "Flores",
        "email": "rina.flores@sai.local",
        "role": "pr-creator",
        "is_staff": False,
        "is_superuser": False,
        "department": "Procurement",
        "employee_id": "EMP-6001",
        "phone": "+639170000010",
        "last_login_days": 9,
    },
    {
        "username": "mdizon",
        "password": "user12345",
        "first_name": "Marco",
        "last_name": "Dizon",
        "email": "marco.dizon@sai.local",
        "role": "invoice-intake-coordinator",
        "is_staff": False,
        "is_superuser": False,
        "department": "Finance",
        "employee_id": "EMP-6002",
        "phone": "+639170000011",
        "last_login_days": 10,
    },
]


class Command(BaseCommand):
    help = "Seed the clean workspace users, groups, and application metadata."

    def add_arguments(self, parser):
        parser.add_argument(
            "--users",
            help=(
                "Comma-separated usernames to create or update. "
                "Defaults to every seeded user."
            ),
        )

    @transaction.atomic
    def handle(self, *args, **options):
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
        Supplier.objects.get_or_create(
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
        for slug, label in ROLES:
            Group.objects.get_or_create(name=slug)

        users_to_seed = USERS
        selected = options.get("users")
        if selected:
            wanted = {
                name.strip() for name in selected.split(",") if name.strip()
            }
            users_to_seed = [
                data for data in USERS if data["username"] in wanted
            ]
            missing = wanted - {data["username"] for data in users_to_seed}
            if missing:
                self.stdout.write(
                    self.style.WARNING(
                        "Unknown seeded usernames: "
                        + ", ".join(sorted(missing))
                    )
                )

        User = get_user_model()
        for data in users_to_seed:
            user, _ = User.objects.get_or_create(
                username=data["username"],
                defaults={"email": data["email"]},
            )
            user.first_name = data["first_name"]
            user.last_name = data["last_name"]
            user.email = data["email"]
            user.is_staff = data["is_staff"]
            user.is_superuser = data["is_superuser"]
            user.is_active = True
            user.last_login = timezone.now() - timedelta(
                days=data["last_login_days"]
            )
            user.set_password(data["password"])
            user.save(
                update_fields=[
                    "first_name",
                    "last_name",
                    "email",
                    "is_staff",
                    "is_superuser",
                    "is_active",
                    "last_login",
                    "password",
                ]
            )
            user.groups.set([Group.objects.get(name=data["role"])])
            profile = user.profile
            profile.tenant = tenant
            profile.site = site
            profile.department = data["department"]
            profile.employee_id = data["employee_id"]
            profile.phone = data["phone"]
            profile.save()

        self.stdout.write(
            self.style.SUCCESS(
                f"Created/updated {len(users_to_seed)} users, "
                f"{len(ROLES)} roles, tenant/site/warehouse, catalog, and roles."
            )
        )
