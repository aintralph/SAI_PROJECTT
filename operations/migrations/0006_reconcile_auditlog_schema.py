from django.db import migrations, models

# The live PostgreSQL database was migrated by the operational-hardening
# branch (operations 0006-0009), so these AuditLog columns already exist there
# but were missing from the model and migration state on main. The DDL below
# uses IF NOT EXISTS so it is safe both for the existing database and for a
# fresh database built from scratch. SQLite (used by the test settings) gets an
# equivalent, vendor-specific branch.
#
# MERGE NOTE: the operational-hardening migration files are not present on
# main. If they are restored later, do not keep both this migration and
# 0006_phase_hardening as siblings of 0005; that produces multiple leaf nodes
# and `migrate` aborts. Renumber this migration after 0009 (or drop it, since
# 0006_phase_hardening already adds these fields) as part of the merge.

TABLE = "operations_auditlog"

POSTGRES_SQL = """
ALTER TABLE "operations_auditlog"
    ADD COLUMN IF NOT EXISTS "actor_role" varchar(120) NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS "event" varchar(80) NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS "object_type" varchar(60) NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS "object_id" varchar(40) NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS "severity" varchar(20) NOT NULL DEFAULT 'info',
    ADD COLUMN IF NOT EXISTS "before" jsonb NOT NULL DEFAULT '{}'::jsonb,
    ADD COLUMN IF NOT EXISTS "after" jsonb NOT NULL DEFAULT '{}'::jsonb,
    ADD COLUMN IF NOT EXISTS "correlation_id" uuid NULL,
    ADD COLUMN IF NOT EXISTS "ip_address" inet NULL,
    ADD COLUMN IF NOT EXISTS "user_agent" varchar(300) NOT NULL DEFAULT '';

CREATE INDEX IF NOT EXISTS "operations_auditlog_event_0daecc9b"
    ON "operations_auditlog" ("event");
CREATE INDEX IF NOT EXISTS "operations_auditlog_severity_4fdef449"
    ON "operations_auditlog" ("severity");
CREATE INDEX IF NOT EXISTS "operations_auditlog_correlation_id_a3021988"
    ON "operations_auditlog" ("correlation_id");
CREATE INDEX IF NOT EXISTS "operations__module_a4aec1_idx"
    ON "operations_auditlog" ("module", "created_at");
CREATE INDEX IF NOT EXISTS "operations__object__ac169c_idx"
    ON "operations_auditlog" ("object_type", "object_id");
CREATE INDEX IF NOT EXISTS "operations__event_9624e0_idx"
    ON "operations_auditlog" ("event", "created_at");
"""

SQLITE_COLUMNS = {
    "actor_role": "varchar(120) NOT NULL DEFAULT ''",
    "event": "varchar(80) NOT NULL DEFAULT ''",
    "object_type": "varchar(60) NOT NULL DEFAULT ''",
    "object_id": "varchar(40) NOT NULL DEFAULT ''",
    "severity": "varchar(20) NOT NULL DEFAULT 'info'",
    "before": "text NOT NULL DEFAULT '{}'",
    "after": "text NOT NULL DEFAULT '{}'",
    "correlation_id": "char(32) NULL",
    "ip_address": "char(39) NULL",
    "user_agent": "varchar(300) NOT NULL DEFAULT ''",
}

SQLITE_INDEXES = [
    ("operations_auditlog_event_0daecc9b", '("event")'),
    ("operations_auditlog_severity_4fdef449", '("severity")'),
    ("operations_auditlog_correlation_id_a3021988", '("correlation_id")'),
    ("operations__module_a4aec1_idx", '("module", "created_at")'),
    ("operations__object__ac169c_idx", '("object_type", "object_id")'),
    ("operations__event_9624e0_idx", '("event", "created_at")'),
]


def ensure_auditlog_columns(apps, schema_editor):
    connection = schema_editor.connection
    if connection.vendor == "postgresql":
        schema_editor.execute(POSTGRES_SQL)
        return

    with connection.cursor() as cursor:
        columns = {
            field.name
            for field in connection.introspection.get_table_description(cursor, TABLE)
        }

    for column, definition in SQLITE_COLUMNS.items():
        if column not in columns:
            schema_editor.execute(
                f'ALTER TABLE "{TABLE}" ADD COLUMN "{column}" {definition}'
            )

    for name, columns_sql in SQLITE_INDEXES:
        schema_editor.execute(
            f'CREATE INDEX IF NOT EXISTS "{name}" ON "{TABLE}" {columns_sql}'
        )

STATE_OPERATIONS = [
    migrations.AddField(
        model_name="auditlog",
        name="actor_role",
        field=models.CharField(blank=True, default="", max_length=120),
    ),
    migrations.AddField(
        model_name="auditlog",
        name="after",
        field=models.JSONField(blank=True, default=dict),
    ),
    migrations.AddField(
        model_name="auditlog",
        name="before",
        field=models.JSONField(blank=True, default=dict),
    ),
    migrations.AddField(
        model_name="auditlog",
        name="correlation_id",
        field=models.UUIDField(blank=True, db_index=True, null=True),
    ),
    migrations.AddField(
        model_name="auditlog",
        name="event",
        field=models.CharField(blank=True, db_index=True, default="", max_length=80),
    ),
    migrations.AddField(
        model_name="auditlog",
        name="ip_address",
        field=models.GenericIPAddressField(blank=True, null=True),
    ),
    migrations.AddField(
        model_name="auditlog",
        name="object_id",
        field=models.CharField(blank=True, default="", max_length=40),
    ),
    migrations.AddField(
        model_name="auditlog",
        name="object_type",
        field=models.CharField(blank=True, default="", max_length=60),
    ),
    migrations.AddField(
        model_name="auditlog",
        name="severity",
        field=models.CharField(
            choices=[("info", "Info"), ("warning", "Warning"), ("critical", "Critical")],
            db_index=True,
            default="info",
            max_length=20,
        ),
    ),
    migrations.AddField(
        model_name="auditlog",
        name="user_agent",
        field=models.CharField(blank=True, default="", max_length=300),
    ),
    migrations.AddIndex(
        model_name="auditlog",
        index=models.Index(
            fields=["module", "created_at"], name="operations__module_a4aec1_idx"
        ),
    ),
    migrations.AddIndex(
        model_name="auditlog",
        index=models.Index(
            fields=["object_type", "object_id"], name="operations__object__ac169c_idx"
        ),
    ),
    migrations.AddIndex(
        model_name="auditlog",
        index=models.Index(
            fields=["event", "created_at"], name="operations__event_9624e0_idx"
        ),
    ),
]


class Migration(migrations.Migration):

    dependencies = [
        (
            "operations",
            "0005_material_is_non_standard_materialneed_item_type_and_more",
        ),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunPython(
                    ensure_auditlog_columns,
                    reverse_code=migrations.RunPython.noop,
                )
            ],
            state_operations=STATE_OPERATIONS,
        )
    ]
