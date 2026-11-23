"""The audit trail — FR-AUD-01…06 and AC-M1-10.

AC-M1-10 has two halves: "the audit log shows every action taken during the
demonstration", and "an attempt to modify an audit row is rejected by the
database". On PostgreSQL the second is a trigger; on SQLite it is the Python
guard on :class:`AppendOnlyModel`. Both are tested, the trigger only where it
exists.

The hash-chain tests are the ones worth reading. A chain can detect an edited
row and a removed middle row by itself; it cannot detect rows removed from the
*end*, which is why the head index and hash are stored separately — and
``test_truncation_is_detected`` is what proves that separate store is doing
something.
"""

from __future__ import annotations

from contextlib import contextmanager

import pytest
from django.db import connection

from apps.audit.models import AuditChain, AuditEvent
from apps.audit.services import record, record_human_decision, record_timeout_action, verify_chain
from apps.common.context import system_context, tenant_context

pytestmark = pytest.mark.django_db


def _baseline(scope: str) -> int:
    """Records already on a chain before a test writes its own.

    The fixtures create tenants, set lifecycles and record brand
    authorisations, and every one of those is audited — as it should be.
    Tests therefore count relative to a baseline rather than assuming an
    empty chain, which would make them assert on fixture detail.
    """
    return AuditEvent.objects.filter(chain_scope=scope).count()


def _write(n: int, tenant=None):
    for index in range(n):
        record(
            category="case",
            action=f"test.action_{index}",
            action_ar="إجراء اختبار",
            object_type="case",
            object_id=f"obj-{index}",
            tenant_id=str(tenant.pk) if tenant else None,
            after=f"value {index}",
        )


# ── Tamper helpers ────────────────────────────────────────────────────────
#
# These deliberately defeat the append-only protection, which is the only way
# to test that tampering is *detectable*. In production the trigger refuses
# the write outright (see test_database_rejects_update); here the trigger is
# stood down so the chain verifier has something to find.
#
# The changes go through queryset methods rather than raw SQL, because a
# UUIDField is stored as 32 hex characters without dashes on SQLite and as a
# native uuid on PostgreSQL — raw SQL with ``str(pk)`` matches nothing on the
# former, which is a silently passing test rather than a failing one.


@contextmanager
def _append_only_stood_down():
    on_postgres = connection.vendor == "postgresql"
    if on_postgres:
        with connection.cursor() as cursor:
            cursor.execute("ALTER TABLE audit_auditevent DISABLE TRIGGER bp_append_only")
    try:
        yield
    finally:
        if on_postgres:
            with connection.cursor() as cursor:
                cursor.execute(
                    "ALTER TABLE audit_auditevent ENABLE TRIGGER bp_append_only"
                )


def _tamper(row, **changes):
    """Edit a stored audit row behind the platform's back."""
    with _append_only_stood_down():
        updated = AuditEvent.objects.filter(pk=row.pk).update(**changes)
    assert updated == 1, "tamper did not match the row it was aimed at"


def _excise(row):
    """Remove a stored audit row behind the platform's back."""
    with _append_only_stood_down():
        deleted, _ = AuditEvent.objects.filter(pk=row.pk).delete()
    assert deleted == 1, "excision did not match the row it was aimed at"


# ── Chain integrity (FR-AUD-04) ───────────────────────────────────────────


def test_chain_verifies_when_untouched(tenant_a):
    scope = str(tenant_a.pk)
    before = _baseline(scope)

    with tenant_context(scope):
        _write(5, tenant_a)

    result = verify_chain(scope)
    assert result.verified
    assert result.records == before + 5
    assert result.problem == ""


def test_chain_indices_are_sequential_and_linked(tenant_a):
    scope = str(tenant_a.pk)
    with tenant_context(scope):
        _write(4, tenant_a)

    rows = list(
        AuditEvent.objects.filter(chain_scope=scope).order_by("chain_index")
    )
    # Contiguous from one, whatever the fixtures wrote first.
    assert [r.chain_index for r in rows] == list(range(1, len(rows) + 1))
    assert rows[0].prev_hash == ""
    for earlier, later in zip(rows[:-1], rows[1:], strict=True):
        assert later.prev_hash == earlier.sha256


def test_edited_content_breaks_verification(tenant_a):
    """A changed value no longer matches its stored hash."""
    with tenant_context(str(tenant_a.pk)):
        _write(4, tenant_a)

    # Written with a raw UPDATE, because the model refuses it — which is the
    # behaviour the next test covers. Here the question is whether an edit
    # that *did* happen is detectable.
    target = (
        AuditEvent.objects.filter(chain_scope=str(tenant_a.pk))
        .order_by("chain_index")
        .last()
    )
    _tamper(target, after="tampered")

    result = verify_chain(str(tenant_a.pk))
    assert not result.verified
    assert result.first_bad_index == target.chain_index
    assert "does not match its stored hash" in result.problem


def test_removed_middle_record_breaks_verification(tenant_a):
    with tenant_context(str(tenant_a.pk)):
        _write(5, tenant_a)

    rows = list(
        AuditEvent.objects.filter(chain_scope=str(tenant_a.pk)).order_by(
            "chain_index"
        )
    )
    middle = rows[len(rows) // 2]
    _excise(middle)

    result = verify_chain(str(tenant_a.pk))
    assert not result.verified
    assert "a record is missing" in result.problem


def test_truncation_is_detected(tenant_a):
    """Rows removed from the end — the one case a chain alone cannot see.

    Every remaining link still verifies against its predecessor, so without
    the separately stored head the chain would report itself clean. This is
    why :class:`AuditChain` exists.
    """
    with tenant_context(str(tenant_a.pk)):
        _write(5, tenant_a)

    last = (
        AuditEvent.objects.filter(chain_scope=str(tenant_a.pk))
        .order_by("chain_index")
        .last()
    )
    head_index = last.chain_index
    _excise(last)

    chain = AuditChain.objects.get(scope_key=str(tenant_a.pk))
    assert chain.head_index == head_index  # the head still remembers

    result = verify_chain(str(tenant_a.pk))
    assert not result.verified
    assert "removed from the end" in result.problem


def test_chains_are_per_tenant(tenant_a, tenant_b):
    """FR-AUD-04 — a per-tenant chain, so one tenant's writes do not
    interleave with another's and break their indices."""
    base_a = _baseline(str(tenant_a.pk))
    base_b = _baseline(str(tenant_b.pk))

    with tenant_context(str(tenant_a.pk)):
        _write(3, tenant_a)
    with tenant_context(str(tenant_b.pk)):
        _write(2, tenant_b)
    with tenant_context(str(tenant_a.pk)):
        _write(2, tenant_a)

    # Interleaved writes do not interfere: each chain counts only its own.
    assert verify_chain(str(tenant_a.pk)).records == base_a + 5
    assert verify_chain(str(tenant_b.pk)).records == base_b + 2
    assert verify_chain(str(tenant_a.pk)).verified
    assert verify_chain(str(tenant_b.pk)).verified


def test_operator_level_events_use_their_own_chain():
    """A failed sign-in belongs to no tenant and still needs a chain."""
    before = _baseline(AuditChain.GLOBAL_SCOPE)

    with system_context("test"):
        _write(3, None)

    result = verify_chain(AuditChain.GLOBAL_SCOPE)
    assert result.verified
    assert result.records == before + 3


# ── Append-only (FR-AUD-02, AC-M1-10) ─────────────────────────────────────


def test_model_refuses_update(tenant_a):
    with tenant_context(str(tenant_a.pk)):
        _write(1, tenant_a)

    row = AuditEvent.objects.filter(action__startswith="test.").first()
    row.after = "changed"
    with pytest.raises(PermissionError, match="append-only"):
        row.save()


def test_model_refuses_delete(tenant_a):
    with tenant_context(str(tenant_a.pk)):
        _write(1, tenant_a)

    row = AuditEvent.objects.filter(action__startswith="test.").first()
    with pytest.raises(PermissionError, match="append-only"):
        row.delete()


@pytest.mark.skipif(
    connection.vendor != "postgresql", reason="trigger enforcement is PostgreSQL only"
)
def test_database_rejects_update(tenant_a):
    """AC-M1-10, verbatim: rejected *by the database*.

    The specification is explicit that application convention is not
    sufficient, so this test bypasses the ORM entirely.
    """
    from django.db.utils import InternalError, ProgrammingError

    with tenant_context(str(tenant_a.pk)):
        _write(1, tenant_a)

    row = AuditEvent.objects.filter(action__startswith="test.").first()
    with pytest.raises((InternalError, ProgrammingError)):
        AuditEvent.objects.filter(pk=row.pk).update(after="x")


@pytest.mark.skipif(
    connection.vendor != "postgresql", reason="trigger enforcement is PostgreSQL only"
)
def test_database_rejects_delete(tenant_a):
    from django.db.utils import InternalError, ProgrammingError

    with tenant_context(str(tenant_a.pk)):
        _write(1, tenant_a)

    row = AuditEvent.objects.filter(action__startswith="test.").first()
    with pytest.raises((InternalError, ProgrammingError)):
        AuditEvent.objects.filter(pk=row.pk).delete()


# ── Attribution (FR-AUD-03) ───────────────────────────────────────────────


def test_actor_comes_from_the_principal_not_the_caller(analyst, acting, tenant_a):
    """A call site cannot attribute an action to somebody else."""
    with acting(analyst, tenant_a):
        record(
            category="case",
            action="test.attribution",
            object_type="case",
            object_id="x",
        )

    row = AuditEvent.objects.get(action="test.attribution")
    assert row.actor_type == "user"
    assert row.actor_id == str(analyst.pk)
    assert row.actor_label == analyst.name
    assert row.actor_role == analyst.role


def test_correlation_id_is_carried(analyst, acting, tenant_a):
    with acting(analyst, tenant_a):
        record(category="case", action="test.correlated", object_type="case", object_id="x")

    assert (
        AuditEvent.objects.get(action="test.correlated").correlation_id == "test"
    )


def test_before_and_after_are_stored_verbatim(tenant_a):
    """The audit log never re-formats a stored value."""
    with tenant_context(str(tenant_a.pk)):
        record(
            category="config",
            action="test.verbatim",
            object_type="tenant",
            object_id="x",
            before="  spaced  ",
            after="ARABIC: تجربة",
        )

    row = AuditEvent.objects.get(action="test.verbatim")
    assert row.before == "  spaced  "
    assert row.after == "ARABIC: تجربة"


# ── Human versus automatic (FR-AUD-05, FR-ESC-06) ─────────────────────────


def test_timeout_action_is_never_a_human_approval(tenant_a):
    """FR-ESC-06 — the distinction survives filtering.

    ``decision`` is a column, not a substring of ``action``, so it cannot be
    lost to a wording change and it can be queried directly — which is how a
    compliance reviewer asks for "everything the platform did on its own".
    """
    with tenant_context(str(tenant_a.pk)):
        record_timeout_action(
            category="escalation",
            action="escalation.acted_on_timeout",
            object_type="escalation",
            object_id="e1",
        )
        record_human_decision(
            category="escalation",
            action="escalation.approved",
            object_type="escalation",
            object_id="e2",
        )

    automatic = AuditEvent.objects.get(object_id="e1")
    human = AuditEvent.objects.get(object_id="e2")

    assert automatic.decision == "acted_on_timeout"
    assert human.decision == "human_approved"
    assert automatic.decision != human.decision

    # And the two are separable by query.
    assert AuditEvent.objects.filter(decision="acted_on_timeout").count() == 1


def test_timeout_actions_query_returns_only_automatic(tenant_a, super_admin, acting):
    from apps.audit.queries import timeout_actions

    with tenant_context(str(tenant_a.pk)):
        record_timeout_action(
            category="escalation",
            action="escalation.acted_on_timeout",
            object_type="escalation",
            object_id="e1",
        )
        record_human_decision(
            category="escalation",
            action="escalation.approved",
            object_type="escalation",
            object_id="e2",
        )

    with acting(super_admin, tenant_a):
        rows = timeout_actions(tenant_id=str(tenant_a.pk))

    assert [r["objectId"] for r in rows] == ["e1"]


# ── Read authorisation ────────────────────────────────────────────────────


def test_analyst_cannot_read_the_audit_trail(analyst, acting, tenant_a):
    """§3.3 gives audit.view to super_admin, operator_admin and client_admin
    only — an analyst's own case work is audited, not readable by them."""
    from apps.audit.queries import search
    from apps.common.errors import PermissionDenied

    with tenant_context(str(tenant_a.pk)):
        _write(2, tenant_a)

    with acting(analyst, tenant_a), pytest.raises(PermissionDenied):
        search()


def test_client_admin_sees_only_own_tenant_access_events(
    client_admin_a, acting, tenant_a, tenant_b
):
    """§3.3 says "own Tenant access events", not the whole trail.

    A client has no business reading another client's records, and no
    business reading the operator's internal case work either.
    """
    from apps.audit.queries import search

    with tenant_context(str(tenant_a.pk)):
        record(
            category="data_access",
            action="export.downloaded",
            object_type="export",
            object_id="visible",
            tenant_id=str(tenant_a.pk),
        )
        record(
            category="config",
            action="scoring_rule.updated",
            object_type="rule",
            object_id="hidden-config",
            tenant_id=str(tenant_a.pk),
        )
    with tenant_context(str(tenant_b.pk)):
        record(
            category="data_access",
            action="export.downloaded",
            object_type="export",
            object_id="hidden-other-tenant",
            tenant_id=str(tenant_b.pk),
        )

    with acting(client_admin_a):
        ids = {row["objectId"] for row in search()}

    assert "visible" in ids
    assert "hidden-config" not in ids
    assert "hidden-other-tenant" not in ids


def test_super_admin_sees_everything(super_admin, acting, tenant_a, tenant_b):
    from apps.audit.queries import search

    with tenant_context(str(tenant_a.pk)):
        _write(2, tenant_a)
    with tenant_context(str(tenant_b.pk)):
        _write(2, tenant_b)
    with system_context("test"):
        _write(1, None)

    with acting(super_admin, cross_tenant=True):
        rows = search(limit=500)

    # Everything: the operator chain and both tenants.
    scopes = {row["tenantId"] for row in rows}
    assert None in scopes
    assert str(tenant_a.pk) in scopes
    assert str(tenant_b.pk) in scopes


# ── Resilience ────────────────────────────────────────────────────────────


def test_audit_failure_does_not_fail_the_action(tenant_a, monkeypatch, caplog):
    """A full audit disk must not take the platform down.

    The trade is deliberate and stated in the service docstring: a failure is
    logged loudly with its payload and the integrity sweep reports the gap,
    rather than rolling back the business action it was describing.
    """
    import logging

    import apps.audit.services as audit_services

    def boom(**_kwargs):
        raise RuntimeError("disk full")

    monkeypatch.setattr(audit_services, "_append", boom)
    # The test settings pin the root logger to CRITICAL, so the ERROR record
    # would be dropped before a handler saw it.
    caplog.set_level(logging.ERROR, logger="apps.audit.services")

    with tenant_context(str(tenant_a.pk)):
        result = audit_services.record(
            category="case", action="test.resilient", object_type="case", object_id="x"
        )

    assert result is None
    assert "audit write failed" in caplog.text


# ── Integrity sweep (FR-AUD-06) ───────────────────────────────────────────


def test_integrity_run_records_and_signs(tenant_a, evidence_a):
    from apps.audit.services import run_integrity_check

    with system_context("test"):
        run = run_integrity_check()

    assert run.passed
    assert run.audit_records > 0
    assert run.evidence_objects == len(evidence_a)
    assert run.chains >= 1
    assert len(run.signed_report_sha) == 64


def test_integrity_run_reports_a_broken_chain(tenant_a):
    from apps.audit.services import run_integrity_check

    with tenant_context(str(tenant_a.pk)):
        _write(3, tenant_a)

    target = AuditEvent.objects.filter(action__startswith="test.").first()
    _tamper(target, after="x")

    with system_context("test"):
        run = run_integrity_check()

    assert not run.passed
    assert run.mismatches >= 1
    assert any(f.get("kind") == "evidence_chain" or "scope" in f for f in run.findings)
