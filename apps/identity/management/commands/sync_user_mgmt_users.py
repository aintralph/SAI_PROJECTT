"""Mirror Django users into the Supabase user_mgmt schema.

Django authenticates against public.auth_user, while the Supabase
user-management schema stores its own users, profiles, credentials, and role
assignments. This command keeps those records aligned so both layers describe
the same accounts.

Usage:
    python manage.py sync_user_mgmt_users
"""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import connection, transaction

from common.roles import ROLE_DEFINITIONS


class Command(BaseCommand):
    help = "Mirror Django users into the user_mgmt schema."

    @transaction.atomic
    def handle(self, *args, **options):
        with connection.cursor() as cursor:
            cursor.execute("SELECT to_regclass('user_mgmt.users')")
            if cursor.fetchone()[0] is None:
                self.stdout.write(
                    self.style.WARNING(
                        "user_mgmt.users does not exist in this database; "
                        "nothing to synchronize."
                    )
                )
                return

            self._sync_roles(cursor)
            cursor.execute("SELECT code, id FROM user_mgmt.roles")
            role_ids = dict(cursor.fetchall())

            User = get_user_model()
            users = (
                User.objects.select_related("profile")
                .prefetch_related("groups")
                .order_by("id")
            )
            count = 0
            for user in users:
                user_mgmt_id = self._sync_user(cursor, user)
                self._sync_roles_for_user(
                    cursor, user_mgmt_id, user, role_ids
                )
                count += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Synchronized {count} users into the user_mgmt schema."
            )
        )

    def _sync_roles(self, cursor):
        for code, name in ROLE_DEFINITIONS:
            cursor.execute(
                """
                INSERT INTO user_mgmt.roles
                    (code, name, is_system, created_at, updated_at)
                VALUES (%s, %s, true, now(), now())
                ON CONFLICT (code) DO UPDATE SET
                    name = EXCLUDED.name,
                    is_system = true,
                    updated_at = now()
                """,
                [code, name],
            )

    def _sync_user(self, cursor, user):
        cursor.execute(
            """
            INSERT INTO user_mgmt.users
                (username, status, created_at, updated_at)
            VALUES (%s, 'active', now(), now())
            ON CONFLICT (username) DO UPDATE SET
                status = 'active',
                updated_at = now(),
                deleted_at = NULL
            RETURNING id
            """,
            [user.get_username()],
        )
        user_mgmt_id = cursor.fetchone()[0]

        if user.email:
            cursor.execute(
                """
                INSERT INTO user_mgmt.user_emails
                    (user_id, email, is_primary, is_verified, verified_at,
                     created_at, updated_at)
                VALUES (%s, %s, true, true, now(), now(), now())
                ON CONFLICT (email) DO UPDATE SET
                    user_id = EXCLUDED.user_id,
                    is_primary = true,
                    is_verified = true,
                    verified_at = COALESCE(
                        user_mgmt.user_emails.verified_at, now()
                    ),
                    updated_at = now()
                """,
                [user_mgmt_id, user.email],
            )

        profile = getattr(user, "profile", None)
        cursor.execute(
            """
            INSERT INTO user_mgmt.user_profiles
                (user_id, first_name, last_name, display_name,
                 employee_number, created_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, now(), now())
            ON CONFLICT (user_id) DO UPDATE SET
                first_name = EXCLUDED.first_name,
                last_name = EXCLUDED.last_name,
                display_name = EXCLUDED.display_name,
                employee_number = EXCLUDED.employee_number,
                updated_at = now()
            """,
            [
                user_mgmt_id,
                user.first_name,
                user.last_name,
                user.get_full_name() or user.get_username(),
                (profile.employee_id or None) if profile else None,
            ],
        )

        cursor.execute(
            """
            INSERT INTO user_mgmt.user_auth
                (user_id, password_hash, password_algo,
                 password_updated_at, must_change_password,
                 failed_login_attempts, locked_until, last_login_at,
                 created_at, updated_at)
            VALUES (%s, %s, 'django_pbkdf2_sha256', now(), false, 0, NULL,
                    %s, now(), now())
            ON CONFLICT (user_id) DO UPDATE SET
                password_hash = EXCLUDED.password_hash,
                password_algo = EXCLUDED.password_algo,
                password_updated_at = now(),
                must_change_password = false,
                failed_login_attempts = 0,
                locked_until = NULL,
                last_login_at = EXCLUDED.last_login_at,
                updated_at = now()
            """,
            [user_mgmt_id, user.password, user.last_login],
        )
        return user_mgmt_id

    def _sync_roles_for_user(self, cursor, user_mgmt_id, user, role_ids):
        cursor.execute(
            "DELETE FROM user_mgmt.user_roles WHERE user_id = %s",
            [user_mgmt_id],
        )
        for group in user.groups.all():
            role_id = role_ids.get(group.name)
            if role_id is None:
                continue
            cursor.execute(
                """
                INSERT INTO user_mgmt.user_roles
                    (user_id, role_id, granted_at)
                VALUES (%s, %s, now())
                ON CONFLICT (user_id, role_id) DO NOTHING
                """,
                [user_mgmt_id, role_id],
            )
