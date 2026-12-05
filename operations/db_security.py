from __future__ import annotations

from django.db import connection, transaction

PUBLIC_SCHEMA = "public"
API_ROLES = ("anon", "authenticated")
LOCK_TIMEOUT = "5s"


def _quote(identifier):
    return connection.ops.quote_name(identifier)


def _existing_roles(cursor, roles):
    cursor.execute(
        "select rolname from pg_roles where rolname = any(%s)",
        [list(roles)],
    )
    return [row[0] for row in cursor.fetchall()]


def public_tables(cursor, only_unsecured=False):
    query = """
        select c.relname
        from pg_class c
        join pg_namespace n on n.oid = c.relnamespace
        where n.nspname = %s and c.relkind = 'r'
    """
    if only_unsecured:
        query += " and not c.relrowsecurity"
    query += " order by c.relname"
    cursor.execute(query, [PUBLIC_SCHEMA])
    return [row[0] for row in cursor.fetchall()]


def harden_public_schema(sender=None, app_config=None, **kwargs):
    if connection.vendor != "postgresql":
        return

    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("set local lock_timeout = '%s'" % LOCK_TIMEOUT)
            for table in public_tables(cursor, only_unsecured=True):
                cursor.execute(
                    "alter table %s.%s enable row level security"
                    % (_quote(PUBLIC_SCHEMA), _quote(table))
                )

            roles = _existing_roles(cursor, API_ROLES)
            if not roles:
                return

            role_list = ", ".join(_quote(role) for role in roles)
            cursor.execute(
                "revoke all privileges on all tables in schema %s from %s"
                % (_quote(PUBLIC_SCHEMA), role_list)
            )
            cursor.execute(
                "revoke all privileges on all sequences in schema %s from %s"
                % (_quote(PUBLIC_SCHEMA), role_list)
            )
            cursor.execute(
                "alter default privileges in schema %s "
                "revoke all on tables from %s"
                % (_quote(PUBLIC_SCHEMA), role_list)
            )
            cursor.execute(
                "alter default privileges in schema %s "
                "revoke all on sequences from %s"
                % (_quote(PUBLIC_SCHEMA), role_list)
            )
