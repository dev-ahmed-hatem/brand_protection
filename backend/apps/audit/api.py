"""Audit and integrity endpoints (FR-ADM-12, FR-AUD-06)."""

from __future__ import annotations

from typing import Any

from django.http import HttpRequest
from ninja import Query

from apps.accounts.permissions import require
from apps.common.auth import operator_scope, session_auth
from apps.common.schemas import CamelRouter, CamelSchema

from . import queries, services

audit_router = CamelRouter(auth=session_auth)


class AuditFilters(CamelSchema):
    """Mirrors AuditFilters in frontend/src/lib/data.ts."""

    tenant_id: str | None = None
    categories: list[str] | None = None
    actor_kinds: list[str] | None = None
    object_type: str | None = None
    object_id: str | None = None
    correlation_id: str | None = None
    decision: str | None = None
    q: str | None = None
    limit: int = 200
    offset: int = 0


class IntegrityRunOut(CamelSchema):
    id: str
    ran_at: Any
    next_due_at: Any = None
    evidence_objects: int
    audit_records: int
    chains: int
    mismatches: int
    signed_report_sha: str
    passed: bool
    duration_seconds: float
    findings: list[dict[str, Any]] = []


@audit_router.get("", response=list[dict])
def list_entries(request: HttpRequest, filters: AuditFilters = Query(...)):  # type: ignore[no-untyped-def]
    require("audit.view")

    with operator_scope(request, filters.tenant_id, reason="audit trail review"):
        return queries.search(
            tenant_id=filters.tenant_id,
            categories=filters.categories,
            actor_kinds=filters.actor_kinds,
            object_type=filters.object_type,
            object_id=filters.object_id,
            correlation_id=filters.correlation_id,
            decision=filters.decision,
            q=filters.q,
            limit=min(filters.limit, 500),
            offset=filters.offset,
        )


@audit_router.get("/categories", response=list[dict])
def categories(request: HttpRequest, tenant: str | None = None):  # type: ignore[no-untyped-def]
    require("audit.view")
    with operator_scope(request, tenant, reason="audit category counts"):
        return queries.category_counts(tenant_id=tenant)


@audit_router.get("/timeout-actions", response=list[dict])
def timeout_actions(request: HttpRequest, tenant: str | None = None):  # type: ignore[no-untyped-def]
    """Everything the platform did on a timer rather than on a decision.

    Surfaced as its own endpoint because FR-ESC-06 and FR-AUD-05 both turn on
    this distinction being visible, and a compliance reviewer asks for this
    set by name.
    """
    require("audit.view")
    with operator_scope(request, tenant, reason="automatic action review"):
        return queries.timeout_actions(tenant_id=tenant)


@audit_router.get("/integrity", response=IntegrityRunOut | None)
def latest_integrity(request: HttpRequest):  # type: ignore[no-untyped-def]
    require("audit.view")
    run = services.latest_integrity_run()
    if run is None:
        return None
    return _integrity_out(run)


@audit_router.post("/integrity/run", response=IntegrityRunOut)
def run_integrity(request: HttpRequest):  # type: ignore[no-untyped-def]
    """Verify every audit chain and every evidence object (FR-AUD-06).

    Restricted to a super_admin: it reads across every tenant by design, and
    it is the one operation whose output is a compliance artefact.
    """
    require("platform.configure")

    from apps.common.context import cross_tenant_read

    with cross_tenant_read("integrity verification"):
        return _integrity_out(services.run_integrity_check())


@audit_router.get("/chains/{scope_key}/verify", response=dict)
def verify_chain(request: HttpRequest, scope_key: str):  # type: ignore[no-untyped-def]
    require("platform.configure")
    result = services.verify_chain(scope_key)
    return result.as_finding()


def _integrity_out(run) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    return {
        "id": str(run.pk),
        "ranAt": run.ran_at,
        "nextDueAt": run.next_due_at,
        "evidenceObjects": run.evidence_objects,
        "auditRecords": run.audit_records,
        "chains": run.chains,
        "mismatches": run.mismatches,
        "signedReportSha": run.signed_report_sha,
        "passed": run.passed,
        "durationSeconds": run.duration_seconds,
        "findings": run.findings or [],
    }
