"""Takedown service layer: playbook selection, drafting, approval, submission.

The approval gate is the part of this module that carries the most weight, and
it is three separate checks that people often collapse into one:

1. **Role.** Only an approver or a super_admin may approve (§3.3, where the
   analyst row is a hard ❌, not a blank). AC-M3-02.
2. **Separation of duties.** The user who drafted or last edited the draft may
   not approve it, when the tenant has ``four_eyes_required`` set — which is
   the default, and disabling it is an audited configuration change
   (FR-RBAC-01). AC-M3-03.
3. **Authority to act.** The tenant must hold a valid brand-seed
   authorisation, or submission is blocked (FR-TEN-06).

All three are enforced server-side here, not in the API layer, so a management
command or a bulk action cannot route around them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.utils import timezone

from apps.common.context import current_principal
from apps.common.enums import (
    AbuseType,
    CaseState,
    Locale,
    PlaybookKind,
    TakedownChannel,
    TakedownState,
)
from apps.common.errors import Conflict, NotFound, PermissionDenied, ValidationFailed
from apps.tenancy.models import LimitName

from .models import Playbook, PlaybookOutcome, Takedown, TakedownEvent

#: Takedown state machine. Submission is the one-way door: once a request has
#: gone to a provider it cannot return to `drafted`, because the provider has
#: already seen it. `withdrawn` is the honest way back.
TRANSITIONS: dict[str, set[str]] = {
    TakedownState.DRAFTED: {
        TakedownState.PENDING_APPROVAL,
        TakedownState.WITHDRAWN,
    },
    TakedownState.PENDING_APPROVAL: {
        TakedownState.APPROVED,
        # An approver sending it back for rework.
        TakedownState.DRAFTED,
        TakedownState.WITHDRAWN,
    },
    TakedownState.APPROVED: {TakedownState.SUBMITTED, TakedownState.WITHDRAWN},
    TakedownState.SUBMITTED: {
        TakedownState.ACKNOWLEDGED,
        TakedownState.UNDER_REVIEW,
        TakedownState.REMOVED,
        TakedownState.REJECTED,
        TakedownState.NO_RESPONSE,
        TakedownState.ESCALATED,
    },
    TakedownState.ACKNOWLEDGED: {
        TakedownState.UNDER_REVIEW,
        TakedownState.REMOVED,
        TakedownState.REJECTED,
        TakedownState.NO_RESPONSE,
        TakedownState.ESCALATED,
    },
    TakedownState.UNDER_REVIEW: {
        TakedownState.REMOVED,
        TakedownState.REJECTED,
        TakedownState.NO_RESPONSE,
        TakedownState.ESCALATED,
    },
    TakedownState.NO_RESPONSE: {TakedownState.ESCALATED, TakedownState.WITHDRAWN},
    TakedownState.ESCALATED: {
        TakedownState.REMOVED,
        TakedownState.REJECTED,
        TakedownState.NO_RESPONSE,
    },
    TakedownState.REMOVED: set(),
    TakedownState.REJECTED: {TakedownState.ESCALATED},
    TakedownState.WITHDRAWN: set(),
}

#: Which case state each takedown state implies. The two machines advance
#: together; this map is the only place the correspondence is written down.
CASE_STATE_FOR: dict[str, str] = {
    TakedownState.DRAFTED: CaseState.TAKEDOWN_DRAFTED,
    TakedownState.PENDING_APPROVAL: CaseState.PENDING_APPROVAL,
    TakedownState.SUBMITTED: CaseState.SUBMITTED,
    TakedownState.ACKNOWLEDGED: CaseState.UNDER_REVIEW,
    TakedownState.UNDER_REVIEW: CaseState.UNDER_REVIEW,
    TakedownState.REMOVED: CaseState.RESOLVED_REMOVED,
    TakedownState.REJECTED: CaseState.RESOLVED_REJECTED,
}


# ── Playbook selection (FR-ADM-11) ────────────────────────────────────────


def select_playbook(case, *, finding=None) -> Playbook:
    """Choose the playbook for a case.

    Preference order is deliberate: the registrar is the most effective lever
    for a look-alike domain, because suspending the domain removes every page
    on it at once, where the hosting provider only removes one site. Social
    and app-store cases have no registrar, so they fall to their own kinds.
    """
    finding = finding or case.latest_finding
    candidates = list(Playbook.objects.filter(is_active=True))

    applicable = [p for p in candidates if p.applies_to_abuse_type(case.abuse_type)]
    if not applicable:
        applicable = candidates

    def score(playbook: Playbook) -> tuple[int, float]:
        # Match on the named registrar first; then prefer kinds by leverage;
        # then prefer the playbook with the better observed removal rate.
        named = 0
        if finding and finding.registrar and playbook.provider.lower() in finding.registrar.lower():
            named = -2
        kind_rank = {
            "registrar": 0, "registry": 1, "hosting": 2,
            "cdn": 3, "social": 1, "app_store": 1,
        }.get(playbook.kind, 4)
        outcome = getattr(playbook, "outcome", None)
        removal_rate = outcome.removal_rate if outcome else 0.0
        return (named + kind_rank, -removal_rate)

    applicable.sort(key=score)
    if not applicable:
        raise NotFound(
            "No takedown playbook is configured for this abuse type. An "
            "operator administrator can add one."
        )
    return applicable[0]


# ── Drafting ──────────────────────────────────────────────────────────────


@dataclass(slots=True)
class DraftResult:
    takedown: Takedown
    agent_invocation_id: str | None = None


@transaction.atomic
def draft(
    case,
    *,
    playbook: Playbook | None = None,
    use_agent: bool = True,
    subject: str = "",
    body: str = "",
    subject_ar: str = "",
    body_ar: str = "",
    language: str = "",
) -> DraftResult:
    """Create a draft and move the case to ``takedown_drafted``.

    The agent drafts when available; a template renders when it is not
    (FR-AI-10 again — the takedown path must work with the model gateway
    down). Explicit text always wins over both, because an analyst who has
    written the request means it.
    """
    from apps.accounts.permissions import require

    require("takedown.draft")

    if case.state not in {
        CaseState.CONFIRMED,
        CaseState.TAKEDOWN_DRAFTED,
        CaseState.RESOLVED_REJECTED,
        CaseState.REOPENED,
    }:
        raise Conflict(
            f"A takedown can only be drafted for a confirmed case; this one is "
            f"{case.state}.",
            message_ar="لا يمكن إعداد طلب إزالة إلا لحالة مؤكدة.",
            field="state",
        )

    chosen = playbook or select_playbook(case)
    principal = current_principal()
    invocation_id: str | None = None

    if not (subject and body):
        if use_agent:
            from adapters.base import AdapterUnavailable
            from apps.agents.services import run_takedown_draft

            try:
                result = run_takedown_draft(case=case, playbook=chosen)
                invocation_id = str(result.invocation.pk)
                if result.valid and result.output:
                    subject = subject or result.output.get("subject", "")
                    body = body or result.output.get("body", "")
                    subject_ar = subject_ar or result.output.get("subjectAr", "")
                    body_ar = body_ar or result.output.get("bodyAr", "")
            except AdapterUnavailable:
                pass

        if not (subject and body):
            rendered = render_from_template(case, chosen)
            subject = subject or rendered["subject"]
            body = body or rendered["body"]
            subject_ar = subject_ar or rendered["subject_ar"]
            body_ar = body_ar or rendered["body_ar"]

    manifest = build_manifest(case)

    takedown = Takedown.objects.create(
        tenant_id=case.tenant_id,
        case=case,
        playbook=chosen,
        state=TakedownState.DRAFTED,
        channel=chosen.channel,
        language=language or (chosen.language if chosen.language != "both" else "en"),
        subject=subject,
        subject_ar=subject_ar,
        body=body,
        body_ar=body_ar,
        drafted_by_id=principal.actor_id if principal.actor_type == "user" else None,
        evidence_manifest=manifest,
        escalate_after_days=chosen.escalate_after_days,
        # Every submission is a sandbox submission until the operator turns it
        # off deliberately. The safe default is the one that cannot email a
        # real abuse desk by accident during a demo.
        sandbox=True,
    )

    _event(takedown, "Takedown drafted", "إعداد طلب إزالة", to_state=TakedownState.DRAFTED)
    _advance_case(takedown, TakedownState.DRAFTED)
    _audit(takedown, "takedown.drafted", "إعداد طلب إزالة", after=chosen.provider)

    return DraftResult(takedown=takedown, agent_invocation_id=invocation_id)


def render_from_template(case, playbook: Playbook) -> dict[str, str]:
    """Render a draft from the playbook template, with no model involved.

    Deliberately plain substitution rather than Jinja2: a playbook template is
    operator-editable content, and giving operator-editable content a full
    template engine with attribute access is how a configuration screen turns
    into a code-execution surface.
    """
    finding = case.latest_finding
    values = {
        "identifier": case.identifier,
        "punycode": case.punycode or case.identifier,
        "case_ref": case.ref,
        "tenant_name": case.tenant.name,
        "tenant_name_ar": case.tenant.name_ar,
        "abuse_type": case.get_abuse_type_display(),
        "severity": case.get_severity_display(),
        "first_detected": f"{case.first_detected:%Y-%m-%d}",
        "registrar": (finding.registrar if finding else "") or "unknown",
        "ip": (finding.ip if finding else "") or "unknown",
        "provider": playbook.provider,
        "policy_citation": playbook.policy_citation or "your acceptable-use policy",
        "evidence_count": str(case.evidence_objects.count()),
    }

    def fill(template: str, fallback: str) -> str:
        text = template or fallback
        for key, value in values.items():
            text = text.replace("{{" + key + "}}", str(value))
        return text

    return {
        "subject": fill(
            playbook.subject_template,
            "Abuse report: unauthorised use of a protected brand on {{identifier}}",
        ),
        "body": fill(
            playbook.body_template,
            "Dear {{provider}} abuse team,\n\n"
            "We act on behalf of {{tenant_name}}, the rights holder of the brand "
            "reproduced on {{identifier}} ({{punycode}}).\n\n"
            "Our reference is {{case_ref}}. The content was first observed on "
            "{{first_detected}} and is classified as {{abuse_type}}.\n\n"
            "{{evidence_count}} evidence object(s) are enumerated in the attached "
            "manifest, each with its SHA-256 digest.\n\n"
            "We request removal or suspension in accordance with "
            "{{policy_citation}}.\n\n"
            "Regards,\nBrand Protection Operations\n"
            f"{settings.BRAND['name']}",
        ),
        "subject_ar": fill(
            playbook.subject_template_ar,
            "تقرير إساءة استخدام: استخدام غير مصرح به لعلامة تجارية على {{identifier}}",
        ),
        "body_ar": fill(
            playbook.body_template_ar,
            "إلى فريق مكافحة الإساءة في {{provider}}،\n\n"
            "نتصرف بالنيابة عن {{tenant_name_ar}}، مالك حقوق العلامة التجارية "
            "المستخدمة على {{identifier}}.\n\n"
            "رقم مرجعنا {{case_ref}}. تم رصد المحتوى أول مرة في {{first_detected}}.\n\n"
            "الأدلة مُدرجة في البيان المرفق مع بصمة SHA-256 لكل عنصر.\n\n"
            "نطلب الإزالة أو التعليق وفقاً لـ {{policy_citation}}.\n\n"
            "مع التحية،\nعمليات حماية العلامة التجارية\n"
            f"{settings.BRAND['name_ar_phrase']}",
        ),
    }


def build_manifest(case) -> list[dict[str, Any]]:
    """The evidence manifest, verified as it is built (FR-CAP-03).

    Verification happens here because a manifest is a claim about what the
    evidence is, and sending a provider a hash that no longer matches the
    stored object would be worse than sending nothing.
    """
    from apps.evidence.services import read_plaintext

    manifest: list[dict[str, Any]] = []

    for obj in case.evidence_objects.order_by("chain_index"):
        verified = True
        try:
            read_plaintext(obj, verify=True)
        except Exception:  # noqa: BLE001
            verified = False

        manifest.append(
            {
                "evidenceId": str(obj.pk),
                "kind": obj.kind,
                "label": obj.note or obj.get_kind_display(),
                "labelAr": obj.note_ar or obj.get_kind_display(),
                "sha256": obj.sha256,
                "chainIndex": obj.chain_index,
                "capturedAt": obj.captured_at.isoformat(),
                "byteSize": obj.byte_size,
                "verified": verified,
            }
        )

    return manifest


@transaction.atomic
def edit_draft(
    takedown: Takedown,
    *,
    subject: str | None = None,
    body: str | None = None,
    subject_ar: str | None = None,
    body_ar: str | None = None,
) -> Takedown:
    """Edit a draft, recording who last touched it.

    ``last_edited_by`` is what makes four-eyes hold against a subtler route:
    an approver could otherwise rewrite a colleague's draft into their own
    words and then approve it, having technically not been the drafter.
    """
    from apps.accounts.permissions import require

    require("takedown.draft")

    if takedown.state not in {TakedownState.DRAFTED, TakedownState.PENDING_APPROVAL}:
        raise Conflict(
            f"A takedown in state {takedown.state} can no longer be edited.",
            message_ar="لا يمكن تعديل الطلب في هذه المرحلة.",
        )

    principal = current_principal()
    fields = ["last_edited_by", "updated_at"]

    for field, value in (
        ("subject", subject), ("body", body),
        ("subject_ar", subject_ar), ("body_ar", body_ar),
    ):
        if value is not None:
            setattr(takedown, field, value)
            fields.append(field)

    takedown.last_edited_by_id = principal.actor_id if principal.actor_type == "user" else None
    takedown.save(update_fields=fields)

    _event(takedown, "Draft edited", "تعديل المسودة")
    _audit(takedown, "takedown.edited", "تعديل طلب الإزالة")
    return takedown


# ── Approval (FR-RBAC-01, AC-M3-02, AC-M3-03) ─────────────────────────────


def request_approval(takedown: Takedown) -> Takedown:
    """Move a draft into the approval queue."""
    from apps.accounts.permissions import require

    require("takedown.draft")
    _transition(takedown, TakedownState.PENDING_APPROVAL, "Submitted for approval",
                "إرسال للاعتماد")
    return takedown


@transaction.atomic
def approve(takedown: Takedown, *, note: str = "") -> Takedown:
    """Approve a pending takedown, enforcing all three gates."""
    from apps.accounts.permissions import assert_not_self_approval, require

    # Gate 1: role. An analyst reaching here is refused server-side.
    require("takedown.approve")

    if takedown.state != TakedownState.PENDING_APPROVAL:
        raise Conflict(
            f"Only a takedown pending approval can be approved; this one is "
            f"{takedown.state}.",
            message_ar="لا يمكن اعتماد الطلب في هذه المرحلة.",
        )

    # Gate 2: separation of duties, when the tenant requires it.
    if takedown.case.tenant.four_eyes_required:
        assert_not_self_approval(str(takedown.drafted_by_id) if takedown.drafted_by_id else None)
        assert_not_self_approval(
            str(takedown.last_edited_by_id) if takedown.last_edited_by_id else None
        )

    principal = current_principal()
    takedown.approved_by_id = principal.actor_id
    takedown.approved_at = timezone.now()
    takedown.save(update_fields=["approved_by", "approved_at", "updated_at"])

    _transition(
        takedown, TakedownState.APPROVED, "Takedown approved", "اعتماد طلب الإزالة",
        note=note, human_decision=True,
    )
    return takedown


def reject_draft(takedown: Takedown, *, reason: str, reason_ar: str = "") -> Takedown:
    """Send a draft back for rework."""
    from apps.accounts.permissions import require

    require("takedown.approve")

    if not reason.strip():
        raise ValidationFailed(
            "Say why the draft is being sent back.",
            message_ar="يجب توضيح سبب إعادة المسودة.",
            field="reason",
        )

    _transition(
        takedown, TakedownState.DRAFTED, "Draft returned for rework",
        "إعادة المسودة للتعديل", note=reason, human_decision=True,
    )
    return takedown


# ── Submission ────────────────────────────────────────────────────────────


@transaction.atomic
def submit(takedown: Takedown, *, sandbox: bool | None = None) -> Takedown:
    """Send an approved takedown through its channel.

    Gate 3 is here: the tenant must hold a valid brand-seed authorisation
    (FR-TEN-06). It is checked at submission rather than at drafting, because
    the question is whether we were authorised *when we acted*, and an
    authorisation can expire between the two.
    """
    from apps.accounts.permissions import require
    from apps.tenancy.quotas import enforce_count_limit
    from apps.tenancy.services import assert_may_submit_takedowns

    require("takedown.submit")

    if takedown.state != TakedownState.APPROVED:
        raise Conflict(
            f"Only an approved takedown can be submitted; this one is "
            f"{takedown.state}.",
            message_ar="لا يمكن تقديم الطلب قبل اعتماده.",
        )

    tenant = takedown.case.tenant

    if takedown.playbook.requires_brand_seed:
        assert_may_submit_takedowns(tenant)

    # The monthly allowance is checked at submission, which FR-QTA-04 names
    # as the point of use. A sandbox submission does not consume it.
    use_sandbox = takedown.sandbox if sandbox is None else sandbox
    if not use_sandbox:
        enforce_count_limit(tenant, LimitName.TAKEDOWNS)

    if takedown.channel == "web_form_manual":
        # DEV-05 excludes automating web forms. The honest outcome is to mark
        # it submitted for manual lodging and tell the operator, not to
        # pretend something was sent.
        takedown.sandbox = use_sandbox
        takedown.submitted_at = timezone.now()
        takedown.consumed_quota = not use_sandbox
        takedown.save(
            update_fields=["sandbox", "submitted_at", "consumed_quota", "updated_at"]
        )
        _transition(
            takedown, TakedownState.SUBMITTED,
            "Prepared for manual lodging via web form",
            "جاهز للتقديم اليدوي عبر النموذج",
            human_decision=True,
        )
        return takedown

    from apps.comms.services import send_takedown

    result = send_takedown(takedown)

    if not result.accepted:
        # Work is never discarded silently (FR-QTA-05 / FR-SCH-06). The
        # takedown stays approved and visible, and the error is recorded.
        _event(
            takedown,
            f"Submission failed: {result.error}",
            "فشل التقديم",
            note=result.error,
        )
        raise Conflict(
            f"The takedown could not be sent: {result.error}. It remains "
            "approved and will be retried.",
            message_ar="تعذر إرسال الطلب. سيبقى معتمداً وسيُعاد المحاولة.",
        )

    takedown.sandbox = use_sandbox
    takedown.submitted_at = result.sent_at or timezone.now()
    takedown.message_id = result.message_id
    takedown.consumed_quota = not use_sandbox
    # The manifest is frozen at submission: it describes what was actually
    # sent, and re-deriving it later would make it describe something else.
    takedown.evidence_manifest = takedown.evidence_manifest or build_manifest(takedown.case)
    takedown.save(
        update_fields=[
            "sandbox", "submitted_at", "message_id", "consumed_quota",
            "evidence_manifest", "updated_at",
        ]
    )

    _transition(
        takedown, TakedownState.SUBMITTED, "Takedown submitted", "تقديم طلب الإزالة",
        human_decision=True,
    )

    _bump_outcome(takedown.playbook, submitted=1)

    from apps.integrations.services import emit_event

    emit_event(
        "takedown.submitted",
        tenant_id=str(takedown.tenant_id),
        object_id=str(takedown.pk),
        payload={
            "caseRef": takedown.case.ref,
            "provider": takedown.playbook.provider,
            "sandbox": takedown.sandbox,
        },
    )
    return takedown


def record_provider_response(
    takedown: Takedown, *, intent: str, note: str = ""
) -> Takedown:
    """Advance a takedown from a classified provider reply (AC-M3-04).

    Only the unambiguous intents move a state. An ambiguous reply reaches
    here as nothing at all — the comms layer routes it to human review
    instead (AC-M3-08), which is the behaviour the specification asks for in
    preference to a guess.
    """
    mapping = {
        "acknowledgement": TakedownState.ACKNOWLEDGED,
        "more_info": TakedownState.UNDER_REVIEW,
        "removed": TakedownState.REMOVED,
        "rejected": TakedownState.REJECTED,
    }
    target = mapping.get(intent)
    if target is None:
        return takedown

    if target not in TRANSITIONS.get(takedown.state, set()):
        return takedown

    if target == TakedownState.REMOVED:
        takedown.resolved_at = timezone.now()
        takedown.save(update_fields=["resolved_at", "updated_at"])
        _bump_outcome(takedown.playbook, removed=1, hours=_hours_open(takedown))
    elif target == TakedownState.REJECTED:
        takedown.resolved_at = timezone.now()
        takedown.rejection_reason = note[:2000]
        takedown.save(update_fields=["resolved_at", "rejection_reason", "updated_at"])
        _bump_outcome(takedown.playbook, rejected=1)

    _transition(
        takedown, target, f"Provider response: {intent}", "رد من الجهة المعنية", note=note
    )

    if target in {TakedownState.REMOVED, TakedownState.REJECTED}:
        from apps.integrations.services import emit_event

        emit_event(
            "takedown.resolved",
            tenant_id=str(takedown.tenant_id),
            object_id=str(takedown.pk),
            payload={
                "caseRef": takedown.case.ref,
                "outcome": target,
                "provider": takedown.playbook.provider,
                "daysOpen": takedown.days_open,
            },
        )

    return takedown


def escalate(takedown: Takedown, *, reason: str = "") -> Takedown:
    """FR-TKD — escalate a takedown the provider has not acted on."""
    takedown.escalated_at = timezone.now()
    takedown.save(update_fields=["escalated_at", "updated_at"])
    _transition(
        takedown,
        TakedownState.ESCALATED,
        f"Escalated: {takedown.playbook.escalation_path or 'per playbook'}",
        "تصعيد الطلب",
        note=reason,
    )
    return takedown


def due_for_escalation() -> list[Takedown]:
    """Submitted takedowns past their playbook's escalation window.

    The caller must have a context bound — either a tenant, or a system or
    operator principal that has widened. The scoping manager narrows at
    access time, so an unbound caller gets an empty list rather than every
    tenant's takedowns.
    """
    return [
        t
        for t in Takedown.objects.filter(
            state__in=[TakedownState.SUBMITTED, TakedownState.ACKNOWLEDGED,
                       TakedownState.UNDER_REVIEW],
            escalated_at__isnull=True,
            submitted_at__isnull=False,
        ).select_related("playbook", "case")
        if t.due_for_escalation
    ]


# ── Internals ─────────────────────────────────────────────────────────────


def _transition(
    takedown: Takedown,
    to_state: str,
    action: str,
    action_ar: str,
    *,
    note: str = "",
    human_decision: bool = False,
) -> None:
    allowed = TRANSITIONS.get(takedown.state, set())
    if to_state not in allowed:
        raise Conflict(
            f"A takedown cannot move from {takedown.state} to {to_state}. "
            f"Permitted: {', '.join(sorted(allowed)) or 'none'}.",
            detail={"from": takedown.state, "to": to_state, "allowed": sorted(allowed)},
        )

    before = takedown.state
    takedown.state = to_state
    takedown.save(update_fields=["state", "updated_at"])

    _event(takedown, action, action_ar, from_state=before, to_state=to_state, note=note)
    _advance_case(takedown, to_state)
    _audit(
        takedown,
        f"takedown.{to_state}",
        action_ar,
        before=before,
        after=to_state,
        human_decision=human_decision,
        note=note,
    )


def _advance_case(takedown: Takedown, takedown_state: str) -> None:
    """Move the case to the state this takedown state implies.

    Permission checks are skipped: the takedown gate that got us here is
    stricter than the generic case-work capability, so re-checking the weaker
    one would only be able to produce a spurious refusal.
    """
    from apps.cases.services import transition as case_transition

    target = CASE_STATE_FOR.get(takedown_state)
    if target is None or takedown.case.state == target:
        return

    from apps.cases.services import TRANSITIONS as CASE_TRANSITIONS

    if target not in CASE_TRANSITIONS.get(takedown.case.state, set()):
        return

    case_transition(
        takedown.case,
        target,
        reason=f"Takedown {takedown_state}",
        reason_ar="تغيير حالة طلب الإزالة",
        skip_permission_check=True,
    )


def _event(
    takedown: Takedown,
    action: str,
    action_ar: str,
    *,
    from_state: str = "",
    to_state: str = "",
    note: str = "",
) -> TakedownEvent:
    principal = current_principal()
    return TakedownEvent.objects.create(
        tenant_id=takedown.tenant_id,
        takedown=takedown,
        actor_kind=principal.audit_actor_type(),
        actor=principal.actor_label or "system",
        action=action,
        action_ar=action_ar,
        from_state=from_state,
        to_state=to_state,
        note=note,
    )


def _audit(
    takedown: Takedown,
    action: str,
    action_ar: str,
    *,
    before: str = "",
    after: str = "",
    human_decision: bool = False,
    note: str = "",
) -> None:
    from apps.audit.services import record, record_human_decision

    writer = record_human_decision if human_decision else record
    writer(
        category="takedown",
        action=action,
        action_ar=action_ar,
        object_type="takedown",
        object_id=str(takedown.pk),
        tenant_id=str(takedown.tenant_id),
        before=before,
        after=after,
        detail={
            "caseRef": takedown.case.ref,
            "provider": takedown.playbook.provider,
            "sandbox": takedown.sandbox,
            "note": note or None,
        },
    )


def _hours_open(takedown: Takedown) -> float | None:
    if not takedown.submitted_at:
        return None
    end = takedown.resolved_at or timezone.now()
    return (end - takedown.submitted_at).total_seconds() / 3600


def _bump_outcome(
    playbook: Playbook,
    *,
    submitted: int = 0,
    removed: int = 0,
    rejected: int = 0,
    hours: float | None = None,
) -> None:
    outcome, _ = PlaybookOutcome.objects.get_or_create(playbook=playbook)
    outcome.submitted_90d += submitted
    outcome.removed_90d += removed
    outcome.rejected_90d += rejected

    if hours is not None:
        # A running approximation of the median rather than a true one: the
        # exact figure is recomputed by `recompute_outcomes` on a schedule,
        # and this keeps the number moving in between without a query per
        # resolution.
        if outcome.median_hours == 0:
            outcome.median_hours = hours
        else:
            outcome.median_hours = (outcome.median_hours * 3 + hours) / 4

    outcome.recomputed_at = timezone.now()
    outcome.save()


def recompute_outcomes() -> int:
    """Recompute 90-day playbook effectiveness from the takedown rows.

    The numbers this writes are the ones an operator decides a provider on —
    whether a playbook is worth keeping, and whether a low removal rate is the
    escalation path's fault. Replacing them therefore leaves a record: between
    two recomputations the figures also move incrementally as takedowns
    resolve (``_bump_outcome``), so "the removal rate dropped on Tuesday" has
    two possible causes and no way to tell them apart without one.

    It reads every tenant's takedowns, which is what ``cross_tenant_read``
    is for, and the record lands on the operator chain rather than any
    tenant's: a playbook is platform-wide and so is this.
    """
    from apps.common.context import cross_tenant_read

    cutoff = timezone.now() - timedelta(days=90)
    updated = 0

    with cross_tenant_read("playbook effectiveness recomputation"):
        for playbook in Playbook.objects.all():
            rows = list(
                Takedown.objects.filter(
                    playbook=playbook, submitted_at__gte=cutoff
                ).values_list("state", "submitted_at", "resolved_at")
            )

            durations = sorted(
                (resolved - submitted).total_seconds() / 3600
                for state, submitted, resolved in rows
                if state == TakedownState.REMOVED and submitted and resolved
            )
            middle = len(durations) // 2
            median = (
                0.0
                if not durations
                else durations[middle]
                if len(durations) % 2
                else (durations[middle - 1] + durations[middle]) / 2
            )

            outcome, _ = PlaybookOutcome.objects.get_or_create(playbook=playbook)
            outcome.submitted_90d = len(rows)
            outcome.removed_90d = sum(1 for s, _, _ in rows if s == TakedownState.REMOVED)
            outcome.rejected_90d = sum(1 for s, _, _ in rows if s == TakedownState.REJECTED)
            outcome.no_response_90d = sum(
                1 for s, _, _ in rows if s == TakedownState.NO_RESPONSE
            )
            outcome.median_hours = round(median, 1)
            outcome.recomputed_at = timezone.now()
            outcome.save()
            updated += 1

    from apps.audit.services import record

    record(
        category="config",
        action="playbook.outcomes_recomputed",
        action_ar="إعادة حساب نتائج أدلة الإجراءات",
        object_type="playbook",
        object_id="all",
        after=f"{updated} playbook(s) recomputed over 90 days",
        detail={"playbooks": updated, "windowDays": 90},
    )

    return updated


# ── Reads ─────────────────────────────────────────────────────────────────


def get_takedown(takedown_id: str) -> Takedown:
    takedown = (
        Takedown.objects.filter(pk=takedown_id)
        .select_related("case", "playbook", "drafted_by", "approved_by", "tenant")
        .first()
    )
    if takedown is None:
        raise NotFound(f"No takedown {takedown_id}")
    return takedown


def list_takedowns(tenant_id: str | None = None, *, states: list[str] | None = None):  # type: ignore[no-untyped-def]
    qs = Takedown.objects.select_related("case", "playbook", "drafted_by", "approved_by")
    if tenant_id:
        qs = qs.filter(tenant_id=tenant_id)
    if states:
        qs = qs.filter(state__in=states)
    return qs


def pipeline(tenant_id: str | None = None) -> list[dict[str, Any]]:
    """Stage counts for the takedown funnel chart.

    The stages shown are the ones the frontend declares, in that order, with
    zeroes included — a funnel with a missing stage reads as missing data.
    """
    stages = [
        TakedownState.DRAFTED,
        TakedownState.PENDING_APPROVAL,
        TakedownState.SUBMITTED,
        TakedownState.UNDER_REVIEW,
        TakedownState.REMOVED,
        TakedownState.REJECTED,
    ]
    rows = list_takedowns(tenant_id)
    counts = dict.fromkeys(stages, 0)
    for state in rows.values_list("state", flat=True):
        if state in counts:
            counts[state] += 1
    return [{"state": state, "count": counts[state]} for state in stages]


def count_submitted_this_month(tenant) -> int:
    """Usage against the monthly takedown allowance.

    Sandbox submissions are excluded: they did not go anywhere, so charging
    them against a client's allowance would be wrong.
    """
    month_start = timezone.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return Takedown.objects.for_tenant(str(tenant.pk)).filter(
        submitted_at__gte=month_start, consumed_quota=True
    ).count()


# ── Playbook administration ───────────────────────────────────────────────


#: Upper bound on a playbook's day windows. ``PositiveSmallIntegerField``
#: would take 32,767, and both ends of that range are a misconfiguration
#: rather than a choice: zero days means every submission is due for
#: escalation the moment it is sent, and a window longer than the outcome
#: window the provider is judged in is a playbook that never escalates.
PLAYBOOK_DAY_LIMIT = 90

#: The placeholders :func:`render_from_template` substitutes, and the only
#: ones a playbook template may contain.
#:
#: Unknown placeholders are refused rather than left alone, because the
#: renderer is plain string replacement: ``{{identifer}}`` is not an error at
#: render time, it is two braces and a typo sent verbatim to a provider's
#: abuse desk over our own signature. The editor lists this tuple, so what is
#: offered and what is accepted cannot drift.
TEMPLATE_PLACEHOLDERS: tuple[str, ...] = (
    "identifier",
    "punycode",
    "case_ref",
    "tenant_name",
    "tenant_name_ar",
    "abuse_type",
    "severity",
    "first_detected",
    "registrar",
    "ip",
    "provider",
    "policy_citation",
    "evidence_count",
)

_PLACEHOLDER = re.compile(r"\{\{\s*([^}]*?)\s*\}\}")

_TEMPLATE_FIELDS = (
    "subject_template",
    "body_template",
    "subject_template_ar",
    "body_template_ar",
)

PLAYBOOK_LANGUAGES = (*Locale.values, "both")

_DAY_LABEL = {
    "escalate_after_days": "The escalation window",
    "expected_response_days": "The expected response time",
}


def assert_playbook_coherent(playbook: Playbook) -> None:
    """Refuse a playbook that cannot do the job it describes.

    Every check here is on a field Django will not check itself. ``choices``
    is validated by a form and by ``full_clean``, and by neither ``save()``
    nor django-ninja — so before this, ``channel="pigeon"`` was a 200 from the
    API, a row in the database, and a crash on the screen that renders it,
    because the console maps a channel to an icon and an unknown key maps to
    nothing. A refusal naming the field is the whole of the fix.

    The destination check is the one worth reading. On the ``email`` channel
    the destination is used directly as the recipient of the submission
    (``comms.send_takedown``), so a typo there is caught neither at
    configuration time nor at submission: the mail is accepted, goes nowhere,
    and the case sits in ``submitted`` waiting for a reply from an address
    that does not exist. Checking it here is the argument the screen already
    makes about brand-seed authorisation — block it at configuration time
    rather than refuse it after an analyst has done all the work.
    """
    if not (playbook.provider or "").strip():
        raise ValidationFailed(
            "A playbook needs the provider's name — it is how an operator "
            "finds it and how the request addresses them.",
            message_ar="يجب تحديد اسم المزوّد لدليل الإجراءات.",
            field="provider",
        )

    _one_of(playbook.kind, PlaybookKind.values, "kind", "نوع المزوّد")
    _one_of(playbook.channel, TakedownChannel.values, "channel", "قناة التقديم")
    _one_of(playbook.language, PLAYBOOK_LANGUAGES, "language", "لغة المراسلة")

    unknown = sorted(set(playbook.applies_to or []) - set(AbuseType.values))
    if unknown:
        raise ValidationFailed(
            "Not an abuse type this platform classifies: "
            + ", ".join(unknown)
            + ". A playbook selected for a type nothing is ever classified as "
            "is a playbook that is never chosen.",
            message_ar="نوع إساءة غير معروف: " + "، ".join(unknown),
            field="appliesTo",
        )

    destination = (playbook.destination or "").strip()
    if not destination:
        raise ValidationFailed(
            "A playbook needs a destination: the abuse mailbox, the API "
            "endpoint, or where a person has to lodge it by hand.",
            message_ar="يجب تحديد جهة التقديم لدليل الإجراءات.",
            field="destination",
        )

    if playbook.channel == TakedownChannel.EMAIL:
        try:
            validate_email(destination)
        except DjangoValidationError:
            raise ValidationFailed(
                "The email channel sends the request to this destination as "
                "it stands, so it has to be one address, and "
                f"{destination!r} is not. A submission to an address that "
                "does not exist is accepted and then goes nowhere, and the "
                "case waits for a reply that cannot come.",
                message_ar=(
                    "قناة البريد ترسل الطلب إلى هذه الجهة كما هي، "
                    "فيجب أن تكون عنوان بريد واحداً صحيحاً."
                ),
                field="destination",
            ) from None

    for field in ("escalate_after_days", "expected_response_days"):
        value = getattr(playbook, field)
        if not 1 <= int(value) <= PLAYBOOK_DAY_LIMIT:
            raise ValidationFailed(
                f"{_DAY_LABEL[field]} has to be between 1 and "
                f"{PLAYBOOK_DAY_LIMIT} days. Zero makes every submission due "
                "for escalation the moment it is sent; longer than "
                f"{PLAYBOOK_DAY_LIMIT} days is longer than the window the "
                "provider is judged in, so it would never escalate at all.",
                message_ar=(
                    f"يجب أن تكون المدة بين يوم واحد و{PLAYBOOK_DAY_LIMIT} يوماً."
                ),
                field=_camel(field),
            )

    for field in _TEMPLATE_FIELDS:
        _assert_placeholders_known(getattr(playbook, field) or "", field)


def _camel(name: str) -> str:
    head, *rest = name.split("_")
    return head + "".join(word.capitalize() for word in rest)


def _one_of(value: str, allowed: Any, field: str, label_ar: str) -> None:
    if value not in allowed:
        raise ValidationFailed(
            f"{value!r} is not one of {', '.join(sorted(allowed))}.",
            message_ar=f"قيمة غير مقبولة لـ{label_ar}.",
            field=_camel(field),
        )


def _assert_placeholders_known(template: str, field: str) -> None:
    offered = ", ".join("{{" + name + "}}" for name in TEMPLATE_PLACEHOLDERS)
    unknown = sorted(
        {
            found
            for found in _PLACEHOLDER.findall(template)
            if found not in TEMPLATE_PLACEHOLDERS
        }
    )
    if not unknown:
        return
    named = ", ".join("{{" + name + "}}" for name in unknown)
    raise ValidationFailed(
        "A template may only use the placeholders the renderer fills in, and "
        f"{named} {'is' if len(unknown) == 1 else 'are'} not among them. "
        "Substitution is plain text replacement, so an unknown placeholder is "
        "not an error when the draft is written — it is sent to the provider "
        f"exactly as typed. Available: {offered}.",
        message_ar=(
            "لا يجوز في القالب استخدام حقول غير التي يملؤها المُحرِّك: " + named
        ),
        field=_camel(field),
    )


def list_playbooks(*, active_only: bool = False) -> list[Playbook]:
    qs = Playbook.objects.select_related("outcome").all()
    if active_only:
        qs = qs.filter(is_active=True)
    return list(qs)


def upsert_playbook(playbook_id: str | None = None, **fields: Any) -> Playbook:
    """Create a playbook, or change the fields a caller actually named.

    An update is *partial* and that is the whole design of this function. The
    single ``PlaybookIn`` schema that used to serve both verbs made a PATCH a
    full replace wearing the wrong name: every field it did not mention came
    in carrying a default, so omitting ``requires_brand_seed`` silently turned
    it on, omitting the templates blanked them, and omitting ``is_active``
    brought a retired playbook back into selection. The API now hands over
    only the keys that were sent, which is also what lets the audit record
    name what moved — and "who changed what we send to a provider, and to
    what" is the only question this record exists to answer.

    Validation runs on the *merged* record rather than on the incoming keys,
    because the fields constrain each other: changing a channel to ``email``
    makes a destination that was prose into a broken address, and changing a
    destination has to be judged against the channel already on the row.
    """
    from apps.accounts.permissions import require

    require("playbook.manage")

    principal = current_principal()
    actor_id = principal.actor_id if principal.actor_type == "user" else None

    if playbook_id:
        playbook = Playbook.objects.filter(pk=playbook_id).first()
        if playbook is None:
            raise NotFound(f"No playbook {playbook_id}")
        action, action_ar = "playbook.updated", "تعديل دليل الإجراءات"
    else:
        playbook = Playbook()
        action, action_ar = "playbook.created", "إضافة دليل إجراءات"

    #: What each named field was before this call, for the audit record. Read
    #: before anything is assigned, and only for fields the caller named: a
    #: record that listed every field on the row would say that everything
    #: changed whenever anything did, which is the one thing it must not do.
    was = {key: getattr(playbook, key) for key in fields if hasattr(playbook, key)}

    for key, value in fields.items():
        setattr(playbook, key, value)

    assert_playbook_coherent(playbook)

    playbook.updated_by_id = actor_id
    playbook.save()

    moved = {
        key: value
        for key, value in fields.items()
        if key not in was or was[key] != getattr(playbook, key)
    }

    from apps.audit.services import record

    record(
        category="config",
        action=action,
        action_ar=action_ar,
        object_type="playbook",
        object_id=str(playbook.pk),
        before=_playbook_fields(was, moved) if playbook_id else "",
        after=(
            _playbook_fields(moved, moved)
            if playbook_id
            else f"{playbook.provider} via {playbook.channel}"
        ),
        detail={
            "provider": playbook.provider,
            "channel": playbook.channel,
            "fields": sorted(moved),
        },
    )
    return playbook


def _playbook_fields(values: dict[str, Any], moved: dict[str, Any]) -> str:
    """One audit side, as ``field=value`` lines for the fields that moved.

    Template text is recorded in full rather than summarised. It is the thing
    actually sent to a provider, so "the body template changed" without the
    text is an audit entry that cannot answer the question it was written
    for.
    """
    return "; ".join(f"{key}={values.get(key, '')!r}" for key in sorted(moved))


def assert_can_approve(takedown: Takedown) -> None:
    """Whether the current principal could approve this takedown.

    Used by the API to decide whether to offer the button, and by tests. It
    raises the same errors the real approval would, so the UI and the server
    cannot disagree about why something is not permitted.
    """
    from apps.accounts.permissions import assert_not_self_approval, has

    if not has("takedown.approve"):
        raise PermissionDenied(
            "Your role does not permit approving a takedown",
            detail={"capability": "takedown.approve"},
        )
    if takedown.case.tenant.four_eyes_required:
        assert_not_self_approval(
            str(takedown.drafted_by_id) if takedown.drafted_by_id else None
        )
        assert_not_self_approval(
            str(takedown.last_edited_by_id) if takedown.last_edited_by_id else None
        )
