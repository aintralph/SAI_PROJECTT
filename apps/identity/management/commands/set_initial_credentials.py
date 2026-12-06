from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import connection, transaction


class Command(BaseCommand):
    help = (
        "Set initial credentials for existing users: normal users get "
        "user12345; admin/superuser/system-administrator accounts get "
        "adminuser12345. Also synchronizes user_mgmt.user_auth."
    )

    def add_arguments(self, parser):
        parser.add_argument("--normal-password", default="user12345")
        parser.add_argument("--admin-password", default="adminuser12345")

    @transaction.atomic
    def handle(self, *args, **options):
        User = get_user_model()
        normal_password = options["normal_password"]
        admin_password = options["admin_password"]
        admin_ids = set(
            User.objects.filter(groups__name="system-administrator")
            .values_list("id", flat=True)
        )
        admin_actor = (
            User.objects.filter(username="admin").first()
            or User.objects.filter(is_superuser=True).first()
        )

        with connection.cursor() as cursor:
            cursor.execute("SELECT to_regclass('user_mgmt.user_auth')")
            has_user_mgmt = cursor.fetchone()[0] is not None

        updated = []
        for user in User.objects.order_by("id"):
            is_admin = (
                user.is_superuser
                or user.username == "admin"
                or user.id in admin_ids
            )
            password = admin_password if is_admin else normal_password
            user.set_password(password)
            user.save(update_fields=["password"])

            if has_user_mgmt:
                algo = (
                    "django_pbkdf2_sha256"
                    if user.password.startswith("pbkdf2_sha256$")
                    else "django_pbkdf2_sha256"
                )
                with connection.cursor() as cursor:
                    cursor.execute(
                        """
                        INSERT INTO user_mgmt.user_auth
                            (user_id, password_hash, password_algo,
                             password_updated_at, must_change_password,
                             failed_login_attempts, locked_until,
                             created_at, updated_at)
                        VALUES (%s, %s, %s, now(), false, 0, NULL, now(), now())
                        ON CONFLICT (user_id) DO UPDATE SET
                            password_hash = EXCLUDED.password_hash,
                            password_algo = EXCLUDED.password_algo,
                            password_updated_at = now(),
                            must_change_password = false,
                            failed_login_attempts = 0,
                            locked_until = NULL,
                            updated_at = now()
                        """,
                        [user.id, user.password, algo],
                    )
                    cursor.execute(
                        """
                        INSERT INTO user_mgmt.user_password_history
                            (user_id, password_hash, password_algo,
                             changed_at, changed_by_user_id, reason)
                        VALUES (%s, %s, %s, now(), %s, 'credential_reset')
                        """,
                        [
                            user.id,
                            user.password,
                            algo,
                            admin_actor.id if admin_actor else None,
                        ],
                    )
            updated.append((user.username, "admin" if is_admin else "user"))

        for username, kind in updated:
            self.stdout.write(f"{username}: {kind}")
        self.stdout.write(
            self.style.SUCCESS(
                f"Updated {len(updated)} users. "
                f"Normal password: {normal_password}; "
                f"Admin password: {admin_password}"
            )
        )
