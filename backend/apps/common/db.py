"""Engine-aware database helpers.

Two things live here: binding the tenant context to the PostgreSQL session so
row-level security can see it, and generating the RLS policies themselves from
a migration. Both are no-ops on SQLite, which is why the development database
leans entirely on the application-layer scoping in ``scoping.py``.
"""

from __future__ import annotations

from django.conf import settings
from django.db import connection, connections, migrations

# ── Session GUCs (Architecture §5, layer 1) ───────────────────────────────


def guc_enabled(alias: str = "default") -> bool:
    return bool(getattr(settings, "TENANT_GUC_ENABLED", False)) and (
        connections[alias].vendor == "postgresql"
    )


def bind_session_tenant(
    tenant_id: str | None,
    role: str | None,
    alias: str = "default",
    *,
    cross_tenant: bool = False,
) -> None:
    """Bind the tenant context to the database session with SET LOCAL.

    ``SET LOCAL`` is transaction-scoped, so a connection handed back to the
    pool never carries a stale tenant id into the next request. That property
    is the whole reason for using it rather than ``SET``, and it means the
    caller must already be inside a transaction — the middleware opens one.

    Three GUCs, because the policy has to tell three situations apart:

    ``app.tenant_id``   the tenant in view, if any.
    ``app.role_name``   the principal's role, which decides whether widening
                        is permitted at all.
    ``app.cross_tenant`` whether this unit of work has *deliberately* widened.

    Without the third, an operator's cross-tenant aggregate and a handler that
    simply forgot to bind a tenant look identical to the database, and the
    policy would have to permit both or refuse both. Refusing both breaks the
    console; permitting both removes the control. So the widening is explicit
    and the audited read path in ``cross_tenant_read`` is what sets it.
    """
    if not guc_enabled(alias):
        return

    with connections[alias].cursor() as cursor:
        # set_config rather than a literal SET LOCAL: the values are bound
        # parameters and cannot be injected through a crafted role name.
        cursor.execute(
            "SELECT set_config('app.tenant_id', %s, true), "
            "       set_config('app.role_name', %s, true), "
            "       set_config('app.cross_tenant', %s, true)",
            [
                str(tenant_id) if tenant_id else "",
                role or "",
                "on" if cross_tenant else "",
            ],
        )


def sync_principal_to_session(principal: object) -> None:
    """Principal-change listener registered by CommonConfig.ready().

    Only a principal that may legitimately span tenants is allowed to set the
    widening GUC, so the Python entitlement check and the database policy
    cannot drift apart.
    """
    if not guc_enabled():
        return

    tenant_id = getattr(principal, "tenant_id", None)
    role = getattr(principal, "role", None) or (
        "system" if getattr(principal, "is_system", False) else ""
    )
    widened = bool(getattr(principal, "cross_tenant", False)) and bool(
        getattr(principal, "may_span_tenants", lambda: False)()
    )
    bind_session_tenant(tenant_id, role, cross_tenant=widened)


def clear_session_tenant(alias: str = "default") -> None:
    if not guc_enabled(alias):
        return
    with connections[alias].cursor() as cursor:
        cursor.execute(
            "SELECT set_config('app.tenant_id', '', true), "
            "       set_config('app.role_name', '', true), "
            "       set_config('app.cross_tenant', '', true)"
        )


def current_session_tenant(alias: str = "default") -> str | None:
    """Read back what the database thinks the tenant is. Used by tests."""
    if not guc_enabled(alias):
        return None
    with connections[alias].cursor() as cursor:
        cursor.execute("SELECT nullif(current_setting('app.tenant_id', true), '')")
        row = cursor.fetchone()
    return row[0] if row else None


# ── Row-level security (Architecture §5, layer 2) ─────────────────────────

#: Roles that may read across tenants when a widened read is in force.
#: `system` covers scheduled work; the four operator roles are from §3.3.
_SPANNING_ROLES = "'super_admin','operator_admin','analyst','approver','system'"

_ENABLE_RLS = f"""
ALTER TABLE {{table}} ENABLE ROW LEVEL SECURITY;
ALTER TABLE {{table}} FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS tenant_isolation ON {{table}};
CREATE POLICY tenant_isolation ON {{table}}
  USING (
    tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid
    OR (
      -- The audited cross-tenant read path (Architecture §5). Requires both a
      -- deliberate widening and a role entitled to it, so an unbound query
      -- still returns zero rows: current_setting(..., true) is NULL when
      -- unset, the predicate is false, and nothing comes back.
      nullif(current_setting('app.cross_tenant', true), '') = 'on'
      AND current_setting('app.role_name', true) IN ({_SPANNING_ROLES})
    )
  )
  -- Writes are never widened. A cross-tenant read cannot become a
  -- cross-tenant write, which mirrors assert_tenant_write_allowed in Python.
  WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid);
"""

_DISABLE_RLS = """
DROP POLICY IF EXISTS tenant_isolation ON {table};
ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY;
ALTER TABLE {table} DISABLE ROW LEVEL SECURITY;
"""

_APPEND_ONLY = """
CREATE OR REPLACE FUNCTION bp_reject_mutation() RETURNS trigger AS $bp$
BEGIN
  RAISE EXCEPTION
    'Table % is append-only; % is not permitted (FR-AUD-02)',
    TG_TABLE_NAME, TG_OP
    USING ERRCODE = 'restrict_violation';
END;
$bp$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS bp_append_only ON {table};
CREATE TRIGGER bp_append_only
  BEFORE UPDATE OR DELETE ON {table}
  FOR EACH ROW EXECUTE FUNCTION bp_reject_mutation();

REVOKE UPDATE, DELETE, TRUNCATE ON {table} FROM PUBLIC;
"""

_DROP_APPEND_ONLY = "DROP TRIGGER IF EXISTS bp_append_only ON {table};"


class PostgresOnly(migrations.RunSQL):
    """RunSQL that silently does nothing on a non-PostgreSQL backend.

    Migrations have to be runnable on both engines: the development database
    is SQLite and the production database is PostgreSQL, and the migration
    history must be identical so that one is a faithful rehearsal of the
    other. Skipping is therefore a property of the operation rather than
    something each migration has to remember to guard.
    """

    def database_forwards(self, app_label, schema_editor, from_state, to_state):  # type: ignore[no-untyped-def]
        if schema_editor.connection.vendor != "postgresql":
            return
        super().database_forwards(app_label, schema_editor, from_state, to_state)

    def database_backwards(self, app_label, schema_editor, from_state, to_state):  # type: ignore[no-untyped-def]
        if schema_editor.connection.vendor != "postgresql":
            return
        super().database_backwards(app_label, schema_editor, from_state, to_state)


def enable_rls(*tables: str) -> list[PostgresOnly]:
    """Migration operations enabling tenant isolation on the given tables."""
    return [
        PostgresOnly(
            sql=_ENABLE_RLS.format(table=table),
            reverse_sql=_DISABLE_RLS.format(table=table),
        )
        for table in tables
    ]


def enforce_append_only(*tables: str) -> list[PostgresOnly]:
    """Migration operations making the given tables insert-only."""
    return [
        PostgresOnly(
            sql=_APPEND_ONLY.format(table=table),
            reverse_sql=_DROP_APPEND_ONLY.format(table=table),
        )
        for table in tables
    ]


def enable_extensions(*names: str) -> list[PostgresOnly]:
    """pg_trgm for fuzzy domain matching, pgvector for embeddings (ADR-003)."""
    return [
        PostgresOnly(
            sql=f'CREATE EXTENSION IF NOT EXISTS "{name}";',
            reverse_sql=f'DROP EXTENSION IF EXISTS "{name}";',
        )
        for name in names
    ]


def supports(feature: str) -> bool:
    """Whether the current connection supports a PostgreSQL-only feature.

    Call sites use this to pick a real implementation or a portable fallback:
    trigram similarity degrades to a LIKE scan, and vector search degrades to
    an in-Python cosine over a bounded candidate set. Both are correct and
    slower, which is the right trade for a development database.
    """
    if connection.vendor != "postgresql":
        return False
    return feature in {"trigram", "vector", "rls", "fts", "partitioning", "jsonb"}
