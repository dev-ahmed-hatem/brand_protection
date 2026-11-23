"""Escalation service layer: raising, notifying, deciding, expiring.

This module is where RISK-01 is settled in code. The SOW and the Proposal
contradict each other on whether the platform may act automatically; D-08
resolves it as a configurable per-tenant policy defaulting to
``hold_indefinitely``. So:

* :func:`expire_due` is the only thing that acts on a timer, and under the
  default policy it does **nothing** except keep the case pending and record
  that the window passed.
* When ``auto_proceed`` is configured and fires, the action is recorded
  through :func:`apps.audit.services.record_timeout_action`, which stamps
  ``acted_on_timeout`` — never ``human_approved`` (FR-ESC-06). The two are
  separate columns and separate writer functions precisely so that no code
  path can produce one while meaning the other.
* The policy in force is captured on the escalation at creation, because the
  tenant's setting can change while a timer is running.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.common import crypto
from apps.common.context import current_principal, system_context, tenant_context
from apps.common.enums import SEVERITY_RANK, EscalationOutcome, Severity, TimeoutPolicy
from apps.common.errors import Conflict, NotFound, PermissionDenied

from .models import DecisionLink, Escalation, EscalationContact, EscalationDecision

#: Severities that qualify as active identity or credential exploitation. The
#: §5.11 scope is narrow on purpose: a live credential-harvesting page, a
#: verified fraudulent executive account actively messaging targets, or
#: confirmed customer credentials being actively traded.
QUALIFYING_SEVERITIES = {Severity.CRITICAL, Severity.HIGH}

QUALIFYING_HOSTING_STATES = {"live_login_form"}
QUALIFYING_ABUSE_TYPES = {"cloned_login", "phishing", "executive_impersonation"}

DECISION_LINK_TTL = timedelta(hours=24)


def qualifies(case) -> bool:
    """Whether a case is active identity exploitation (§5.11).

    Both a severity floor and a concrete exploitation signal are required. A
    critical case that is merely a registered look-alike is serious and is not
    this: escalating it would train the response contacts to ignore the
    escalation emails, which is the real failure mode here.
    """
    if case.severity not in QUALIFYING_SEVERITIES:
        return False
    return (
        case.hosting_state in QUALIFYING_HOSTING_STATES
        or case.abuse_type in QUALIFYING_ABUSE_TYPES
    )


# ── Raising (FR-ESC-01 … 03) ──────────────────────────────────────────────


@dataclass(slots=True)
class RaiseResult:
    escalation: Escalation
    notified: list[str]
    links: list[tuple[str, str]]  # (contact email, token)


@transaction.atomic
def raise_escalation(
    case,
    *,
    proposed_action: str = "",
    proposed_action_ar: str = "",
    hold_minutes: int | None = None,
) -> RaiseResult:
    """Open a hold-timer escalation and notify the response contacts.

    One open escalation per case: a second notification for the same case
    would restart a timer that is already running, and the responder would
    have two windows with different deadlines for one decision.
    """
    tenant = case.tenant

    existing = Escalation.objects.filter(
        case=case, outcome=EscalationOutcome.STILL_PENDING
    ).first()
    if existing is not None:
        return RaiseResult(escalation=existing, notified=[], links=[])

    minutes = hold_minutes or tenant.hold_minutes or settings.DEFAULT_HOLD_MINUTES
    now = timezone.now()

    escalation = Escalation.objects.create(
        tenant_id=case.tenant_id,
        case=case,
        severity=case.severity,
        proposed_action=proposed_action or _default_action(case),
        proposed_action_ar=proposed_action_ar or _default_action_ar(case),
        raised_at=now,
        hold_minutes=minutes,
        hold_expires_at=now + timedelta(minutes=minutes),
        # Captured now, not read later: the tenant's policy can change while
        # this timer runs, and this escalation was created under this rule.
        timeout_policy_at_creation=tenant.timeout_policy,
    )

    contacts = _contacts_for(escalation, tier=EscalationContact.Tier.PRIMARY)
    notified, links = _notify(escalation, contacts)

    escalation.notified_at = now
    escalation.notified_contacts = notified
    escalation.save(update_fields=["notified_at", "notified_contacts", "updated_at"])

    from apps.cases.services import log_event

    log_event(
        case,
        action="Escalation raised",
        action_ar="تصعيد الحالة",
        detail={
            "holdMinutes": minutes,
            "policy": escalation.timeout_policy_at_creation,
            "proposedAction": escalation.proposed_action,
            "notified": notified,
        },
    )

    from apps.audit.services import record

    record(
        category="escalation",
        action="escalation.raised",
        action_ar="رفع تصعيد",
        object_type="escalation",
        object_id=str(escalation.pk),
        tenant_id=str(case.tenant_id),
        after=(
            f"{escalation.proposed_action}; hold {minutes}m; "
            f"policy {escalation.timeout_policy_at_creation}"
        ),
        detail={"notified": notified, "caseRef": case.ref},
    )

    from apps.integrations.services import emit_event

    emit_event(
        "escalation.triggered",
        tenant_id=str(case.tenant_id),
        object_id=str(escalation.pk),
        payload={
            "caseRef": case.ref,
            "severity": case.severity,
            "proposedAction": escalation.proposed_action,
            "holdExpiresAt": escalation.hold_expires_at.isoformat(),
            "timeoutPolicy": escalation.timeout_policy_at_creation,
        },
    )

    return RaiseResult(escalation=escalation, notified=notified, links=links)


def _default_action(case) -> str:
    return (
        f"Submit a takedown request for {case.identifier} to the hosting "
        "provider and registrar, and notify the client contact."
    )


def _default_action_ar(case) -> str:
    return (
        f"تقديم طلب إزالة لـ {case.identifier} إلى مزود الاستضافة والمُسجّل، "
        "وإبلاغ جهة الاتصال لدى العميل."
    )


def _contacts_for(escalation: Escalation, *, tier: str) -> list[EscalationContact]:
    """Active contacts in a tier who should see this severity."""
    rank = SEVERITY_RANK.get(escalation.severity, 99)
    contacts = EscalationContact.objects.for_tenant(str(escalation.tenant_id)).filter(
        tier=tier, is_active=True
    )
    return [
        contact
        for contact in contacts
        if not contact.min_severity or SEVERITY_RANK.get(contact.min_severity, 99) >= rank
    ]


def _notify(
    escalation: Escalation, contacts: list[EscalationContact]
) -> tuple[list[str], list[tuple[str, str]]]:
    """Send the escalation notice with a signed single-use link (FR-ESC-02)."""
    from apps.comms.services import send_escalation_notice

    notified: list[str] = []
    links: list[tuple[str, str]] = []

    for contact in contacts:
        link, token = issue_decision_link(escalation, contact)
        result = send_escalation_notice(escalation, contact, token=token)
        if result.accepted:
            notified.append(contact.email)
            links.append((contact.email, token))

    return notified, links


def issue_decision_link(
    escalation: Escalation, contact: EscalationContact | None = None
) -> tuple[DecisionLink, str]:
    """Mint a signed, single-use, time-limited decision token.

    The token is stored as a fingerprint and is not a credential for the
    platform: it opens a decision page for this one escalation. That is what
    keeps a forwarded escalation email from becoming an account.
    """
    token = crypto.new_token(32)
    link = DecisionLink.objects.create(
        tenant_id=escalation.tenant_id,
        escalation=escalation,
        contact=contact,
        token_fingerprint=crypto.token_fingerprint(token),
        expires_at=min(
            escalation.hold_expires_at + timedelta(hours=1),
            timezone.now() + DECISION_LINK_TTL,
        ),
    )
    signature = crypto.sign_payload(token, purpose="escalation_decision")
    return link, f"{token}.{signature}"


def resolve_decision_link(signed_token: str) -> tuple[Escalation, DecisionLink]:
    """Validate a decision link and return what it opens.

    Checks the signature before touching the database, so an unsigned guess
    costs an HMAC rather than a query, and verifies single use and expiry
    separately so the refusal can say which it was.
    """
    if "." not in signed_token:
        raise NotFound("That link is not valid.", message_ar="هذا الرابط غير صالح.")

    token, signature = signed_token.rsplit(".", 1)
    if not crypto.verify_signature(token, signature, purpose="escalation_decision"):
        raise NotFound("That link is not valid.", message_ar="هذا الرابط غير صالح.")

    link = DecisionLink.objects.filter(
        token_fingerprint=crypto.token_fingerprint(token)
    ).select_related("escalation").first()

    if link is None:
        raise NotFound("That link is not valid.", message_ar="هذا الرابط غير صالح.")

    if link.used_at is not None:
        raise Conflict(
            "That link has already been used. Sign in to the console to see "
            "the current state of the escalation.",
            message_ar="تم استخدام هذا الرابط. سجّل الدخول لمتابعة حالة التصعيد.",
        )

    if link.expires_at <= timezone.now():
        raise Conflict(
            "That link has expired. Sign in to the console to decide.",
            message_ar="انتهت صلاحية الرابط. سجّل الدخول لاتخاذ القرار.",
        )

    return link.escalation, link


# ── Deciding (FR-ESC-04) ──────────────────────────────────────────────────


@transaction.atomic
def decide(
    escalation: Escalation,
    *,
    outcome: str,
    modification: str = "",
    modification_ar: str = "",
    note: str = "",
    channel: str = "console",
    link: DecisionLink | None = None,
) -> EscalationDecision:
    """Record a human decision within the hold window.

    A decision after the window has expired is still accepted under the
    default policy, and that is deliberate: ``hold_indefinitely`` means the
    case waits for a person however long that takes, so refusing a late
    decision would leave it waiting forever.
    """
    from apps.accounts.permissions import require

    valid = {
        EscalationOutcome.APPROVED,
        EscalationOutcome.MODIFIED,
        EscalationOutcome.CANCELLED,
    }
    if outcome not in valid:
        raise Conflict(f"{outcome} is not a decision an authorised responder can make")

    if not escalation.pending:
        raise Conflict(
            f"This escalation was already resolved as {escalation.outcome}.",
            message_ar="تم حسم هذا التصعيد بالفعل.",
        )

    principal = current_principal()

    # A decision through a signed link is authorised by the link itself; the
    # link was sent to a named response contact. A decision in the console
    # needs the capability.
    if link is None:
        require("escalation.decide")
        if principal.actor_type != "user":
            raise PermissionDenied("Only a person may decide an escalation")

    if outcome == EscalationOutcome.MODIFIED and not modification.strip():
        from apps.common.errors import ValidationFailed

        raise ValidationFailed(
            "A modified decision must say what the modification is.",
            message_ar="يجب توضيح التعديل المطلوب.",
            field="modification",
        )

    decision = EscalationDecision.objects.create(
        tenant_id=escalation.tenant_id,
        escalation=escalation,
        outcome=outcome,
        decided_by_id=principal.actor_id if principal.actor_type == "user" else None,
        modification=modification,
        modification_ar=modification_ar,
        note=note,
        source_ip=principal.source_ip,
        channel=channel,
    )

    escalation.outcome = outcome
    escalation.resolved_at = timezone.now()
    escalation.save(update_fields=["outcome", "resolved_at", "updated_at"])

    if link is not None:
        link.used_at = timezone.now()
        link.used_ip = principal.source_ip
        link.save(update_fields=["used_at", "used_ip"])

    from apps.cases.services import log_event

    log_event(
        escalation.case,
        action=f"Escalation {outcome}",
        action_ar="قرار بشأن التصعيد",
        reason=note or modification,
        detail={
            "outcome": outcome,
            "channel": channel,
            "withinHoldWindow": not escalation.expired,
            "modification": modification or None,
        },
    )

    # FR-AUD-05 — recorded explicitly as a human decision, so it is
    # distinguishable from the timeout path below.
    from apps.audit.services import record_human_decision

    record_human_decision(
        category="escalation",
        action=f"escalation.{outcome}",
        action_ar="قرار بشأن التصعيد",
        object_type="escalation",
        object_id=str(escalation.pk),
        tenant_id=str(escalation.tenant_id),
        before=EscalationOutcome.STILL_PENDING,
        after=outcome,
        detail={
            "channel": channel,
            "modification": modification or None,
            "note": note or None,
            "decidedWithinWindow": not escalation.expired,
        },
    )

    from apps.integrations.services import emit_event

    emit_event(
        "escalation.decided",
        tenant_id=str(escalation.tenant_id),
        object_id=str(escalation.pk),
        payload={
            "caseRef": escalation.case.ref,
            "outcome": outcome,
            "decidedBy": principal.actor_label,
            "actedOnTimeout": False,
        },
    )

    if outcome in {EscalationOutcome.APPROVED, EscalationOutcome.MODIFIED}:
        _carry_out(escalation, decision, on_timeout=False)

    return decision


# ── Expiry (FR-ESC-05, FR-ESC-06, AC-M3-07) ───────────────────────────────


def expire_due() -> dict[str, Any]:
    """Process every escalation whose hold window has passed.

    Under ``hold_indefinitely`` — the default — this takes **no action**. The
    case stays pending a human decision, and the only thing recorded is that
    the window passed. That is the behaviour AC-M3-07 tests for, and it is the
    half of RISK-01 the SOW requires.

    Under ``auto_proceed`` the proposed action is carried out and logged as
    ``acted_on_timeout``, visibly distinct from a human approval.
    """
    now = timezone.now()
    held = 0
    proceeded = 0

    with system_context("escalation hold timer"):
        # The queryset is built *inside* the system context, not before it.
        # The scoping manager narrows when the manager is accessed, so a
        # queryset constructed outside a bound context is already none() and
        # no amount of later filtering brings rows back. That is the right
        # failure mode — it just makes the order here load-bearing.
        due = list(
            Escalation.objects.filter(
                outcome=EscalationOutcome.STILL_PENDING, hold_expires_at__lte=now
            ).select_related("case", "tenant")
        )

        for escalation in due:
            with tenant_context(str(escalation.tenant_id)):
                if escalation.timeout_policy_at_creation == TimeoutPolicy.AUTO_PROCEED:
                    _act_on_timeout(escalation)
                    proceeded += 1
                else:
                    _record_still_held(escalation)
                    held += 1

    return {"held": held, "proceeded": proceeded, "considered": held + proceeded}


def _record_still_held(escalation: Escalation) -> None:
    """The window passed and nothing happened. Record that it passed.

    ``outcome`` stays ``still_pending`` — the escalation is genuinely still
    waiting, and marking it otherwise would remove it from the review queue
    where somebody needs to see it.
    """
    from apps.audit.services import record

    # Only once: the sweep runs repeatedly and this must not fill the audit
    # trail with one row per tick.
    already = escalation.decisions.filter(
        outcome=EscalationOutcome.STILL_PENDING
    ).exists()
    if already:
        return

    EscalationDecision.objects.create(
        tenant_id=escalation.tenant_id,
        escalation=escalation,
        outcome=EscalationOutcome.STILL_PENDING,
        decided_by=None,
        note=(
            "Hold window expired. Tenant policy is hold_indefinitely, so no "
            "action was taken and the case remains pending a human decision."
        ),
        channel="timer",
    )

    record(
        category="escalation",
        action="escalation.hold_window_expired",
        action_ar="انتهاء مدة الانتظار دون قرار",
        object_type="escalation",
        object_id=str(escalation.pk),
        tenant_id=str(escalation.tenant_id),
        after="still pending — no automatic action (policy: hold_indefinitely)",
        detail={
            "caseRef": escalation.case.ref,
            "policy": escalation.timeout_policy_at_creation,
            "minutesOverdue": abs(escalation.remaining_minutes),
        },
    )

    from apps.comms.services import notify_escalation_overdue

    notify_escalation_overdue(escalation)


def _act_on_timeout(escalation: Escalation) -> None:
    """Carry out the proposed action because the timer expired.

    FR-ESC-06: logged as ``acted_on_timeout``, never as a human approval, and
    visibly distinguishable in the audit trail and in reports. The decision
    row has a null actor, which is the honest record of "nobody decided this".
    """
    decision = EscalationDecision.objects.create(
        tenant_id=escalation.tenant_id,
        escalation=escalation,
        outcome=EscalationOutcome.ACTED_ON_TIMEOUT,
        decided_by=None,
        note=(
            "Hold window expired and tenant policy is auto_proceed, so the "
            "proposed action was carried out automatically."
        ),
        channel="timer",
    )

    escalation.outcome = EscalationOutcome.ACTED_ON_TIMEOUT
    escalation.resolved_at = timezone.now()
    escalation.save(update_fields=["outcome", "resolved_at", "updated_at"])

    from apps.cases.services import log_event

    log_event(
        escalation.case,
        action="Proposed action taken on hold-timer expiry",
        action_ar="تنفيذ الإجراء المقترح بعد انتهاء مدة الانتظار",
        actor_kind="system",
        detail={
            "actedOnTimeout": True,
            "policy": TimeoutPolicy.AUTO_PROCEED,
            "proposedAction": escalation.proposed_action,
        },
    )

    from apps.audit.services import record_timeout_action

    record_timeout_action(
        category="escalation",
        action="escalation.acted_on_timeout",
        action_ar="تنفيذ تلقائي بعد انتهاء المدة",
        object_type="escalation",
        object_id=str(escalation.pk),
        tenant_id=str(escalation.tenant_id),
        detail={
            "caseRef": escalation.case.ref,
            "proposedAction": escalation.proposed_action,
            "holdMinutes": escalation.hold_minutes,
            "notified": escalation.notified_contacts,
        },
    )

    from apps.integrations.services import emit_event

    emit_event(
        "escalation.decided",
        tenant_id=str(escalation.tenant_id),
        object_id=str(escalation.pk),
        payload={
            "caseRef": escalation.case.ref,
            "outcome": EscalationOutcome.ACTED_ON_TIMEOUT,
            "decidedBy": None,
            "actedOnTimeout": True,
        },
    )

    _carry_out(escalation, decision, on_timeout=True)


def _carry_out(
    escalation: Escalation, decision: EscalationDecision, *, on_timeout: bool
) -> None:
    """Perform the proposed action: draft a takedown for the case.

    Drafting, not submitting. Even an auto-proceed escalation stops at a
    draft in the approval queue, because FR-AI-04 and FR-TKD both require a
    takedown to be approved before it leaves the platform — the escalation
    policy governs how fast we get to the queue, not whether the queue exists.
    """
    from apps.common.enums import CaseState
    from apps.takedown.services import draft

    case = escalation.case
    if case.state not in {CaseState.CONFIRMED, CaseState.REOPENED, CaseState.INVESTIGATING}:
        return

    if case.takedowns.exclude(state="withdrawn").exists():
        return

    try:
        if case.state != CaseState.CONFIRMED:
            from apps.cases.services import transition

            transition(
                case,
                CaseState.CONFIRMED,
                reason="Confirmed by escalation decision",
                reason_ar="تأكيد بناءً على قرار التصعيد",
                skip_permission_check=True,
            )

        with system_context("escalation action", tenant_id=str(case.tenant_id)):
            draft(case, use_agent=True)
    except Exception as exc:  # noqa: BLE001
        import logging

        logging.getLogger(__name__).exception(
            "escalation action could not be carried out",
            extra={"escalation_id": str(escalation.pk), "error": str(exc)},
        )


# ── Secondary ladder (FR-ESC-08) ──────────────────────────────────────────


def notify_secondary_due() -> int:
    """Notify secondary contacts where nobody has answered in time.

    Default is half the hold window. The point is that an escalation nobody
    sees is the failure the hold timer exists to prevent, so the ladder fires
    well before the window closes rather than at the end of it.
    """
    now = timezone.now()
    notified = 0

    with system_context("escalation secondary ladder"):
        # Built inside the context — see the note in expire_due.
        due = list(
            Escalation.objects.filter(
                outcome=EscalationOutcome.STILL_PENDING,
                secondary_notified_at__isnull=True,
                secondary_due_at__lte=now,
            ).select_related("case")
        )

        for escalation in due:
            with tenant_context(str(escalation.tenant_id)):
                contacts = _contacts_for(
                    escalation, tier=EscalationContact.Tier.SECONDARY
                )
                if not contacts:
                    continue

                addresses, _ = _notify(escalation, contacts)
                escalation.secondary_notified_at = now
                escalation.notified_contacts = [
                    *(escalation.notified_contacts or []),
                    *addresses,
                ]
                escalation.save(
                    update_fields=["secondary_notified_at", "notified_contacts", "updated_at"]
                )
                notified += 1

                from apps.audit.services import record

                record(
                    category="escalation",
                    action="escalation.secondary_notified",
                    action_ar="إبلاغ جهات الاتصال الثانوية",
                    object_type="escalation",
                    object_id=str(escalation.pk),
                    tenant_id=str(escalation.tenant_id),
                    after=", ".join(addresses),
                )

    return notified


# ── Policy configuration (FR-ESC-07) ──────────────────────────────────────


def set_timeout_policy(tenant, *, policy: str, reason: str = "") -> None:
    """Change a tenant's timeout policy. Audited (FR-ESC-07).

    The audit record names the previous and new values explicitly, because
    this is the single most consequential setting in the platform: it decides
    whether the system may act without a person.
    """
    from apps.accounts.permissions import require

    require("escalation.configure")

    if policy not in TimeoutPolicy.values:
        raise Conflict(f"{policy} is not a timeout policy")

    before = tenant.timeout_policy
    if before == policy:
        return

    tenant.timeout_policy = policy
    tenant.save(update_fields=["timeout_policy", "updated_at"])

    from apps.audit.services import record

    record(
        category="config",
        action="escalation.timeout_policy_changed",
        action_ar="تغيير سياسة انتهاء مدة الانتظار",
        object_type="tenant",
        object_id=str(tenant.pk),
        tenant_id=str(tenant.pk),
        before=before,
        after=policy,
        detail={"reason": reason or None},
    )


def set_hold_minutes(tenant, *, minutes: int) -> None:
    from apps.accounts.permissions import require

    require("escalation.configure")

    before = tenant.hold_minutes
    tenant.hold_minutes = minutes
    tenant.save(update_fields=["hold_minutes", "updated_at"])

    from apps.audit.services import record

    record(
        category="config",
        action="escalation.hold_minutes_changed",
        action_ar="تغيير مدة الانتظار",
        object_type="tenant",
        object_id=str(tenant.pk),
        tenant_id=str(tenant.pk),
        before=str(before),
        after=str(minutes),
    )


# ── Reads ─────────────────────────────────────────────────────────────────


def get_escalation(escalation_id: str) -> Escalation:
    escalation = (
        Escalation.objects.filter(pk=escalation_id)
        .select_related("case", "tenant")
        .first()
    )
    if escalation is None:
        raise NotFound(f"No escalation {escalation_id}")
    return escalation


def list_escalations(tenant_id: str | None = None, *, pending_only: bool = False):  # type: ignore[no-untyped-def]
    qs = Escalation.objects.select_related("case", "tenant")
    if tenant_id:
        qs = qs.filter(tenant_id=tenant_id)
    if pending_only:
        qs = qs.filter(outcome=EscalationOutcome.STILL_PENDING)
    return qs.order_by("hold_expires_at")


def list_contacts(tenant_id: str) -> list[EscalationContact]:
    return list(EscalationContact.objects.for_tenant(tenant_id).order_by("tier", "name"))


def upsert_contact(tenant, contact_id: str | None = None, **fields: Any) -> EscalationContact:
    from apps.accounts.permissions import require

    require("escalation.configure")

    if contact_id:
        contact = EscalationContact.objects.filter(pk=contact_id, tenant=tenant).first()
        if contact is None:
            raise NotFound(f"No escalation contact {contact_id}")
        for key, value in fields.items():
            setattr(contact, key, value)
        contact.save()
        action = "escalation_contact.updated"
    else:
        contact = EscalationContact.objects.create(tenant=tenant, **fields)
        action = "escalation_contact.created"

    from apps.audit.services import record

    record(
        category="config",
        action=action,
        action_ar="تعديل جهة اتصال التصعيد",
        object_type="escalation_contact",
        object_id=str(contact.pk),
        tenant_id=str(tenant.pk),
        after=f"{contact.name} <{contact.email}> ({contact.tier})",
    )
    return contact
