from django.core.management.base import BaseCommand, CommandError
from django.db import connection

from operations.db_security import (
    API_ROLES,
    harden_public_schema,
    public_tables,
)


class Command(BaseCommand):
    help = (
        "Enable RLS on public tables and revoke Supabase anon/authenticated "
        "access. Runs automatically after migrate."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Only report what would be changed.",
        )

    def handle(self, *args, **options):
        if connection.vendor != "postgresql":
            self.stdout.write("Not a PostgreSQL database; nothing to do.")
            return

        if options["dry_run"]:
            with connection.cursor() as cursor:
                tables = public_tables(cursor, only_unsecured=True)
                cursor.execute(
                    "select rolname from pg_roles where rolname = any(%s) order by rolname",
                    [list(API_ROLES)],
                )
                roles = [row[0] for row in cursor.fetchall()]
            self.stdout.write(
                "Would enable RLS on %d unsecured tables and revoke %s."
                % (len(tables), ", ".join(roles) or "no API roles")
            )
            return

        try:
            harden_public_schema()
        except Exception as exc:
            raise CommandError("Public schema hardening failed: %s" % exc) from exc

        self.stdout.write(
            self.style.SUCCESS("Public schema RLS and API grants hardened.")
        )
