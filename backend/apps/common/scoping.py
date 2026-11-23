"""Application-layer tenant scoping — the portable half of FR-TEN-03.

In production this sits on top of PostgreSQL row-level security, which is the
primary control (D-05, Architecture §5 layer 2). On SQLite, where there is no
RLS, it is the only control, so it is written to fail closed in exactly the
way the RLS policy does:

    current_setting('app.tenant_id', true) IS NULL  ->  predicate false
                                                    ->  zero rows

The manager mirrors that. No bound tenant and no explicit cross-tenant read
means ``none()``, not an unfiltered queryset. Every tenant-scoped model uses
it as its default manager, so the failure mode of a forgotten filter is an
empty screen — which gets noticed and fixed — rather than one tenant seeing
another's findings, which does not.

Narrowing happens in the manager rather than at evaluation time, so it is
applied once, up front, and therefore also covers ``count()``, ``exists()``,
``aggregate()``, ``update()`` and ``delete()`` — all of which bypass the
queryset result cache and would slip through an evaluation-time hook.

Two escape hatches exist, both awkward to type on purpose and both greppable:

``Model.objects.unscoped()``
    Starts from an unnarrowed queryset. Refuses unless the principal may span
    tenants, so it cannot widen a portal request.

``Model.unsafe``
    A plain manager with no scoping. For migrations, the seed command and test
    setup. Never reachable from a request handler.
"""

from __future__ import annotations

from django.db import models

from .context import current_principal


class TenantScopingError(RuntimeError):
    """Raised when a query or write would cross a tenant boundary it may not."""


class TenantScopedQuerySet(models.QuerySet):
    """Queryset helpers available on both the scoped and unscoped paths."""

    def for_tenant(self, tenant_id: str) -> models.QuerySet:
        return self.filter(tenant_id=str(tenant_id))

    def for_tenants(self, tenant_ids: list[str]) -> models.QuerySet:
        return self.filter(tenant_id__in=[str(t) for t in tenant_ids])


class TenantScopedManager(models.Manager.from_queryset(TenantScopedQuerySet)):  # type: ignore[misc]
    """Default manager for every tenant-scoped model.

    ``get_queryset`` reads the principal at access time, which is the right
    moment: a manager is touched once per query, so a context bound by
    middleware or by ``tenant_context()`` is always the one in force.
    """

    use_in_migrations = False

    def get_queryset(self) -> models.QuerySet:
        qs = super().get_queryset()
        principal = current_principal()

        if principal.tenant_id is not None:
            return qs.filter(tenant_id=principal.tenant_id)

        # No tenant bound. Widen only when the caller asked for it *and* is
        # entitled to it; otherwise fail closed, as the RLS predicate does.
        if principal.cross_tenant and principal.may_span_tenants():
            return qs

        return qs.none()

    def unscoped(self) -> models.QuerySet:
        """Every tenant's rows, for an operator or system principal only."""
        principal = current_principal()
        if not principal.may_span_tenants():
            raise TenantScopingError(
                f"Principal with role {principal.role!r} (scope {principal.scope!r}) "
                "may not query across tenants"
            )
        return super().get_queryset()

    def for_tenant(self, tenant_id: str) -> models.QuerySet:
        """One named tenant's rows.

        Naming the tenant already bound to the request needs no entitlement —
        it is the same scope, written explicitly. Only naming a *different*
        tenant is a cross-tenant act, and that is what the entitlement check
        is for.

        The distinction matters: without it, ordinary tenant-scoped code that
        happens to pass its own tenant id (the detection pipeline does, all
        over) would need operator privileges to read its own rows, and the
        natural fix would be to hand every worker a privileged principal.
        """
        requested = str(tenant_id)
        bound = current_principal().tenant_id

        if bound is not None and requested == str(bound):
            return super().get_queryset().filter(tenant_id=requested)

        return self.unscoped().filter(tenant_id=requested)


def assert_tenant_write_allowed(tenant_id: str | None) -> None:
    """Guard a write against the bound tenant.

    The PostgreSQL policy carries ``WITH CHECK``, which rejects an INSERT or
    UPDATE whose ``tenant_id`` does not match the session's. This is the same
    rule in Python, so the rejection also happens on SQLite — and with a
    message that says what went wrong, which the database error does not.
    """
    principal = current_principal()
    bound = principal.tenant_id

    if bound is None:
        if principal.may_span_tenants():
            return
        raise TenantScopingError(
            "Refusing to write a tenant-scoped row with no tenant context bound"
        )

    if tenant_id is not None and str(tenant_id) != str(bound):
        raise TenantScopingError(
            f"Refusing to write a row for tenant {tenant_id} while tenant "
            f"{bound} is bound to the request"
        )
