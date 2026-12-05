"""Report drift between Django model state and the live database schema.

The database can drift when migrations from another branch are applied and
that branch's model code is later removed. The dangerous case is an extra
database column that is NOT NULL with no default: Django does not know about
it, so every INSERT omits it and PostgreSQL rejects the row.
"""

from django.apps import apps
from django.core.management.base import BaseCommand, CommandError
from django.db import connection


class Command(BaseCommand):
    help = "Compare model columns with the live database and flag unsafe drift."

    def add_arguments(self, parser):
        parser.add_argument(
            "--app",
            action="append",
            dest="apps",
            help="Limit the check to an app label. Repeat for multiple apps.",
        )
        parser.add_argument(
            "--fail",
            action="store_true",
            help="Exit with an error when missing or unsafe columns are found.",
        )

    def handle(self, *args, **options):
        selected = set(options["apps"] or [])
        models = [
            model
            for model in apps.get_models()
            if not model._meta.proxy and not model._meta.auto_created
            and (not selected or model._meta.app_label in selected)
        ]

        with connection.cursor() as cursor:
            tables = set(connection.introspection.table_names(cursor))
            descriptions = {}

            missing = []
            unsafe = []
            extra = []

            for model in models:
                table = model._meta.db_table
                if table not in tables:
                    missing.append((model._meta.label, table, "<table>"))
                    continue
                if table not in descriptions:
                    descriptions[table] = {
                        field.name: field
                        for field in connection.introspection.get_table_description(
                            cursor, table
                        )
                    }
                db_columns = descriptions[table]
                expected = {
                    field.column: field
                    for field in model._meta.local_concrete_fields
                }

                for column in expected:
                    if column not in db_columns:
                        missing.append((model._meta.label, table, column))

                for column, db_field in db_columns.items():
                    if column in expected:
                        continue
                    extra.append((model._meta.label, table, column))
                    if not db_field.null_ok and db_field.default is None:
                        unsafe.append((model._meta.label, table, column))

            if missing:
                self.stdout.write(self.style.ERROR("Missing database columns:"))
                for label, table, column in sorted(missing):
                    self.stdout.write(f"  {label} ({table}): {column}")

            if unsafe:
                self.stdout.write(
                    self.style.ERROR(
                        "Unsafe extra columns (NOT NULL, no DB default):"
                    )
                )
                for label, table, column in sorted(unsafe):
                    self.stdout.write(f"  {label} ({table}): {column}")

            if extra:
                self.stdout.write(
                    self.style.WARNING(
                        "Extra database columns not represented in models:"
                    )
                )
                for label, table, column in sorted(extra):
                    self.stdout.write(f"  {label} ({table}): {column}")

            if not missing and not extra:
                self.stdout.write(
                    self.style.SUCCESS("No schema drift detected for checked models.")
                )
            elif extra:
                self.stdout.write(
                    "Run migrations from the branch that owns these columns, or add "
                    "fields/defaults so Django always supplies them."
                )

            if options["fail"] and (missing or unsafe):
                raise CommandError("Schema drift can break INSERT statements.")
