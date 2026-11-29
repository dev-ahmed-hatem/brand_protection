"""Tenant isolation — AC-M1-08 and FR-TEN-02/03.

The acceptance criterion is in two halves and both are tested here:

* "A user authenticated for Tenant A cannot retrieve any Tenant B record
  through the UI or the API."
* "A direct database query without tenant context returns zero rows."

On PostgreSQL the second is enforced by row-level security; on SQLite it is
enforced by the application-layer scoping, which is written to fail the same
way. The tests below exercise the portable layer on either engine, and
``test_rls_policies_exist`` runs only on PostgreSQL.
"""

from __future__ import annotations

import pytest
from django.db import connection

from apps.cases.models import Case
from apps.common.context import cross_tenant_read, system_context, tenant_context
from apps.common.scoping import TenantScopingError

pytestmark = pytest.mark.django_db


def _security_migration():
    """The security migration module.

    Imported by path because ``0001_security`` is not a valid Python
    identifier, so a plain import statement cannot name it.
    """
    import importlib

    return importlib.import_module("apps.common.migrations.0001_security")


# ── The zero-rows guarantee ───────────────────────────────────────────────


def test_unbound_context_returns_zero_rows(case_a, case_b):
    """No tenant bound, no entitlement: nothing comes back.

    This is the portable half of AC-M1-08. It is the single most important
    assertion in the suite: the failure mode of a handler that forgets to
    bind a tenant must be an empty screen, not another client's data.
    """
    assert Case.objects.count() == 0
    assert list(Case.objects.all()) == []
    assert Case.objects.filter(pk=case_a.pk).first() is None
    assert not Case.objects.exists()


def test_unbound_aggregates_also_return_nothing(case_a, case_b):
    """Narrowing happens in the manager, so it covers more than list reads.

    An evaluation-time hook would leave ``count()``, ``exists()``,
    ``aggregate()``, ``update()`` and ``delete()`` unscoped — which is
    precisely the set an attacker or a buggy handler would reach for.
    """
    from django.db.models import Count

    assert Case.objects.aggregate(n=Count("id"))["n"] == 0
    assert Case.objects.update(severity="low") == 0
    assert Case.objects.all().delete()[0] == 0

    # The rows are untouched, because the queryset matched nothing.
    assert Case.unsafe.count() == 2


def test_bound_tenant_sees_only_its_own(tenant_a, tenant_b, case_a, case_b):
    with tenant_context(str(tenant_a.pk)):
        assert [c.pk for c in Case.objects.all()] == [case_a.pk]
        assert Case.objects.filter(pk=case_b.pk).first() is None

    with tenant_context(str(tenant_b.pk)):
        assert [c.pk for c in Case.objects.all()] == [case_b.pk]
        assert Case.objects.filter(pk=case_a.pk).first() is None


def test_context_restores_on_exit(tenant_a, case_a, case_b):
    """A widened or narrowed scope must not leak past its block."""
    with system_context("test"):
        with tenant_context(str(tenant_a.pk)):
            assert Case.objects.count() == 1
        # Back to the system principal, which spans tenants.
        assert Case.objects.count() == 2

    # And outside the system context, nothing again.
    assert Case.objects.count() == 0


# ── Entitlement to widen ──────────────────────────────────────────────────


def test_operator_may_widen_with_an_audited_read(
    analyst, acting, case_a, case_b
):
    with acting(analyst), cross_tenant_read("operator dashboard"):
        assert Case.objects.count() == 2


def test_tenant_user_cannot_widen(client_admin_a, acting, case_a, case_b):
    """AC-M2-06 — a portal user cannot reach another tenant.

    Refused rather than merely unused: ``cross_tenant_read`` raises for a
    tenant-scoped principal, so a handler that called it by mistake fails
    loudly instead of silently returning everything.
    """
    with (
        acting(client_admin_a),
        pytest.raises(PermissionError),
        cross_tenant_read("attempted widening"),
    ):
        pass


def test_tenant_user_sees_only_own_tenant(client_admin_a, acting, case_a, case_b):
    with acting(client_admin_a):
        assert [c.pk for c in Case.objects.all()] == [case_a.pk]


def test_unscoped_refused_for_tenant_principal(client_admin_a, acting, case_a):
    with acting(client_admin_a), pytest.raises(TenantScopingError):
        Case.objects.unscoped()


def test_unscoped_permitted_for_operator(analyst, acting, case_a, case_b):
    with acting(analyst):
        assert Case.objects.unscoped().count() == 2


def test_agent_principal_cannot_span_tenants(tenant_a, case_a, case_b):
    """FR-RBAC-03 — an agent is scoped to one tenant for one task."""
    from apps.common.context import agent_context

    with agent_context(str(tenant_a.pk), "triage_agent"):
        assert [c.pk for c in Case.objects.all()] == [case_a.pk]
        with pytest.raises(PermissionError), cross_tenant_read("agent attempting to widen"):
            pass


# ── Writes ────────────────────────────────────────────────────────────────


def test_write_for_another_tenant_is_refused(tenant_a, tenant_b):
    """The Python mirror of the RLS ``WITH CHECK`` clause.

    A cross-tenant read never becomes a cross-tenant write, on either engine.
    """
    from apps.cases.services import identity_key

    with tenant_context(str(tenant_a.pk)), pytest.raises(TenantScopingError):
        Case.objects.create(
            tenant=tenant_b,
            ref="BP-2026-9999",
            identity_key=identity_key(
                asset_type="domain", normalised_identifier="smuggled.com"
            ),
            identifier="smuggled.com",
            severity="low",
            abuse_type="typosquat",
            hosting_state="parked",
            source="manual",
        )


def test_write_with_no_context_is_refused_for_tenant_principal(
    tenant_a, client_admin_a, acting
):
    from apps.cases.models import CaseComment

    # A tenant principal always has its tenant bound, so the refusal here is
    # about the mismatch rather than the absence.
    with acting(client_admin_a), pytest.raises(TenantScopingError):
        CaseComment.objects.create(
            tenant_id=str(__import__("uuid").uuid4()),
            case_id=None,
            author_label="nobody",
            body="x",
        )


# ── Coverage of the boundary ──────────────────────────────────────────────


def test_every_tenant_scoped_model_is_under_rls():
    """Adding a tenant-scoped model without protecting it fails here.

    The set of tables under row-level security is a security boundary, and a
    boundary nobody checks is one that silently stops covering new tables.
    """
    from django.apps import apps as django_apps

    from apps.common.models import TenantScopedModel

    declared = set(_security_migration().TENANT_TABLES)
    missing: list[str] = []

    for model in django_apps.get_models():
        if not issubclass(model, TenantScopedModel):
            continue
        table = model._meta.db_table
        if table not in declared:
            missing.append(table)

    assert not missing, (
        "These tenant-scoped tables are not listed in TENANT_TABLES in "
        f"apps/common/migrations/0001_security.py: {sorted(missing)}. "
        "Add them, or they will have no row-level security in production."
    )


def test_every_tenant_scoped_model_uses_the_scoped_manager():
    from django.apps import apps as django_apps

    from apps.common.models import TenantScopedModel
    from apps.common.scoping import TenantScopedManager

    wrong: list[str] = []
    for model in django_apps.get_models():
        if not issubclass(model, TenantScopedModel):
            continue
        if not isinstance(model._default_manager, TenantScopedManager):
            wrong.append(model._meta.label)

    assert not wrong, f"These models do not default to the scoped manager: {wrong}"


# ── PostgreSQL only ───────────────────────────────────────────────────────


@pytest.mark.skipif(
    connection.vendor != "postgresql", reason="row-level security is PostgreSQL only"
)
def test_rls_policies_exist():
    """The policies the migration declares are actually on the tables."""
    tables = _security_migration().TENANT_TABLES

    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT tablename FROM pg_policies WHERE policyname = 'tenant_isolation'"
        )
        protected = {row[0] for row in cursor.fetchall()}

    assert set(tables) <= protected, (
        f"Missing RLS policies on: {sorted(set(tables) - protected)}"
    )


@pytest.mark.skipif(
    connection.vendor != "postgresql", reason="row-level security is PostgreSQL only"
)
def test_raw_query_without_guc_returns_zero_rows(case_a, case_b):
    """The database half of AC-M1-08, verbatim.

    A raw SQL query with no tenant context set must return nothing — not
    because the ORM filtered it, but because the policy predicate is false.
    """
    from apps.common.db import clear_session_tenant

    clear_session_tenant()
    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM cases_case")
        assert cursor.fetchone()[0] == 0


# ── What a task leaves behind ──────────────────────────────────
#
# ``task_prerun`` unbinds the principal so a task that forgets to set its own
# tenant context sees zero rows instead of inheriting a previous task's. Both
# halves of that matter, and the second one is easy to lose: with
# ``CELERY_TASK_ALWAYS_EAGER`` — development, the seed command and this whole
# suite — a task runs inline on the caller's stack, so an unbind that is never
# undone takes the *caller's* context with it. The symptom was a scan whose
# later writes were refused for having no tenant bound, a long way from the
# signal handler that fired a delivery task in the middle of it.


@pytest.mark.django_db
def test_a_task_starts_with_nothing_bound(tenant_a):
    """The guarantee itself: a task inherits no caller's tenant."""
    from config.celery import app

    seen = {}

    @app.task(name="test.records_bound_principal")
    def records() -> None:
        from apps.common.context import current_principal

        seen["inside"] = current_principal()

    with system_context("test"), tenant_context(str(tenant_a.pk)):
        records.delay()

    assert seen["inside"].tenant_id is None
    assert not seen["inside"].is_authenticated


@pytest.mark.django_db
def test_the_callers_context_survives_an_eager_task(tenant_a, case_a):
    """An eager task must be transparent to whoever ran it.

    Written as a read rather than as an assertion about the principal, because
    the failure it guards against was not "the principal looks wrong" — it was
    every subsequent query in a long operation silently returning nothing.
    """
    from config.celery import app

    @app.task(name="test.does_nothing")
    def nothing() -> None:
        return None

    with system_context("test"), tenant_context(str(tenant_a.pk)):
        assert Case.objects.count() == 1

        nothing.delay()

        assert Case.objects.count() == 1, "the task unbound its caller's tenant"
        assert Case.objects.filter(pk=case_a.pk).exists()


@pytest.mark.django_db
def test_nested_eager_tasks_restore_one_level_at_a_time(tenant_a):
    """A task that enqueues another runs it inline, inside its own pair.

    So the tokens cannot live in a single slot: the inner task's restore has
    to return to the outer task's context, not to the original caller's.
    """
    from config.celery import app

    seen = {}

    @app.task(name="test.inner")
    def inner() -> None:
        return None

    @app.task(name="test.outer")
    def outer() -> None:
        from apps.common.context import current_principal
        from apps.common.context import tenant_context as tc

        with tc(str(tenant_a.pk)):
            inner.delay()
            seen["after_inner"] = current_principal().tenant_id

    with system_context("test"):
        outer.delay()

    assert seen["after_inner"] == str(tenant_a.pk)
