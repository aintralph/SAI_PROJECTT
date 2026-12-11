"""Export the current Supabase/PostgreSQL schemas and data for reference.

This is a read-only export. It does not modify the database.

Output:
    db/exports/current-<timestamp>/
        manifest.json
        schema.json
        <schema>__<table>.csv
"""

from datetime import datetime, timezone
import json
from pathlib import Path

from django.db import connection


SCHEMAS = ("public", "user_mgmt")


def main():
    connection.ensure_connection()
    raw = connection.connection
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    output_dir = Path("db") / "exports" / f"current-{stamp}"
    output_dir.mkdir(parents=True, exist_ok=True)

    manifest = {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "database_host_hint": connection.settings_dict.get("HOST"),
        "schemas": {},
        "tables": {},
        "views": {},
        "warnings": [
            "This export contains PII and password hashes. Store it securely.",
            "CSV files are data exports, not a complete restorable dump.",
            "Use a Supabase backup or pg_dump for a full restore.",
        ],
    }
    schema_doc = {"schemas": {}}

    with raw.cursor() as cursor:
        cursor.execute(
            """
            SELECT schema_name
            FROM information_schema.schemata
            WHERE schema_name = ANY(%s)
            ORDER BY schema_name
            """,
            [list(SCHEMAS)],
        )
        schemas = [row[0] for row in cursor.fetchall()]

        for schema in schemas:
            cursor.execute(
                """
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = %s AND table_type = 'BASE TABLE'
                ORDER BY table_name
                """,
                [schema],
            )
            tables = [row[0] for row in cursor.fetchall()]

            cursor.execute(
                "SELECT count(*) FROM information_schema.tables "
                "WHERE table_schema = %s AND table_type = 'VIEW'",
                [schema],
            )
            view_count = cursor.fetchone()[0]

            cursor.execute(
                """
                SELECT table_name, view_definition
                FROM information_schema.views
                WHERE table_schema = %s
                ORDER BY table_name
                """,
                [schema],
            )
            views = {name: definition for name, definition in cursor.fetchall()}

            cursor.execute(
                """
                SELECT table_name, column_name, data_type, udt_name, is_nullable,
                       column_default, character_maximum_length,
                       numeric_precision, numeric_scale
                FROM information_schema.columns
                WHERE table_schema = %s
                ORDER BY table_name, ordinal_position
                """,
                [schema],
            )
            columns = {}
            for row in cursor.fetchall():
                table_name, column_name, data_type, udt_name, is_nullable, default, max_len, precision, scale = row
                columns.setdefault(table_name, []).append(
                    {
                        "name": column_name,
                        "data_type": data_type,
                        "udt_name": udt_name,
                        "nullable": is_nullable == "YES",
                        "default": default,
                        "max_length": max_len,
                        "precision": precision,
                        "scale": scale,
                    }
                )

            cursor.execute(
                """
                SELECT c.conname, c.contype, pg_get_constraintdef(c.oid), rel.relname
                FROM pg_constraint c
                JOIN pg_class rel ON rel.oid = c.conrelid
                JOIN pg_namespace n ON n.oid = rel.relnamespace
                WHERE n.nspname = %s
                ORDER BY rel.relname, c.conname
                """,
                [schema],
            )
            constraints = {}
            for name, kind, definition, table_name in cursor.fetchall():
                constraints.setdefault(table_name, []).append(
                    {"name": name, "type": kind, "definition": definition}
                )

            cursor.execute(
                """
                SELECT tablename, indexname, indexdef
                FROM pg_indexes
                WHERE schemaname = %s
                ORDER BY tablename, indexname
                """,
                [schema],
            )
            indexes = {}
            for table_name, index_name, definition in cursor.fetchall():
                indexes.setdefault(table_name, []).append(
                    {"name": index_name, "definition": definition}
                )

            schema_doc["schemas"][schema] = {
                "columns": columns,
                "constraints": constraints,
                "indexes": indexes,
                "views": views,
            }
            manifest["schemas"][schema] = {
                "table_count": len(tables),
                "view_count": view_count,
            }

            for table in tables:
                cursor.execute(
                    f'SELECT count(*) FROM "{schema}"."{table}"'
                )
                row_count = cursor.fetchone()[0]
                filename = f"{schema}__{table}.csv"
                file_path = output_dir / filename
                with file_path.open("wb") as handle:
                    with cursor.copy(
                        f'COPY (SELECT * FROM "{schema}"."{table}") '
                        "TO STDOUT WITH (FORMAT CSV, HEADER TRUE)"
                    ) as copy:
                        for chunk in copy:
                            handle.write(chunk)
                manifest["tables"][f"{schema}.{table}"] = {
                    "rows": row_count,
                    "file": filename,
                }
                print(f"{schema}.{table}: {row_count} rows")

            for view_name in views:
                manifest["views"][f"{schema}.{view_name}"] = {"file": None}

    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, default=str), encoding="utf-8"
    )
    (output_dir / "schema.json").write_text(
        json.dumps(schema_doc, indent=2, default=str), encoding="utf-8"
    )
    print(f"Export complete: {output_dir}")


if __name__ == "__main__":
    main()
