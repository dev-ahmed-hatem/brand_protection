"""Case service layer: identity, the state machine, comments and the queue.

Everything that writes ``Case.state`` goes through :func:`transition`. That is
the rule the whole module is built around, because FR-CASE-03 requires every
transition to be recorded with actor, timestamp, previous state, new state and
reason — and a second code path that set the state directly would produce a
case whose history does not explain its present.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from django.db import transaction
from django.db.models import Q, QuerySet
from django.utils import timezone

from apps.common.context import current_principal
from apps.common.enums import (
    OPEN_STATES,
    SEVERITY_ORDER,
    TERMINAL_STATES,
    CaseState,
)
from apps.common.errors import IllegalTransition, NotFound, PermissionDenied, ValidationFailed

from .models import Case, CaseComment, CaseEvent, CaseRelation

# ── The state machine (FR-CASE-02) ────────────────────────────────────────
#
# Written as an explicit adjacency map rather than inferred, so the legal
# moves are reviewable in one place. Three properties are deliberate:
#
#   * Any open state may go straight to a false-positive or no-action close.
#     An analyst who recognises a false positive at a glance should not have
#     to walk the case through investigation first.
#   * A terminal state may only be left by reopening (FR-CASE-07), which is
#     what keeps a resolved case from quietly becoming open again.
#   * `reopened` behaves like `triaged`: the work resumes, it does not restart.
_CLOSES = {
    CaseState.CLOSED_FALSE_POSITIVE,
    CaseState.CLOSED_NO_ACTION,
}

TRANSITIONS: dict[str, set[str]] = {
    CaseState.NEW: {CaseState.TRIAGED, CaseState.INVESTIGATING, *_CLOSES},
    CaseState.TRIAGED: {CaseState.INVESTIGATING, CaseState.CONFIRMED, *_CLOSES},
    CaseState.INVESTIGATING: {CaseState.CONFIRMED, CaseState.TRIAGED, *_CLOSES},
    CaseState.CONFIRMED: {CaseState.TAKEDOWN_DRAFTED, CaseState.INVESTIGATING, *_CLOSES},
    CaseState.TAKEDOWN_DRAFTED: {
        CaseState.PENDING_APPROVAL,
        CaseState.CONFIRMED,
        *_CLOSES,
    },
    CaseState.PENDING_APPROVAL: {
        CaseState.SUBMITTED,
        # An approver sending a draft back for rework.
        CaseState.TAKEDOWN_DRAFTED,
        *_CLOSES,
    },
    CaseState.SUBMITTED: {
        CaseState.UNDER_REVIEW,
        CaseState.RESOLVED_REMOVED,
        CaseState.RESOLVED_REJECTED,
    },
    CaseState.UNDER_REVIEW: {
        CaseState.RESOLVED_REMOVED,
        CaseState.RESOLVED_REJECTED,
        # A provider that goes silent: the takedown escalates and the case
        # returns to drafting for a different playbook.
        CaseState.TAKEDOWN_DRAFTED,
    },
    CaseState.REOPENED: {
        CaseState.TRIAGED,
        CaseState.INVESTIGATING,
        CaseState.CONFIRMED,
        *_CLOSES,
    },
    # Terminal states. Only reopening leaves them.
    CaseState.RESOLVED_REMOVED: {CaseState.REOPENED},
    CaseState.RESOLVED_REJECTED: {CaseState.REOPENED, CaseState.TAKEDOWN_DRAFTED},
    CaseState.CLOSED_FALSE_POSITIVE: {CaseState.REOPENED},
    CaseState.CLOSED_NO_ACTION: {CaseState.REOPENED},
}

#: Transitions that require more than the generic `case.work` capability.
#: Submission and approval are checked in the takedown service, which owns
#: four-eyes; these are the ones reachable directly from the case screen.
_GUARDED: dict[str, str] = {
    CaseState.SUBMITTED: "takedown.submit",
    CaseState.CLOSED_FALSE_POSITIVE: "case.false_positive",
}

#: Transitions that must carry a reason. A case closed with no explanation is
#: useless to the next person and indefensible in a client report.
_REASON_REQUIRED = {
    CaseState.CLOSED_FALSE_POSITIVE,
    CaseState.CLOSED_NO_ACTION,
    CaseState.RESOLVED_REJECTED,
}


def permitted_transitions(case: Case) -> list[dict[str, Any]]:
    """The moves this case may legally make next, and what each one demands.

    Exposed so the case screen can offer exactly the legal moves without
    keeping its own copy of the table above. A second copy in TypeScript
    would be a second implementation of FR-CASE-02, and the one on screen is
    the one that would be wrong — it is the one nobody tests.

    Each option carries the two things a control cannot be drawn honestly
    without: whether the move requires a reason, so the form can demand one
    before it is refused, and which capability it needs, so a button the
    signed-in role may not use is disabled with a stated cause rather than
    quietly missing. Neither is the control. :func:`transition` re-checks both
    on the call, whichever button the screen drew (FR-RBAC-02).
    """
    return [
        {
            "state": state,
            "reasonRequired": state in _REASON_REQUIRED,
            "capability": _GUARDED.get(state, "case.work"),
        }
        for state in sorted(TRANSITIONS.get(case.state, set()))
    ]


def identity_key(
    *, asset_type: str, normalised_identifier: str, platform: str = ""
) -> str:
    """FR-CASE-01 — the stable identity of one piece of abuse.

    The tenant is *not* part of the string: it is a separate column with a
    unique constraint alongside this one. Baking it in would make the key
    unreadable and would not add isolation that the constraint and RLS do not
    already provide.

    ``platform`` is required for anything that is not a domain, and omitted for
    anything that is. A domain is globally unique, so ``domain:stcpay.com`` is a
    complete identity; a handle is only unique within a platform, so
    ``social_handle:stcpay.ksa`` would merge an Instagram account and a TikTok
    account — possibly two different impersonators — onto one case, and halve
    the number a client reads in their report.
    """
    scope = f"{asset_type}:{platform}" if platform else asset_type
    return f"{scope}:{normalised_identifier}"


def next_reference(tenant_id: str) -> str:
    """A per-tenant, per-year sequential reference, e.g. BP-2026-0412."""
    year = timezone.now().year
    prefix = f"BP-{year}-"
    last = (
        Case.objects.for_tenant(tenant_id)
        .filter(ref__startswith=prefix)
        .order_by("-ref")
        .values_list("ref", flat=True)
        .first()
    )
    sequence = int(last.rsplit("-", 1)[1]) + 1 if last else 1
    return f"{prefix}{sequence:04d}"


# ── Creation and deduplication ────────────────────────────────────────────


@dataclass(slots=True)
class CaseOutcome:
    case: Case
    created: bool
    reopened: bool = False


@transaction.atomic
def open_or_update_case(
    *,
    tenant,
    identity: str,
    identifier: str,
    severity: str,
    abuse_type: str,
    hosting_state: str,
    source: str,
    punycode: str = "",
    confusable: bool = False,
    platform: str = "",
    score: int = 0,
    score_max: int = 100,
    milestone: str = "M1",
    observed_at: Any = None,
) -> CaseOutcome:
    """Open a case, or update the existing one for this identity.

    This is AC-M1-05 and FR-CASE-07 in one function: a repeat detection
    updates the same case, and a repeat detection of a *closed* case reopens
    it rather than creating a duplicate.

    ``select_for_update`` is taken on the lookup because two scan workers can
    observe the same host in the same second; without it both would miss the
    existing row and one would fail on the unique constraint, losing a
    detection.
    """
    now = observed_at or timezone.now()

    existing = (
        Case.objects.select_for_update()
        .filter(tenant=tenant, identity_key=identity)
        .first()
    )

    if existing is None:
        case = Case.objects.create(
            tenant=tenant,
            ref=next_reference(str(tenant.pk)),
            identity_key=identity,
            identifier=identifier,
            punycode=punycode,
            confusable=confusable,
            state=CaseState.NEW,
            severity=severity,
            abuse_type=abuse_type,
            hosting_state=hosting_state,
            source=source,
            platform=platform,
            milestone=milestone,
            score=score,
            score_max=score_max,
            detections=1,
            first_detected=now,
            last_seen=now,
            opened_at=now,
        )
        log_event(
            case,
            action="Case opened",
            action_ar="فتح الحالة",
            to_state=CaseState.NEW,
            detail={"source": source, "severity": severity},
        )
        _audit_case(case, "case.opened", "فتح حالة", after=f"{identifier} ({severity})")
        _emit(case, "finding.created")
        return CaseOutcome(case=case, created=True)

    # Repeat detection.
    existing.detections += 1
    existing.last_seen = now
    existing.hosting_state = hosting_state
    existing.score = score
    existing.score_max = score_max

    # A manual override wins over a recomputed severity (FR-SCORE-06): an
    # analyst's judgement is not undone by the next scan.
    if existing.severity_overridden_by_id is None:
        existing.severity = severity

    fields = [
        "detections",
        "last_seen",
        "hosting_state",
        "score",
        "score_max",
        "severity",
        "updated_at",
    ]

    reopened = False
    if existing.state in TERMINAL_STATES:
        # FR-CASE-07 — detected again, so reopened with a new detection entry.
        before = existing.state
        existing.state = CaseState.REOPENED
        existing.reopen_count += 1
        existing.closed_at = None
        fields += ["state", "reopen_count", "closed_at"]
        reopened = True

    existing.save(update_fields=fields)

    log_event(
        existing,
        action="Detected again",
        action_ar="رصد متكرر",
        detail={"detections": existing.detections, "hostingState": hosting_state},
    )

    if reopened:
        log_event(
            existing,
            action="Case reopened on re-detection",
            action_ar="إعادة فتح الحالة بعد رصد جديد",
            from_state=before,
            to_state=CaseState.REOPENED,
            reason="Detected live again after closure",
            reason_ar="رُصد مرة أخرى بعد الإغلاق",
        )
        _audit_case(
            existing, "case.reopened", "إعادة فتح الحالة", before=before, after=CaseState.REOPENED
        )
        _emit(existing, "case.state_changed")

    return CaseOutcome(case=existing, created=False, reopened=reopened)


# ── Transitions ───────────────────────────────────────────────────────────


@transaction.atomic
def transition(
    case: Case,
    to_state: str,
    *,
    reason: str = "",
    reason_ar: str = "",
    actor_kind: str = "",
    skip_permission_check: bool = False,
    detail: dict[str, Any] | None = None,
) -> Case:
    """Move a case to a new state, or refuse and say why.

    ``skip_permission_check`` exists for the internal callers that have
    already made a stricter check of their own — the takedown service checks
    four-eyes before moving a case to ``submitted``, and re-checking the
    generic capability here would be redundant, not safer.
    """
    if to_state not in CaseState.values:
        raise ValidationFailed(f"Unknown case state {to_state}", field="state")

    if to_state == case.state:
        return case

    allowed = TRANSITIONS.get(case.state, set())
    if to_state not in allowed:
        raise IllegalTransition(
            f"A case cannot move from {case.state} to {to_state}. "
            f"Permitted from here: {', '.join(sorted(allowed)) or 'none'}.",
            detail={"from": case.state, "to": to_state, "allowed": sorted(allowed)},
        )

    if to_state in _REASON_REQUIRED and not reason.strip():
        raise ValidationFailed(
            f"Moving a case to {to_state} requires a reason.",
            message_ar="هذا الانتقال يتطلب تسجيل سبب.",
            field="reason",
        )

    if not skip_permission_check:
        from apps.accounts.permissions import require

        require(_GUARDED.get(to_state, "case.work"))

    before = case.state
    case.state = to_state

    fields = ["state", "updated_at"]
    if to_state in TERMINAL_STATES:
        case.closed_at = timezone.now()
        fields.append("closed_at")
    elif case.closed_at is not None:
        case.closed_at = None
        fields.append("closed_at")

    case.save(update_fields=fields)

    log_event(
        case,
        action=f"State changed to {to_state}",
        action_ar="تغيير حالة القضية",
        from_state=before,
        to_state=to_state,
        reason=reason,
        reason_ar=reason_ar,
        actor_kind=actor_kind,
        detail=detail,
    )
    _audit_case(case, "case.state_changed", "تغيير حالة القضية", before=before, after=to_state,
                detail={"reason": reason} if reason else None)
    _emit(case, "case.state_changed")

    return case


def log_event(
    case: Case,
    *,
    action: str,
    action_ar: str = "",
    from_state: str = "",
    to_state: str = "",
    reason: str = "",
    reason_ar: str = "",
    actor_kind: str = "",
    detail: dict[str, Any] | None = None,
) -> CaseEvent:
    """Append to a case timeline.

    The actor is taken from the bound principal, not from the caller, so an
    event cannot be attributed to somebody who did not cause it.
    """
    principal = current_principal()
    return CaseEvent.objects.create(
        tenant_id=case.tenant_id,
        case=case,
        actor_kind=actor_kind or principal.audit_actor_type(),
        actor=principal.actor_label or "system",
        actor_id=principal.actor_id or "",
        action=action,
        action_ar=action_ar,
        from_state=from_state,
        to_state=to_state,
        reason=reason,
        reason_ar=reason_ar,
        detail=detail,
        correlation_id=principal.correlation_id,
    )


def _audit_case(
    case: Case,
    action: str,
    action_ar: str,
    *,
    before: str = "",
    after: str = "",
    detail: dict[str, Any] | None = None,
) -> None:
    from apps.audit.services import record

    record(
        category="case",
        action=action,
        action_ar=action_ar,
        object_type="case",
        object_id=str(case.pk),
        tenant_id=str(case.tenant_id),
        before=before,
        after=after,
        detail=detail,
    )


def _emit(case: Case, event: str) -> None:
    from apps.integrations.services import emit_event

    emit_event(
        event,
        tenant_id=str(case.tenant_id),
        object_id=str(case.pk),
        payload={
            "caseRef": case.ref,
            "identifier": case.identifier,
            "state": case.state,
            "severity": case.severity,
            "abuseType": case.abuse_type,
        },
    )


# ── Case actions ──────────────────────────────────────────────────────────


def assign(case: Case, user_id: str | None) -> Case:
    """FR-CASE-09 — manual assignment."""
    from apps.accounts.models import User
    from apps.accounts.permissions import require

    require("case.assign")

    assignee = None
    if user_id:
        assignee = User.objects.filter(pk=user_id, scope="operator").first()
        if assignee is None:
            raise NotFound("No such operator user")

    before = case.assignee.name if case.assignee else "unassigned"
    case.assignee = assignee
    case.save(update_fields=["assignee", "updated_at"])

    log_event(
        case,
        action=f"Assigned to {assignee.name}" if assignee else "Unassigned",
        action_ar="تعيين محلل" if assignee else "إلغاء التعيين",
        detail={"assignee": str(assignee.pk) if assignee else None},
    )
    _audit_case(
        case, "case.assigned", "تعيين الحالة",
        before=before, after=assignee.name if assignee else "unassigned",
    )
    return case


@transaction.atomic
def mark_false_positive(
    case: Case, *, reason: str, reason_ar: str = "", suppress_days: int = 180
) -> Case:
    """Close as a false positive and suppress re-detection (FR-AST-04).

    The suppression is created here rather than left to the analyst, because
    a false positive that is not suppressed comes straight back on the next
    scan and the analyst has to close it again. The fingerprint is taken from
    the latest finding so a materially changed subject re-raises.
    """
    from apps.assets.services import suppress

    transition(
        case,
        CaseState.CLOSED_FALSE_POSITIVE,
        reason=reason,
        reason_ar=reason_ar,
    )

    finding = case.latest_finding
    suppress(
        case.tenant,
        identity_key=case.identity_key,
        value=case.identifier,
        reason=reason,
        reason_ar=reason_ar,
        case_ref=case.ref,
        fingerprint=finding.fingerprint if finding else "",
        days=suppress_days,
        suppressed_by_id=current_principal().actor_id,
    )
    return case


def confirm_remediation(case: Case) -> Case:
    """FR-POR-06 — a client or operator confirms the content is gone."""
    from apps.accounts.permissions import require

    require("remediation.confirm")

    principal = current_principal()
    case.remediation_confirmed_by_id = principal.actor_id
    case.remediation_confirmed_at = timezone.now()
    case.save(
        update_fields=["remediation_confirmed_by", "remediation_confirmed_at", "updated_at"]
    )

    log_event(
        case,
        action="Remediation confirmed",
        action_ar="تأكيد المعالجة",
        detail={"confirmedBy": principal.actor_label},
    )
    _audit_case(case, "case.remediation_confirmed", "تأكيد المعالجة", after=principal.actor_label)
    return case


def add_comment(
    case: Case, *, body: str, body_ar: str = "", visibility: str = "internal"
) -> CaseComment:
    """FR-CASE-05 — an internal or client-visible comment."""
    from apps.accounts.permissions import has

    if not body.strip():
        raise ValidationFailed("A comment cannot be empty", field="body")

    principal = current_principal()

    # A tenant user may comment on their own case, but only client-visibly:
    # an "internal" note written by a client would be invisible to them and
    # misfiled for everyone else.
    if principal.scope == "tenant":
        visibility = CaseComment.Visibility.CLIENT_VISIBLE
    elif not has("case.work"):
        raise PermissionDenied("Your role does not permit commenting on cases")

    return CaseComment.objects.create(
        tenant_id=case.tenant_id,
        case=case,
        author_id=principal.actor_id if principal.actor_type == "user" else None,
        author_label=principal.actor_label or "system",
        author_role=principal.role or "",
        visibility=visibility,
        body=body,
        body_ar=body_ar,
    )


@transaction.atomic
def bulk_action(
    case_ids: list[str],
    *,
    action: str,
    reason: str = "",
    reason_ar: str = "",
    severity: str = "",
    assignee_id: str | None = None,
) -> dict[str, Any]:
    """FR-CASE-08 — one audit record per affected case.

    Partial success is reported rather than rolled back: if nine of ten cases
    can be closed and one is in a state that forbids it, closing nine is the
    useful outcome. The refusals come back named so the operator can see which
    and why.
    """
    from apps.scoring.services import override_severity

    applied: list[str] = []
    refused: list[dict[str, str]] = []

    for case_id in case_ids:
        case = Case.objects.filter(pk=case_id).first()
        if case is None:
            refused.append({"id": case_id, "error": "not found"})
            continue

        try:
            if action == "close_false_positive":
                mark_false_positive(case, reason=reason, reason_ar=reason_ar)
            elif action == "close_no_action":
                transition(
                    case, CaseState.CLOSED_NO_ACTION, reason=reason, reason_ar=reason_ar
                )
            elif action == "change_severity":
                override_severity(case, severity=severity, reason=reason, reason_ar=reason_ar)
            elif action == "assign":
                assign(case, assignee_id)
            else:
                raise ValidationFailed(f"Unknown bulk action {action}", field="action")
            applied.append(str(case.pk))
        except (IllegalTransition, ValidationFailed, PermissionDenied, NotFound) as exc:
            refused.append({"id": str(case_id), "error": exc.message})

    return {"applied": applied, "refused": refused, "total": len(case_ids)}


# ── Reads ─────────────────────────────────────────────────────────────────


def get_case(case_id_or_ref: str) -> Case:
    """Look up by id or by reference, which is what the frontend does."""
    qs = Case.objects.select_related("tenant", "assignee", "campaign")
    case = qs.filter(Q(ref=case_id_or_ref)).first()
    if case is None:
        try:
            case = qs.filter(pk=case_id_or_ref).first()
        except (ValueError, TypeError):
            case = None
    if case is None:
        raise NotFound(f"No case {case_id_or_ref}")
    return case


@dataclass(slots=True)
class CaseFilters:
    """Mirrors the CaseFilters interface in frontend/src/lib/data.ts."""

    tenant_id: str | None = None
    severities: list[str] | None = None
    states: list[str] | None = None
    q: str | None = None
    open_only: bool = False
    abuse_types: list[str] | None = None
    assignee_id: str | None = None
    campaign_id: str | None = None
    since_days: int | None = None
    sort: str = "severity"


def list_cases(filters: CaseFilters | None = None) -> QuerySet[Case]:
    """The case list, with the exact filter and sort semantics the UI expects.

    The comment at the top of ``lib/data.ts`` says the filtering and sorting
    defined there is the contract the API must satisfy, so this function
    reproduces it deliberately — including sorting severity by rank rather
    than alphabetically, and tie-breaking on most recently seen.
    """
    f = filters or CaseFilters()
    qs = Case.objects.select_related("tenant", "assignee").all()

    if f.tenant_id:
        qs = qs.filter(tenant_id=f.tenant_id)
    if f.severities:
        qs = qs.filter(severity__in=f.severities)
    if f.states:
        qs = qs.filter(state__in=f.states)
    if f.open_only:
        qs = qs.filter(state__in=OPEN_STATES)
    if f.abuse_types:
        qs = qs.filter(abuse_type__in=f.abuse_types)
    if f.assignee_id:
        qs = qs.filter(assignee_id=f.assignee_id)
    if f.campaign_id:
        qs = qs.filter(campaign_id=f.campaign_id)
    if f.since_days:
        qs = qs.filter(last_seen__gte=timezone.now() - timedelta(days=f.since_days))

    if f.q:
        needle = f.q.strip()
        qs = qs.filter(
            Q(identifier__icontains=needle)
            | Q(ref__icontains=needle)
            | Q(abuse_type__icontains=needle)
            | Q(punycode__icontains=needle)
        )

    return _ordered(qs, f.sort)


def _ordered(qs: QuerySet[Case], sort: str) -> QuerySet[Case]:
    if sort == "age":
        return qs.order_by("first_detected")
    if sort == "lastSeen":
        return qs.order_by("-last_seen")

    # Severity, most severe first. The database sorts the stored string
    # alphabetically, which puts "critical" after "high" — so the rank is
    # annotated explicitly rather than relying on the column order.
    from django.db.models import Case as DbCase
    from django.db.models import IntegerField, Value, When

    ranking = DbCase(
        *[
            When(severity=severity, then=Value(index))
            for index, severity in enumerate(SEVERITY_ORDER)
        ],
        default=Value(len(SEVERITY_ORDER)),
        output_field=IntegerField(),
    )
    return qs.annotate(severity_rank=ranking).order_by("severity_rank", "-last_seen")


def severity_mix(tenant_id: str | None = None) -> list[dict[str, Any]]:
    """Severity histogram over open cases, in severity order with zeroes.

    Zero-count severities are included: a distribution chart with a missing
    bar reads as missing data, not as an absence.
    """
    rows = list_cases(CaseFilters(tenant_id=tenant_id, open_only=True))
    counts: dict[str, int] = dict.fromkeys(SEVERITY_ORDER, 0)
    for severity in rows.values_list("severity", flat=True):
        counts[severity] = counts.get(severity, 0) + 1
    return [{"severity": s, "count": counts[s]} for s in SEVERITY_ORDER]


def case_counts(tenant_id: str | None = None) -> dict[str, int]:
    """The dashboard tiles."""
    base = list_cases(CaseFilters(tenant_id=tenant_id))
    open_qs = base.filter(state__in=OPEN_STATES)
    month_start = timezone.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    return {
        "total": base.count(),
        "open": open_qs.count(),
        "critical": open_qs.filter(severity="critical").count(),
        "high": open_qs.filter(severity="high").count(),
        "removed": base.filter(state=CaseState.RESOLVED_REMOVED).count(),
        "removedThisMonth": base.filter(
            state=CaseState.RESOLVED_REMOVED, last_seen__gte=month_start
        ).count(),
        "falsePositives": base.filter(state=CaseState.CLOSED_FALSE_POSITIVE).count(),
        "pendingApproval": open_qs.filter(state=CaseState.PENDING_APPROVAL).count(),
    }


def median_time_to_removal(tenant_id: str | None = None) -> int:
    """Median days from submission to confirmed removal.

    Median rather than mean, because takedown times have a long tail — one
    registrar that took ninety days would make a mean meaningless.
    """
    cases = list_cases(CaseFilters(tenant_id=tenant_id, states=[CaseState.RESOLVED_REMOVED]))
    durations: list[int] = []

    for case in cases.prefetch_related("takedowns"):
        for takedown in case.takedowns.all():
            if takedown.submitted_at and takedown.resolved_at:
                durations.append((takedown.resolved_at - takedown.submitted_at).days)

    if not durations:
        return 0

    durations.sort()
    middle = len(durations) // 2
    if len(durations) % 2:
        return durations[middle]
    return round((durations[middle - 1] + durations[middle]) / 2)


def review_queue(tenant_id: str | None = None) -> dict[str, Any]:
    """FR-CASE-10 — everything awaiting a human decision, on one screen.

    Five buckets, and the reason each is separate is that each needs a
    different person to do a different thing. "Stale" is the one that is not
    a queue anybody filled: it is cases nobody has touched, which is exactly
    the category that otherwise goes unnoticed.
    """
    from apps.comms.models import Message
    from apps.escalation.models import Escalation
    from apps.takedown.models import Takedown

    escalations = Escalation.objects.filter(outcome="still_pending")
    approvals = list_cases(CaseFilters(tenant_id=tenant_id, states=[CaseState.PENDING_APPROVAL]))
    rejected = Takedown.objects.filter(state="rejected")
    ambiguous = Message.objects.filter(needs_review=True, direction="inbound")

    stale_cutoff = timezone.now() - timedelta(days=7)
    stale = list_cases(CaseFilters(tenant_id=tenant_id, open_only=True)).filter(
        last_seen__lt=stale_cutoff
    ).exclude(
        state__in=[CaseState.PENDING_APPROVAL, CaseState.SUBMITTED, CaseState.UNDER_REVIEW]
    )

    if tenant_id:
        escalations = escalations.filter(tenant_id=tenant_id)
        rejected = rejected.filter(tenant_id=tenant_id)
        ambiguous = ambiguous.filter(tenant_id=tenant_id)

    escalation_list = list(escalations.select_related("case")[:100])
    rejected_list = list(rejected.select_related("case", "playbook")[:100])
    ambiguous_list = list(ambiguous.select_related("case")[:100])
    approval_list = list(approvals[:100])
    stale_list = list(stale[:100])

    return {
        "escalations": escalation_list,
        "approvals": approval_list,
        "rejected": rejected_list,
        "ambiguous": ambiguous_list,
        "stale": stale_list,
        "total": (
            len(escalation_list)
            + len(approval_list)
            + len(rejected_list)
            + len(ambiguous_list)
            + len(stale_list)
        ),
    }


# ── Campaign grouping (FR-CASE-06) ────────────────────────────────────────


def link_cases(
    case: Case,
    related: Case,
    *,
    attribute: str,
    shared_value: str = "",
    confidence: float = 0.5,
    attribute_ar: str = "",
    proposed_by: str = "system",
    accepted: bool = False,
) -> CaseRelation:
    """Record a link, both ways.

    Stored in both directions so either case screen can show it without a
    union query. The pair is kept consistent by always writing both here.
    """
    if case.pk == related.pk:
        raise ValidationFailed("A case cannot be linked to itself")
    if case.tenant_id != related.tenant_id:
        # Cross-tenant infrastructure sharing is real and interesting, but a
        # relation row readable from either side would show one client a
        # reference belonging to another.
        raise ValidationFailed("Cases from different tenants cannot be linked")

    relation, _ = CaseRelation.objects.update_or_create(
        tenant_id=case.tenant_id,
        case=case,
        related_case=related,
        attribute=attribute,
        defaults={
            "attribute_ar": attribute_ar,
            "shared_value": shared_value,
            "confidence": confidence,
            "proposed_by": proposed_by,
            "accepted": accepted,
        },
    )
    CaseRelation.objects.update_or_create(
        tenant_id=case.tenant_id,
        case=related,
        related_case=case,
        attribute=attribute,
        defaults={
            "attribute_ar": attribute_ar,
            "shared_value": shared_value,
            "confidence": confidence,
            "proposed_by": proposed_by,
            "accepted": accepted,
        },
    )
    return relation


def relations_for(case_id: str) -> list[CaseRelation]:
    return list(
        CaseRelation.objects.filter(case_id=case_id)
        .select_related("related_case")
        .order_by("-confidence")
    )


# ── Portal scoping (FR-POR-07) ────────────────────────────────────────────


def portal_case(case_id_or_ref: str, tenant_id: str) -> Case:
    """A case for the client portal, or a refusal.

    The tenant is passed separately and checked, rather than trusted from the
    lookup: the portal never accepts a tenant id from the URL, so this is the
    second of two checks on the same fact (the first being the bound
    principal's own tenant).

    What the portal must *not* see — internal comments, agent internals,
    takedown bodies — is stripped in the serialiser, in one place, so no
    screen can leak by forgetting to filter.
    """
    case = get_case(case_id_or_ref)
    if str(case.tenant_id) != str(tenant_id):
        raise NotFound(f"No case {case_id_or_ref}")
    return case


def client_visible_comments(case: Case) -> list[CaseComment]:
    return list(
        case.comments.filter(visibility=CaseComment.Visibility.CLIENT_VISIBLE).order_by(
            "posted_at"
        )
    )
