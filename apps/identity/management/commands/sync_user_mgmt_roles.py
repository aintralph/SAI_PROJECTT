"""Synchronize the canonical application roles into Supabase's user_mgmt schema.

The Django application authorizes against public.auth_group, but the Supabase
user-management schema keeps its own user_mgmt.roles table. This command keeps
that table aligned with common.roles.ROLE_DEFINITIONS.

Usage:
    python manage.py sync_user_mgmt_roles
"""

from django.core.management.base import BaseCommand
from django.db import connection, transaction

from common.roles import ROLE_DEFINITIONS


class Command(BaseCommand):
    help = "Synchronize application roles into the user_mgmt.roles table."

    @transaction.atomic
    def handle(self, *args, **options):
        with connection.cursor() as cursor:
            cursor.execute("SELECT to_regclass('user_mgmt.roles')")
            if cursor.fetchone()[0] is None:
                self.stdout.write(
                    self.style.WARNING(
                        "user_mgmt.roles does not exist in this database; "
                        "nothing to synchronize."
                    )
                )
                return

            self._rename_legacy_storekeeper(cursor)
            self._dissolve_legacy_pr_creator(cursor)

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

        self.stdout.write(
            self.style.SUCCESS(
                f"Synchronized {len(ROLE_DEFINITIONS)} roles into "
                "user_mgmt.roles."
            )
        )

    def _rename_legacy_storekeeper(self, cursor):
        """Rename storekeeper -> stockroom, merging memberships if needed."""
        cursor.execute(
            "SELECT id FROM user_mgmt.roles WHERE code = %s", ["storekeeper"]
        )
        legacy = cursor.fetchone()
        if legacy is None:
            return

        cursor.execute(
            "SELECT id FROM user_mgmt.roles WHERE code = %s", ["stockroom"]
        )
        stockroom = cursor.fetchone()
        if stockroom is None:
            cursor.execute(
                """
                UPDATE user_mgmt.roles
                SET code = %s, name = %s, updated_at = now()
                WHERE id = %s
                """,
                ["stockroom", "Stockroom", legacy[0]],
            )
            return

        cursor.execute(
            """
            INSERT INTO user_mgmt.user_roles
                (user_id, role_id, granted_by_user_id, granted_at, expires_at)
            SELECT user_id, %s, granted_by_user_id, granted_at, expires_at
            FROM user_mgmt.user_roles
            WHERE role_id = %s
            ON CONFLICT (user_id, role_id) DO NOTHING
            """,
            [stockroom[0], legacy[0]],
        )
        cursor.execute(
            "DELETE FROM user_mgmt.roles WHERE id = %s", [legacy[0]]
        )

    def _dissolve_legacy_pr_creator(self, cursor):
        """Merge pr-creator -> requestor and remove pr-creator from user_mgmt.roles."""
        cursor.execute(
            "SELECT id FROM user_mgmt.roles WHERE code = %s", ["pr-creator"]
        )
        legacy = cursor.fetchone()
        if legacy is None:
            return

        cursor.execute(
            "SELECT id FROM user_mgmt.roles WHERE code = %s", ["requestor"]
        )
        requestor = cursor.fetchone()
        if requestor is not None:
            cursor.execute(
                """
                INSERT INTO user_mgmt.user_roles
                    (user_id, role_id, granted_by_user_id, granted_at, expires_at)
                SELECT user_id, %s, granted_by_user_id, granted_at, expires_at
                FROM user_mgmt.user_roles
                WHERE role_id = %s
                ON CONFLICT (user_id, role_id) DO NOTHING
                """,
                [requestor[0], legacy[0]],
            )
        cursor.execute(
            "DELETE FROM user_mgmt.user_roles WHERE role_id = %s", [legacy[0]]
        )
        cursor.execute(
            "DELETE FROM user_mgmt.roles WHERE id = %s", [legacy[0]]
        )
