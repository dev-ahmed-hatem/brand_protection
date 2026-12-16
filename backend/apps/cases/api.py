"""Case and finding endpoints, plus the dashboard aggregates.

Two routers because the frontend has two surfaces over the same data: the
console (operator, can pivot between tenants) and the portal (one tenant,
redacted). They share the service layer and differ only in scope and
serialiser — which is the arrangement that makes FR-POR-07 a property of the
code rather than of a reviewer's attention.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from django.http import HttpRequest
from django.utils import timezone
from ninja import Query

from apps.accounts.permissions import capabilities_for, has, require
from apps.common.auth import current_user, operator_scope, portal_scope, session_auth
from apps.common.context import current_principal
from apps.common.errors import NotFound
from apps.common.schemas import CamelRouter, CamelSchema, Ok

from . import services
from .serializers import (
    case_detail_out,
    case_list_out,
    comment_out,
    portal_case_detail_out,
)

cases_router = CamelRouter(auth=session_auth)
findings_router = CamelRouter(auth=session_auth)


# ── Schemas ───────────────────────────────────────────────────────────────


class CaseFilterIn(CamelSchema):
    """Mirrors CaseFilters in frontend/src/lib/data.ts."""

    tenant_id: str | None = None
    severities: list[str] | None = None
    states: list[str] | None = None
    abuse_types: list[str] | None = None
    assignee_id: str | None = None
    campaign_id: str | None = None
    q: str | None = None
    open_only: bool = False
    since_days: int | None = None
    sort: str = "severity"
    limit: int = 100
    offset: int = 0


class TransitionIn(CamelSchema):
    state: str
    reason: str = ""
    reason_ar: str = ""


class SeverityIn(CamelSchema):
    severity: str
    reason: str
    reason_ar: str = ""


class CommentIn(CamelSchema):
    body: str
    body_ar: str = ""
    visibility: str = "internal"


class AssignIn(CamelSchema):
    assignee_id: str | None = None


class FalsePositiveIn(CamelSchema):
    reason: str
    reason_ar: str = ""
    suppress_days: int = 180


class BulkIn(CamelSchema):
    case_ids: list[str]
    action: str
    reason: str = ""
    reason_ar: str = ""
    severity: str = ""
    assignee_id: str | None = None


class SearchIn(CamelSchema):
    question: str


class ExportIn(CamelSchema):
    """What to export, and from which view of it.

    Mirrors the filter vocabulary of the case list rather than inventing a
    second one, because the whole point of the control is "give me what I am
    looking at". `perform_export` already understood `severities` and
    `states`; only the endpoint did not pass them on.
    """

    tenant_id: str
    kind: str = "detailed"
    fmt: str = "csv"
    severities: list[str] = []
    states: list[str] = []
    open_only: bool = False
    q: str = ""


def _one_of(value: str, allowed: list[str], field: str) -> None:
    """Refuse a value outside a closed vocabulary, by name.

    Django checks `choices` in a form and in neither `save()` nor
    django-ninja, so without this an unknown `fmt` is a queued job that fails
    in a worker nobody is watching — the kind of failure that is reported as
    "the export button does nothing".
    """
    if value not in allowed:
        from apps.common.errors import ValidationFailed

        raise ValidationFailed(
            f"{value!r} is not one of {', '.join(sorted(allowed))}.",
            message_ar="قيمة غير مقبولة.",
            field=field,
        )


# ── Console: lists and aggregates ─────────────────────────────────────────


@cases_router.get("", response=dict)
def list_cases(request: HttpRequest, filters: CaseFilterIn = Query(...)):  # type: ignore[no-untyped-def]
    """The case list, paginated, with the total.

    The total is returned because the data tables show "showing N of M", and a
    client that has to guess the total paginates badly.
    """
    require("findings.view_own_tenant")

    with operator_scope(request, filters.tenant_id, reason="case list"):
        qs = services.list_cases(
            services.CaseFilters(
                tenant_id=filters.tenant_id,
                severities=filters.severities,
                states=filters.states,
                abuse_types=filters.abuse_types,
                assignee_id=filters.assignee_id,
                campaign_id=filters.campaign_id,
                q=filters.q,
                open_only=filters.open_only,
                since_days=filters.since_days,
                sort=filters.sort,
            )
        )
        total = qs.count()
        limit = min(filters.limit, 500)
        rows = qs.select_related(
            "assignee", "severity_overridden_by", "remediation_confirmed_by"
        ).prefetch_related("findings")[filters.offset : filters.offset + limit]

        return {
            "items": [case_list_out(case) for case in rows],
            "total": total,
            "limit": limit,
            "offset": filters.offset,
        }


@cases_router.get("/dashboard", response=dict)
def dashboard(request: HttpRequest, tenant: str | None = None):  # type: ignore[no-untyped-def]
    """Everything the console dashboard renders, in one round trip.

    Combined deliberately: five separate requests for five tiles is five
    chances for a partial render, and the numbers must agree with each other.
    """
    require("findings.view_own_tenant")

    with operator_scope(request, tenant, reason="dashboard") as scoped:
        from apps.takedown.services import pipeline

        return {
            "counts": services.case_counts(scoped),
            "severityMix": services.severity_mix(scoped),
            "medianDaysToRemoval": services.median_time_to_removal(scoped),
            "takedownPipeline": pipeline(scoped),
            "reviewQueueTotal": services.review_queue(scoped)["total"],
            "capabilities": capabilities_for(),
        }


@cases_router.get("/trend", response=list[dict])
def trend(request: HttpRequest, tenant: str | None = None, days: int = 30):  # type: ignore[no-untyped-def]
    """Detections and removals per day, for the dashboard sparkline.

    Aggregated here rather than in the client because the client would have
    to fetch every case to do it, and a sparkline is not worth a few hundred
    rows over the wire. Days with no activity are included as zeroes: a gap
    in a trend line reads as missing data rather than as a quiet day.
    """
    require("findings.view_own_tenant")

    from datetime import timedelta

    from django.db.models import Count
    from django.db.models.functions import TruncDate

    from apps.common.enums import CaseState

    with operator_scope(request, tenant, reason="detection trend") as scoped:
        since = timezone.now() - timedelta(days=days)
        base = services.list_cases(services.CaseFilters(tenant_id=scoped))

        def per_day(qs, field: str) -> dict[str, int]:
            # order_by() clears Meta.ordering, which Django would otherwise
            # add to the GROUP BY and turn this into one row per case.
            rows = (
                qs.filter(**{f"{field}__gte": since})
                .order_by()
                .annotate(day=TruncDate(field))
                .values("day")
                .annotate(n=Count("id"))
            )
            return {str(row["day"]): row["n"] for row in rows if row["day"]}

        detected = per_day(base, "first_detected")
        removed = per_day(
            base.filter(state=CaseState.RESOLVED_REMOVED), "last_seen"
        )

        start = timezone.localdate() - timedelta(days=days - 1)
        return [
            {
                "date": str(start + timedelta(days=offset)),
                "detected": detected.get(str(start + timedelta(days=offset)), 0),
                "removed": removed.get(str(start + timedelta(days=offset)), 0),
            }
            for offset in range(days)
        ]


def _awaiting_takedown(case) -> dict[str, Any] | None:  # type: ignore[no-untyped-def]
    """The takedown this case is waiting on, serialised for a list row.

    Preferring the one pending approval, because that is the decision the
    queue is about. But a case sits in ``pending_approval`` from the moment a
    draft is raised until it is submitted, which includes the window after
    approval and before dispatch — so the most recent draft is returned when
    none is pending, and the row can say *which* action is outstanding.
    Returning nothing there would leave the screen showing a case with no
    explanation of what it is waiting for.

    ``canApprove`` comes with it, computed for the principal asking.
    """
    from apps.cases.serializers import takedown_out

    drafts = case.takedowns.select_related(
        "playbook", "drafted_by", "approved_by", "case__tenant"
    ).order_by("-drafted_at")

    takedown = drafts.filter(state="pending_approval").first() or drafts.first()
    return takedown_out(takedown) if takedown else None


@cases_router.get("/review-queue", response=dict)
def review_queue(request: HttpRequest, tenant: str | None = None):  # type: ignore[no-untyped-def]
    """FR-CASE-10 — everything awaiting a human decision."""
    require("operations.view")

    with operator_scope(request, tenant, reason="review queue") as scoped:
        from apps.comms.models import Message

        queue = services.review_queue(scoped)

        return {
            "total": queue["total"],
            "escalations": [
                {
                    "id": str(e.pk),
                    "caseId": str(e.case_id),
                    "caseRef": e.case.ref,
                    "tenantId": str(e.tenant_id),
                    "identifier": e.case.identifier,
                    "severity": e.severity,
                    "raisedAt": e.raised_at,
                    "holdMinutes": e.hold_minutes,
                    "remainingMinutes": e.remaining_minutes,
                    "policy": e.timeout_policy_at_creation,
                    "proposedAction": e.proposed_action,
                    "proposedActionAr": e.proposed_action_ar,
                    "notified": e.notified_contacts or [],
                    "secondaryNotified": e.secondary_notified_at is not None,
                }
                for e in queue["escalations"]
            ],
            # The approval rows carry their pending takedown. Without it the
            # screen cannot tell whose draft it is, and the four-eyes guard
            # would quietly disappear from the UI while the server kept
            # enforcing it — a control the operator cannot see is a control
            # they will be surprised by.
            "approvals": [
                {**case_list_out(case), "takedown": _awaiting_takedown(case)}
                for case in queue["approvals"]
            ],
            "rejected": [
                {
                    "id": str(t.pk),
                    "caseId": str(t.case_id),
                    "caseRef": t.case.ref,
                    "identifier": t.case.identifier,
                    "provider": t.playbook.provider,
                    "state": t.state,
                    "rejectionReason": t.rejection_reason,
                    "submittedAt": t.submitted_at,
                }
                for t in queue["rejected"]
            ],
            "ambiguous": [
                {
                    "id": str(m.pk),
                    "caseId": str(m.case_id) if m.case_id else None,
                    "caseRef": m.case.ref if m.case else None,
                    "tenantId": str(m.tenant_id),
                    "from": m.from_address,
                    "receivedAt": m.received_at or m.created_at,
                    "subject": m.subject,
                    "excerpt": m.body[:280],
                    "excerptAr": "",
                    "classification": m.parsed_intent,
                    "confidence": m.intent_confidence,
                    "reason": m.intent_reason,
                    "reasonAr": m.intent_reason_ar,
                }
                for m in queue["ambiguous"]
                if isinstance(m, Message)
            ],
            "stale": [case_list_out(case) for case in queue["stale"]],
        }


# ── Console: one case ─────────────────────────────────────────────────────


@cases_router.get("/{case_id}", response=dict)
def get_case(request: HttpRequest, case_id: str):  # type: ignore[no-untyped-def]
    """One case, by id or by reference.

    Both are accepted because the frontend's ``getCase`` accepts both, and an
    analyst pasting "BP-2026-0412" into a URL should land on the case.
    """
    require("findings.view_own_tenant")

    with operator_scope(request, reason=f"case detail {case_id}"):
        case = services.get_case(case_id)

    # Re-read inside the case's own tenant context so every related read on
    # the detail page is tenant-scoped rather than riding the widened scope.
    from apps.common.context import tenant_context

    with tenant_context(str(case.tenant_id)):
        return case_detail_out(services.get_case(case_id))


@cases_router.post("/{case_id}/transition", response=dict)
def transition(request: HttpRequest, case_id: str, payload: TransitionIn):  # type: ignore[no-untyped-def]
    from apps.common.context import tenant_context

    with operator_scope(request, reason="case transition"):
        case = services.get_case(case_id)

    with tenant_context(str(case.tenant_id)):
        case = services.get_case(case_id)
        services.transition(
            case,
            payload.state,
            reason=payload.reason,
            reason_ar=payload.reason_ar,
        )
        return case_detail_out(services.get_case(case_id))


@cases_router.post("/{case_id}/severity", response=dict)
def override_severity(request: HttpRequest, case_id: str, payload: SeverityIn):  # type: ignore[no-untyped-def]
    """FR-SCORE-06 — manual override with a mandatory reason."""
    require("case.work")

    from apps.common.context import tenant_context
    from apps.scoring.services import override_severity as apply

    with operator_scope(request, reason="severity override"):
        case = services.get_case(case_id)

    with tenant_context(str(case.tenant_id)):
        case = services.get_case(case_id)
        apply(
            case,
            severity=payload.severity,
            reason=payload.reason,
            reason_ar=payload.reason_ar,
        )
        return case_detail_out(services.get_case(case_id))


@cases_router.post("/{case_id}/assign", response=dict)
def assign(request: HttpRequest, case_id: str, payload: AssignIn):  # type: ignore[no-untyped-def]
    from apps.common.context import tenant_context

    with operator_scope(request, reason="case assignment"):
        case = services.get_case(case_id)

    with tenant_context(str(case.tenant_id)):
        case = services.get_case(case_id)
        services.assign(case, payload.assignee_id)
        return case_detail_out(services.get_case(case_id))


@cases_router.post("/{case_id}/false-positive", response=dict)
def mark_false_positive(request: HttpRequest, case_id: str, payload: FalsePositiveIn):  # type: ignore[no-untyped-def]
    """Close as a false positive and suppress re-detection (FR-AST-04)."""
    require("case.false_positive")

    from apps.common.context import tenant_context

    with operator_scope(request, reason="false positive"):
        case = services.get_case(case_id)

    with tenant_context(str(case.tenant_id)):
        case = services.get_case(case_id)
        services.mark_false_positive(
            case,
            reason=payload.reason,
            reason_ar=payload.reason_ar,
            suppress_days=payload.suppress_days,
        )
        return case_detail_out(services.get_case(case_id))


@cases_router.post("/{case_id}/comments", response=dict)
def add_comment(request: HttpRequest, case_id: str, payload: CommentIn):  # type: ignore[no-untyped-def]
    from apps.common.context import tenant_context

    with operator_scope(request, reason="case comment"):
        case = services.get_case(case_id)

    with tenant_context(str(case.tenant_id)):
        comment = services.add_comment(
            services.get_case(case_id),
            body=payload.body,
            body_ar=payload.body_ar,
            visibility=payload.visibility,
        )
        return comment_out(comment)


@cases_router.post("/{case_id}/confirm-remediation", response=dict)
def confirm_remediation(request: HttpRequest, case_id: str):  # type: ignore[no-untyped-def]
    from apps.common.context import tenant_context

    with operator_scope(request, reason="remediation confirmation"):
        case = services.get_case(case_id)

    with tenant_context(str(case.tenant_id)):
        services.confirm_remediation(services.get_case(case_id))
        return case_detail_out(services.get_case(case_id))


@cases_router.post("/bulk", response=dict)
def bulk(request: HttpRequest, payload: BulkIn):  # type: ignore[no-untyped-def]
    """FR-CASE-08 — one audit record per affected case.

    Partial success is reported rather than rolled back: closing nine of ten
    is the useful outcome, and the refusals come back named.
    """
    require("case.work")

    with operator_scope(request, reason="bulk case action"):
        return services.bulk_action(
            payload.case_ids,
            action=payload.action,
            reason=payload.reason,
            reason_ar=payload.reason_ar,
            severity=payload.severity,
            assignee_id=payload.assignee_id,
        )


@cases_router.get("/{case_id}/audit", response=list[dict])
def case_audit(request: HttpRequest, case_id: str):  # type: ignore[no-untyped-def]
    require("audit.view")

    from apps.audit.queries import for_case

    with operator_scope(request, reason="case audit"):
        case = services.get_case(case_id)
        return for_case(str(case.pk))


@cases_router.get("/{case_id}/messages", response=list[dict])
def case_messages(request: HttpRequest, case_id: str):  # type: ignore[no-untyped-def]
    """Correspondence threaded to this case (AC-M3-04)."""
    from apps.common.context import tenant_context

    with operator_scope(request, reason="case correspondence"):
        case = services.get_case(case_id)

    with tenant_context(str(case.tenant_id)):
        from apps.comms.services import thread_for

        return [
            {
                "id": str(m.pk),
                "direction": m.direction,
                "from": m.from_address,
                "to": m.to_addresses,
                "subject": m.subject,
                "body": m.body,
                "at": m.at,
                "intent": m.parsed_intent,
                "intentReason": m.intent_reason,
                "intentConfidence": m.intent_confidence,
                "needsReview": m.needs_review,
                "messageId": m.message_id,
                "inReplyTo": m.in_reply_to or None,
                "sandbox": m.sandbox,
            }
            for m in thread_for(str(case.pk))
        ]


# ── Agent search (FR-AI-03) ───────────────────────────────────────────────


@cases_router.post("/search", response=dict)
def natural_language_search(request: HttpRequest, payload: SearchIn, tenant: str | None = None):  # type: ignore[no-untyped-def]
    """Ask a question in words; get results through the authorised path.

    The model emits a constrained filter, never SQL, and the filter is run by
    the ordinary query path — so the asker sees only what their role and
    tenant permit (AC-M2-04).
    """
    require("findings.view_own_tenant")

    from apps.agents.services import run_search
    from apps.common.auth import current_user
    from apps.tenancy.services import get_tenant

    user = current_user(request)
    tenant_id = str(user.tenant_id) if user.scope == "tenant" else tenant

    if not tenant_id:
        from apps.common.errors import ValidationFailed

        raise ValidationFailed(
            "Choose a client before asking the search assistant: results are "
            "always scoped to one client.",
            message_ar="اختر عميلاً قبل استخدام مساعد البحث.",
            field="tenant",
        )

    with operator_scope(request, tenant_id, reason="search assistant"):
        result = run_search(question=payload.question, tenant=get_tenant(tenant_id))
        return {
            "question": result["question"],
            "filter": result["filter"],
            "interpretation": result["interpretation"],
            "count": result["count"],
            "items": [case_list_out(case) for case in result["cases"]],
        }


# ── Findings (FR-FDB) ─────────────────────────────────────────────────────


@findings_router.get("", response=dict)
def list_findings(request: HttpRequest, filters: CaseFilterIn = Query(...)):  # type: ignore[no-untyped-def]
    """The findings screen.

    Findings and cases are the same list from a user's point of view — a
    finding is how a case was detected — so this shares the case query rather
    than offering a second, subtly different filter vocabulary.
    """
    return list_cases(request, filters)


@findings_router.post("/export", response=dict)
def request_export(request: HttpRequest, payload: ExportIn):  # type: ignore[no-untyped-def]
    """FR-FDB-03 — queue an asynchronous export.

    A POST, and it was a GET until this slice. Queueing an export creates a
    row, spends a worker and writes a `data_access` audit record, so as a GET
    it was a URL that did all three on being *fetched* — by a link prefetch,
    a crawler, a double-click, or anything that retries. None of those are
    exotic: the console's own router prefetches links on hover. That is why
    the two buttons on `console/findings` were left inert rather than pointed
    at it, and why this moved before they were wired.

    The filters now travel in full. `perform_export` has always read
    `severities` and `states` out of the stored filter, and the endpoint has
    always stored only `openOnly` and `q` — so an export taken from a view of
    critical open cases quietly contained every case the client had. What the
    export contains and what the screen was showing are the same thing again.
    """
    require("findings.export")

    from apps.reporting.models import ExportJob
    from apps.reporting.services import request_export as queue
    from apps.tenancy.services import get_tenant

    _one_of(payload.kind, ExportJob.Kind.values, "kind")
    _one_of(payload.fmt, ExportJob.Format.values, "format")

    with operator_scope(request, payload.tenant_id, reason="findings export"):
        job = queue(
            get_tenant(payload.tenant_id),
            kind=payload.kind,
            fmt=payload.fmt,
            filters={
                "severities": payload.severities or None,
                "states": payload.states or None,
                "openOnly": payload.open_only,
                "q": payload.q or None,
            },
        )
        return {
            "id": str(job.pk),
            "status": job.status,
            "kind": job.kind,
            "format": job.fmt,
            "requestedAt": job.requested_at,
        }


# ── Portal (FR-POR) ───────────────────────────────────────────────────────

portal_router = CamelRouter(auth=session_auth)


@portal_router.get("/cases", response=dict)
def portal_cases(request: HttpRequest, filters: CaseFilterIn = Query(...)):  # type: ignore[no-untyped-def]
    """The client's own cases.

    No tenant id is read from the request — the portal is hard-scoped to the
    signed-in user's tenant, which is what makes pointing it at another client
    impossible rather than merely checked.
    """
    with portal_scope(request) as tenant_id:
        qs = services.list_cases(
            services.CaseFilters(
                tenant_id=tenant_id,
                severities=filters.severities,
                states=filters.states,
                q=filters.q,
                open_only=filters.open_only,
                sort=filters.sort,
            )
        )
        total = qs.count()
        limit = min(filters.limit, 200)
        rows = qs.select_related("assignee")[filters.offset : filters.offset + limit]

        return {
            "items": [case_list_out(case) for case in rows],
            "total": total,
            "limit": limit,
            "offset": filters.offset,
        }


@portal_router.get("/cases/{case_id}", response=dict)
def portal_case(request: HttpRequest, case_id: str):  # type: ignore[no-untyped-def]
    with portal_scope(request) as tenant_id:
        case = services.portal_case(case_id, tenant_id)
        return portal_case_detail_out(case)


@portal_router.post("/cases/{case_id}/comments", response=dict)
def portal_comment(request: HttpRequest, case_id: str, payload: CommentIn):  # type: ignore[no-untyped-def]
    """A client comment. Always client-visible — see ``add_comment``."""
    with portal_scope(request) as tenant_id:
        case = services.portal_case(case_id, tenant_id)
        comment = services.add_comment(
            case, body=payload.body, body_ar=payload.body_ar
        )
        return comment_out(comment)


@portal_router.post("/cases/{case_id}/confirm-remediation", response=dict)
def portal_confirm_remediation(request: HttpRequest, case_id: str):  # type: ignore[no-untyped-def]
    """FR-POR-06 — a client confirming the content is gone."""
    with portal_scope(request) as tenant_id:
        case = services.portal_case(case_id, tenant_id)
        services.confirm_remediation(case)
        return portal_case_detail_out(services.portal_case(case_id, tenant_id))


@portal_router.get("/dashboard", response=dict)
def portal_dashboard(request: HttpRequest):  # type: ignore[no-untyped-def]
    with portal_scope(request) as tenant_id:
        from apps.takedown.services import pipeline

        return {
            "counts": services.case_counts(tenant_id),
            "severityMix": services.severity_mix(tenant_id),
            "medianDaysToRemoval": services.median_time_to_removal(tenant_id),
            "takedownPipeline": pipeline(tenant_id),
            "capabilities": capabilities_for(),
        }


@portal_router.get("/assets", response=dict)
def portal_assets(request: HttpRequest):  # type: ignore[no-untyped-def]
    """The client's monitored assets and their discovered inventory.

    Two lists rather than one merged one. They are different things: a
    monitored asset is something the client told us to watch, and a
    discovered host is something we found and are asking them to confirm
    (AC-M2-05). Merging them would make "needs your attention" impossible to
    count without re-separating them in the client.
    """
    with portal_scope(request) as tenant_id:
        from apps.assets.services import list_assets, list_discovered

        return {
            "monitored": [
                {
                    "id": str(asset.pk),
                    "tenantId": str(asset.tenant_id),
                    "label": asset.label,
                    "labelAr": asset.label_ar,
                    "assetType": asset.asset_type,
                    "value": asset.value,
                    "normalisedValue": asset.normalised_value,
                    "isActive": asset.is_active,
                    "cadence": asset.cadence_override or asset.tenant.default_cadence,
                }
                for asset in list_assets(tenant_id, active_only=False)
            ],
            "discovered": [
                {
                    "id": str(d.pk),
                    "tenantId": str(d.tenant_id),
                    "host": d.host,
                    "classification": d.classification,
                    "firstSeen": d.first_seen,
                    "lastSeen": d.last_seen,
                    "source": d.source,
                    "ip": d.ip,
                    "certExpiry": d.cert_expiry,
                    "certIssuer": d.cert_issuer or None,
                    "resolves": d.resolves,
                }
                for d in list_discovered(tenant_id)
            ],
        }


class PortalBrandAuthIn(CamelSchema):
    """The client's own statement of authority over their brand (FR-TEN-06).

    No tenant field: `portal_scope` reads it from the session. The dates are
    typed as dates rather than strings for the reason the operator schema
    records — declared as `str` they reach a DateField unparsed, the row saves,
    and `is_valid()` then compares a string to a date and raises after the write
    has already happened.
    """

    authorising_party: str
    authorising_party_ar: str = ""
    document_name: str
    #: SHA-256 of the document the client holds. Optional, and it is the field
    #: that makes the record checkable later: a reference without a hash
    #: identifies a document nobody can confirm they are looking at.
    document_sha256: str = ""
    effective_from: date
    expires_at: date | None = None


@portal_router.get("/brand-authorisation", response=dict | None)
def portal_brand_authorisation(request: HttpRequest):  # type: ignore[no-untyped-def]
    """What authorisation is on record, and therefore whether we may act.

    `maySubmitTakedowns` is the whole reason a client reads this screen. A
    self-registered tenant has none on record, which is why its first-run
    checklist has a step here — stated as something to complete rather than as
    an error, because it is not a fault, it is the order things happen in.
    """
    with portal_scope(request) as tenant_id:
        from apps.tenancy.services import get_tenant

        tenant = get_tenant(tenant_id)
        seed = tenant.brand_seed

        if seed is None:
            return {
                "recorded": False,
                "maySubmitTakedowns": False,
            }

        return {
            "recorded": True,
            "maySubmitTakedowns": tenant.may_submit_takedowns(),
            "authorisingParty": seed.authorising_party,
            "authorisingPartyAr": seed.authorising_party_ar,
            "documentName": seed.document_name,
            "documentSha256": seed.document_sha256,
            "effectiveFrom": seed.effective_from,
            "expiresAt": seed.expires_at,
            "valid": seed.is_valid(),
        }


@portal_router.post("/brand-authorisation", response=dict)
def portal_record_brand_authorisation(request: HttpRequest, payload: PortalBrandAuthIn):  # type: ignore[no-untyped-def]
    """Lodge the authority to act on this brand's behalf.

    Takedown submission is blocked without a valid record (FR-TEN-06,
    `assert_may_submit_takedowns`), and that is the right posture: we cannot
    file against a brand we cannot show we were authorised to represent, and
    the place that would be discovered is a provider's abuse desk.

    Why a client may lodge their own. The operator endpoint requires
    `tenant.manage`, which no tenant role holds — so under the operator-led
    flow the document arrives by email and an operator types it in. For a
    client who registered themselves there is no such conversation, and the
    party best placed to state who authorised them is the client. The record
    carries who lodged it either way, and nothing about it is self-attesting
    in a way the operator's version is not: both are a statement that a
    document exists, with its hash, by a named person, at a recorded time.

    `cc_list.manage` stays operator-only by contrast, because a distribution
    list is the operator's own correspondence rather than the client's claim
    about themselves.
    """
    require("asset.manage_own")

    with portal_scope(request) as tenant_id:
        from apps.tenancy.services import get_tenant, record_brand_authorisation

        auth = record_brand_authorisation(
            get_tenant(tenant_id),
            authorising_party=payload.authorising_party.strip(),
            authorising_party_ar=payload.authorising_party_ar.strip(),
            document_name=payload.document_name.strip(),
            document_sha256=payload.document_sha256.strip().lower(),
            effective_from=payload.effective_from,
            expires_at=payload.expires_at,
        )

        return {
            "id": str(auth.pk),
            "recorded": True,
            "valid": auth.is_valid(),
            "expiresAt": auth.expires_at,
        }


class PortalAssetIn(CamelSchema):
    """A domain or handle the client wants monitored.

    No tenant field, deliberately: `portal_scope` reads it from the session and
    would ignore one if it were here. Nor a cadence or a severity floor — those
    are judgements about detection rather than statements about what the client
    owns, and they stay with the operator.
    """

    value: str
    asset_type: str = "domain"
    label: str = ""
    label_ar: str = ""


@portal_router.post("/assets", response=dict)
def portal_create_asset(request: HttpRequest, payload: PortalAssetIn):  # type: ignore[no-untyped-def]
    """Register something to be monitored (FR-TEN-07).

    The second endpoint for an act the console already has, and for the same
    reason `POST /portal/assets/discovered/{id}/classify` is: the operator's
    version requires `asset.configure`, which no tenant role holds, so a
    client pressing the control the portal needs would have been refused on
    every press. The narrow capability is `asset.manage_own`.

    What makes this safe is not the capability but where the tenant comes
    from. `portal_scope` binds it from the session; nothing in the payload can
    name a tenant, and the quota, the duplicate check and the cadence floor are
    all enforced by `create_asset` exactly as they are for an operator — the
    client gets their package's limits, not an exemption from them.
    """
    require("asset.manage_own")

    with portal_scope(request) as tenant_id:
        from apps.assets.services import create_asset
        from apps.tenancy.services import get_tenant

        principal = current_principal()
        asset = create_asset(
            get_tenant(tenant_id),
            label=payload.label.strip() or payload.value.strip(),
            label_ar=payload.label_ar.strip(),
            asset_type=payload.asset_type,
            value=payload.value,
            created_by_id=principal.actor_id if principal.actor_type == "user" else None,
        )

        return {
            "id": str(asset.pk),
            "value": asset.value,
            "normalisedValue": asset.normalised_value,
            "assetType": asset.asset_type,
            "isActive": asset.is_active,
        }


@portal_router.delete("/assets/{asset_id}", response=dict)
def portal_deactivate_asset(request: HttpRequest, asset_id: str):  # type: ignore[no-untyped-def]
    """Stop monitoring something.

    Deactivated, never deleted, which is the same thing the operator endpoint
    does and matters more here: the cases, findings and evidence already
    collected against an asset are the client's own record, and a client who
    stops watching a domain has not asked for last month's phishing case to
    stop having happened.
    """
    require("asset.manage_own")

    with portal_scope(request) as tenant_id:
        from apps.assets.models import Asset
        from apps.assets.services import deactivate_asset

        asset = Asset.objects.for_tenant(tenant_id).filter(pk=asset_id).first()
        if asset is None:
            raise NotFound("No such asset")

        deactivate_asset(asset)
        return {"id": str(asset.pk), "isActive": False}


class ClassifyIn(CamelSchema):
    """FR-EASM-03's four classifications. Named rather than free text, so an
    unknown value is a 422 from the schema and never reaches the service."""

    classification: Literal[
        "owned_confirmed", "owned_unconfirmed", "third_party", "not_ours"
    ]


@portal_router.post("/assets/discovered/{discovered_id}/classify", response=dict)
def portal_classify_discovered(  # type: ignore[no-untyped-def]
    request: HttpRequest, discovered_id: str, payload: ClassifyIn
):
    """FR-POR-06 — the client classifying a host we discovered.

    The operator endpoint for the same act requires ``asset.configure``,
    which no tenant user holds. That is right for adding monitored assets and
    wrong here: FR-EASM-03 puts this decision with either party, and the
    client is the one who actually knows whether a subdomain on their own
    certificate is theirs. So it is served here under ``asset.classify_own``,
    scoped to the session like every other portal write.

    The id is looked up *within* the tenant scope rather than fetched and then
    checked, so naming another tenant's discovered asset is a 404 and not a
    permission error — there is nothing to tell the caller it exists.
    """
    require("asset.classify_own")

    from apps.assets.models import DiscoveredAsset
    from apps.assets.services import classify_discovered

    with portal_scope(request) as tenant_id:
        discovered = DiscoveredAsset.objects.for_tenant(tenant_id).filter(pk=discovered_id).first()
        if discovered is None:
            raise NotFound(f"No discovered asset {discovered_id}")

        updated = classify_discovered(
            discovered,
            classification=payload.classification,
            classified_by_id=str(current_user(request).pk),
        )
        return {
            "id": str(updated.pk),
            "host": updated.host,
            "classification": updated.classification,
        }


@portal_router.get("/can", response=dict)
def portal_capabilities(request: HttpRequest):  # type: ignore[no-untyped-def]
    with portal_scope(request):
        return {
            "capabilities": capabilities_for(),
            "canConfirmRemediation": has("remediation.confirm"),
            "canExport": has("findings.export"),
            "canManageUsers": has("users.manage"),
        }


@portal_router.get("/policy", response=dict)
def portal_policy(request: HttpRequest):  # type: ignore[no-untyped-def]
    """The account policy a tenant user is subject to.

    Narrower than ``/platform/settings`` on purpose. That endpoint describes
    the platform — the capture sandbox, where the master key lives, the mail
    sending policy — and is operator-only for that reason. What a client needs
    from it is the part that governs their own account: how long a session
    lasts and whether a second factor is required. So that part is served
    here, scoped to the session, rather than by widening the operator view.
    """
    from django.conf import settings as dj

    with portal_scope(request):
        return {
            "session": {
                "absoluteHours": dj.SESSION_ABSOLUTE_HOURS,
                "idleMinutes": dj.SESSION_IDLE_MINUTES,
                "invalidateOnRoleChange": dj.SESSION_INVALIDATE_ON_ROLE_CHANGE,
            },
            "mfa": {
                "tenantRequired": dj.MFA_TENANT_REQUIRED,
                "methods": ["totp"],
            },
            "retention": {"years": dj.RETENTION_YEARS},
        }


@portal_router.get("/cc-lists", response=list[dict])
def portal_cc_lists(request: HttpRequest):  # type: ignore[no-untyped-def]
    """Who receives this tenant's reports.

    The operator endpoint for the same data requires ``operations.view``,
    which no tenant user holds — correct for a cross-tenant view, wrong for a
    client reading their own distribution list. No tenant id is accepted: the
    session decides whose list this is, like every other portal read.
    """
    from apps.comms.models import CcList

    with portal_scope(request) as tenant_id:
        return [
            {
                "id": str(row.pk),
                "tenantId": str(row.tenant_id),
                "reportType": row.report_type,
                "cc": row.cc or [],
                "bcc": row.bcc or [],
                "updatedBy": row.updated_by.name if row.updated_by else None,
                "updatedAt": row.updated_at,
            }
            for row in CcList.objects.filter(tenant_id=tenant_id).order_by("report_type")
        ]


def register_portal(api) -> None:  # type: ignore[no-untyped-def]
    """Mount the portal router.

    Separate from ``mount_routers`` so the portal's path prefix is declared
    next to the handlers it serves, rather than in a list somebody has to
    cross-reference.
    """
    api.add_router("/portal", portal_router, tags=["portal"])


def ok() -> dict[str, Any]:
    return Ok().dict()
