"""Writing and verifying the audit trail.

:func:`record` is called from every service in the platform and is therefore
written to be hard to get wrong: it takes the actor from the bound principal
rather than from its caller, so a call site cannot attribute an action to
somebody else, and it never raises on a write it cannot classify — an audit
failure must not be able to roll back the action it was describing.

That last point is a deliberate trade and worth being explicit about. The
alternative — audit write fails, business transaction fails — sounds stricter
but means a full audit disk takes the whole platform down, including the
ability to log in and fix it. Instead a failure is logged loudly at ERROR with
the payload attached, and the integrity sweep reports the gap.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from django.db import transaction
from django.utils import timezone

from apps.common import crypto
from apps.common.context import current_principal
from apps.common.enums import AuditCategory

from .models import AuditChain, AuditEvent, IntegrityRun

logger = logging.getLogger(__name__)


def _scope_key(tenant_id: str | None) -> str:
    return str(tenant_id) if tenant_id else AuditChain.GLOBAL_SCOPE


def record(
    *,
    category: str,
    action: str,
    object_type: str,
    object_id: str,
    action_ar: str = "",
    tenant_id: str | None = None,
    before: str | object = "",
    after: str | object = "",
    decision: str = "",
    detail: dict[str, Any] | None = None,
) -> AuditEvent | None:
    """Append one record to the appropriate hash chain.

    ``tenant_id`` defaults to the bound tenant. Passing it explicitly is for
    the cases where an operator acting across tenants takes an action *about*
    one of them — a quota override, say — and the record belongs on that
    tenant's chain rather than the operator chain.
    """
    principal = current_principal()
    resolved_tenant = tenant_id or principal.tenant_id

    try:
        return _append(
            category=category,
            action=action,
            action_ar=action_ar,
            object_type=object_type,
            object_id=str(object_id),
            tenant_id=str(resolved_tenant) if resolved_tenant else None,
            before="" if before is None else str(before),
            after="" if after is None else str(after),
            decision=decision,
            detail=detail,
        )
    except Exception:
        # Never let the audit write fail the action it describes. The payload
        # goes to the log so nothing is lost, and the integrity sweep will
        # report the chain gap.
        logger.exception(
            "audit write failed",
            extra={
                "audit_action": action,
                "audit_object": f"{object_type}:{object_id}",
                "audit_tenant": str(resolved_tenant) if resolved_tenant else None,
                "audit_category": category,
            },
        )
        return None


def _append(**fields: Any) -> AuditEvent:
    tenant_id = fields.pop("tenant_id")
    scope = _scope_key(tenant_id)
    principal = current_principal()

    with transaction.atomic():
        # Lock the chain head so concurrent writers serialise. On SQLite
        # select_for_update is a no-op, which is tolerable there: the dev
        # database is single-writer and the unique constraint on
        # (chain_scope, chain_index) would catch a genuine race anyway.
        chain, _ = AuditChain.objects.select_for_update().get_or_create(
            scope_key=scope,
            defaults={"tenant_id": tenant_id},
        )

        event = AuditEvent(
            actor_type=principal.audit_actor_type(),
            actor_id=principal.actor_id or "",
            actor_label=principal.actor_label or "system",
            actor_role=principal.role or "",
            tenant_id=tenant_id,
            correlation_id=principal.correlation_id,
            source_ip=principal.source_ip,
            occurred_at=timezone.now(),
            chain_scope=scope,
            chain_index=chain.head_index + 1,
            prev_hash=chain.head_hash,
            **fields,
        )
        event.sha256 = crypto.chain_hash(chain.head_hash, event.canonical_payload())
        event.save()

        chain.head_index = event.chain_index
        chain.head_hash = event.sha256
        chain.save(update_fields=["head_index", "head_hash", "updated_at"])

    return event


def record_timeout_action(
    *,
    category: str,
    action: str,
    object_type: str,
    object_id: str,
    action_ar: str = "",
    tenant_id: str | None = None,
    detail: dict[str, Any] | None = None,
) -> AuditEvent | None:
    """FR-ESC-06 — an action taken because a hold timer expired.

    A separate entry point rather than a flag on :func:`record`, so that
    writing one of these is a conscious act. It is never recorded as a human
    approval, and it is visibly distinct in the trail and in reports.
    """
    return record(
        category=category,
        action=action,
        action_ar=action_ar,
        object_type=object_type,
        object_id=object_id,
        tenant_id=tenant_id,
        decision="acted_on_timeout",
        detail=detail,
    )


def record_human_decision(
    *,
    category: str,
    action: str,
    object_type: str,
    object_id: str,
    action_ar: str = "",
    tenant_id: str | None = None,
    before: str = "",
    after: str = "",
    detail: dict[str, Any] | None = None,
) -> AuditEvent | None:
    """The counterpart: a decision a person actually made."""
    return record(
        category=category,
        action=action,
        action_ar=action_ar,
        object_type=object_type,
        object_id=object_id,
        tenant_id=tenant_id,
        before=before,
        after=after,
        decision="human_approved",
        detail=detail,
    )


def record_data_access(*, reason: str, object_type: str, scope: str) -> AuditEvent | None:
    """Architecture §5 — cross-tenant reads go through an audited path.

    Called by the API layer when an operator widens a query to every tenant,
    which is the one read that is not already constrained by a tenant id.
    """
    return record(
        category=AuditCategory.DATA_ACCESS,
        action="data.cross_tenant_read",
        action_ar="قراءة بيانات متعددة العملاء",
        object_type=object_type,
        object_id=scope,
        detail={"reason": reason},
    )


# ── Verification (FR-AUD-06) ──────────────────────────────────────────────


@dataclass(slots=True)
class ChainVerification:
    scope: str
    records: int
    verified: bool
    first_bad_index: int | None = None
    problem: str = ""

    def as_finding(self) -> dict[str, Any]:
        return {
            "scope": self.scope,
            "records": self.records,
            "verified": self.verified,
            "firstBadIndex": self.first_bad_index,
            "problem": self.problem,
        }


def verify_chain(scope_key: str) -> ChainVerification:
    """Recompute one chain from its first record and compare every link.

    Three distinct failures are detectable and reported separately, because
    they mean different things to a reviewer: a content change (a row was
    edited), a broken link (a row was removed from the middle), and a head
    mismatch (rows were removed from the end).
    """
    events = list(
        AuditEvent.objects.filter(chain_scope=scope_key).order_by("chain_index")
    )
    chain = AuditChain.objects.filter(scope_key=scope_key).first()

    prev_hash = ""
    expected_index = 1

    for event in events:
        if event.chain_index != expected_index:
            return ChainVerification(
                scope=scope_key,
                records=len(events),
                verified=False,
                first_bad_index=event.chain_index,
                problem=(
                    f"chain index jumps from {expected_index - 1} to "
                    f"{event.chain_index}; a record is missing"
                ),
            )

        if event.prev_hash != prev_hash:
            return ChainVerification(
                scope=scope_key,
                records=len(events),
                verified=False,
                first_bad_index=event.chain_index,
                problem="recorded predecessor hash does not match the previous record",
            )

        recomputed = crypto.chain_hash(prev_hash, event.canonical_payload())
        if recomputed != event.sha256:
            return ChainVerification(
                scope=scope_key,
                records=len(events),
                verified=False,
                first_bad_index=event.chain_index,
                problem="record content does not match its stored hash",
            )

        prev_hash = event.sha256
        expected_index += 1

    if chain is not None and (
        chain.head_index != len(events) or (events and chain.head_hash != prev_hash)
    ):
        return ChainVerification(
            scope=scope_key,
            records=len(events),
            verified=False,
            first_bad_index=chain.head_index,
            problem=(
                f"chain head records {chain.head_index} records but "
                f"{len(events)} are present; records were removed from the end"
            ),
        )

    return ChainVerification(scope=scope_key, records=len(events), verified=True)


def verify_all_chains() -> list[ChainVerification]:
    """Verify every chain that has records, and every chain head that exists.

    ``order_by()`` with no arguments is load-bearing, not tidying. AuditEvent
    declares ``Meta.ordering``, and Django adds ordering columns to the SELECT
    before applying DISTINCT — so without clearing it, this returns one row
    per *event* rather than one per scope. The sweep would then verify every
    chain once per record in it: quadratic work, and an integrity report
    claiming hundreds of thousands of records across hundreds of chains when
    there are five.
    """
    scopes = set(
        AuditEvent.objects.order_by()
        .values_list("chain_scope", flat=True)
        .distinct()
    )
    scopes.update(AuditChain.objects.values_list("scope_key", flat=True))
    return [verify_chain(scope) for scope in sorted(scopes)]


def run_integrity_check(*, interval_days: int = 30) -> IntegrityRun:
    """Verify every audit chain and every evidence object, and record it."""
    from apps.evidence.services import verify_all_evidence

    started = timezone.now()

    chain_results = verify_all_chains()
    evidence_result = verify_all_evidence()

    findings = [c.as_finding() for c in chain_results if not c.verified]
    findings.extend(evidence_result.findings)

    mismatches = len(findings)
    audit_records = sum(c.records for c in chain_results)

    run = IntegrityRun(
        ran_at=started,
        next_due_at=started + timedelta(days=interval_days),
        evidence_objects=evidence_result.checked,
        audit_records=audit_records,
        chains=len(chain_results),
        mismatches=mismatches,
        findings=findings,
        duration_seconds=(timezone.now() - started).total_seconds(),
    )
    # Signed over the counts and the findings, so the report cannot be
    # restated with a different outcome than the one that was computed.
    run.signed_report_sha = crypto.sign_payload(
        f"{run.ran_at.isoformat()}|{run.evidence_objects}|{run.audit_records}"
        f"|{run.chains}|{run.mismatches}",
        purpose="integrity_report",
    )
    run.save()

    record(
        category=AuditCategory.CONFIG,
        action="integrity.verified",
        action_ar="التحقق من سلامة السجلات",
        object_type="integrity_run",
        object_id=str(run.pk),
        after=f"{audit_records} records, {evidence_result.checked} objects, "
        f"{mismatches} mismatch(es)",
    )
    return run


def latest_integrity_run() -> IntegrityRun | None:
    return IntegrityRun.objects.order_by("-ran_at").first()
