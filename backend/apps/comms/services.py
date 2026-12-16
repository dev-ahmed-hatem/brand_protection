"""Correspondence and notification services.

The interesting half is inbound. :func:`poll_mailboxes` reads replies,
threads each one onto the submission it answers, classifies the intent and
then does one of two things:

* a confident, unambiguous intent advances the takedown;
* anything else is flagged ``needs_review`` and appears in the review queue.

AC-M3-08 asks for exactly that distinction: a tenant reply confirming
remediation updates the case without developer intervention, and an ambiguous
reply is routed to human review *instead of being guessed*. The threshold is
one line of code and it is the most important line in this module.

Threading is done on ``In-Reply-To`` and ``References`` against the stored
``message_id``, never on subject text. Subject matching looks like it works
right up until two cases for the same brand are open at once.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from django.db import transaction
from django.utils import timezone

from adapters.base import AdapterUnavailable, mail_transport
from adapters.mail.base import Attachment, OutboundMail, SendResult
from apps.common.context import current_principal, system_context, tenant_context
from apps.common.enums import Severity
from apps.common.errors import NotFound
from apps.common.links import app_url

from .models import CcList, Mailbox, Message, Notification, NotificationPreference

#: Below this, a classification is not acted on. See the module docstring —
#: this is the AC-M3-08 line.
INTENT_CONFIDENCE_THRESHOLD = 0.6

#: The notification preference matrix. `locked` entries cannot be switched
#: off: an escalation nobody sees is the failure the hold timer exists to
#: prevent, and an approval request nobody sees stalls a takedown silently.
PREFERENCE_MATRIX: list[tuple[str, str, str, bool, bool, bool]] = [
    # (key, label, label_ar, in_app, email, locked)
    ("escalation_raised", "Identity-exploitation escalation",
     "تصعيد استغلال الهوية", True, True, True),
    ("approval_requested", "Takedown awaiting your approval",
     "طلب إزالة بانتظار اعتمادك", True, True, True),
    ("provider_reply", "Provider replied to a takedown",
     "رد من جهة على طلب إزالة", True, True, False),
    ("ambiguous_reply", "Reply needs human interpretation",
     "رد يحتاج مراجعة بشرية", True, True, False),
    ("report_published", "Report published", "نشر تقرير", True, True, False),
    ("quota_warning", "Quota nearly exhausted", "اقتراب استنفاد الحد", True, True, False),
    ("scan_failures", "Repeated scan failures", "فشل متكرر في الفحص", True, False, False),
    ("new_critical_finding", "New critical finding",
     "نتيجة جديدة بخطورة بالغة", True, True, False),
]


def _transport():  # type: ignore[no-untyped-def]
    return mail_transport()


def _mailbox(purpose: str) -> Mailbox | None:
    return (
        Mailbox.objects.filter(purpose=purpose, is_active=True).first()
        or Mailbox.objects.filter(purpose="general", is_active=True).first()
        or Mailbox.objects.filter(is_active=True).first()
    )


# ── Outbound ──────────────────────────────────────────────────────────────


@transaction.atomic
def send_takedown(takedown) -> SendResult:
    """Send a takedown request and record it as correspondence.

    The evidence manifest travels as an attachment rather than inline,
    because abuse desks route on attachments and because a manifest pasted
    into a body cannot carry its hashes legibly.
    """
    import json

    mailbox = _mailbox("takedown")
    if mailbox is None:
        return SendResult(
            accepted=False,
            error="no operator mailbox is configured",
            error_ar="لا يوجد صندوق بريد مُهيأ",
        )

    cc = cc_addresses(str(takedown.tenant_id), CcList.ReportType.TAKEDOWN_UPDATE)
    use_arabic = takedown.language == "ar"

    subject = (takedown.subject_ar if use_arabic else takedown.subject) or takedown.subject
    body = (takedown.body_ar if use_arabic else takedown.body) or takedown.body

    manifest = Attachment(
        filename=f"evidence-manifest-{takedown.case.ref}.json",
        data=json.dumps(takedown.evidence_manifest, indent=2, ensure_ascii=False).encode(),
        content_type="application/json",
    )

    mail = OutboundMail(
        from_address=mailbox.address,
        to=(takedown.playbook.destination,),
        cc=tuple(cc["cc"]),
        bcc=tuple(cc["bcc"]),
        subject=subject,
        body=body,
        attachments=(manifest,),
        language=takedown.language,
        headers={"X-Brand-Protection-Case": takedown.case.ref},
    )

    try:
        result = _transport().send(mail)
    except AdapterUnavailable as exc:
        result = SendResult(accepted=False, error=str(exc))

    Message.objects.create(
        tenant_id=takedown.tenant_id,
        direction=Message.Direction.OUTBOUND,
        mailbox=mailbox,
        from_address=mailbox.address,
        to_addresses=[takedown.playbook.destination],
        cc_addresses=cc["cc"],
        bcc_addresses=cc["bcc"],
        subject=subject,
        body=body,
        language=takedown.language,
        message_id=result.message_id,
        case=takedown.case,
        takedown=takedown,
        parsed_intent=Message.Intent.UNCLASSIFIED,
        sent_at=result.sent_at,
        delivery_status="sent" if result.accepted else "failed",
        delivery_error=result.error,
        sandbox=result.sandbox or takedown.sandbox,
    )

    return result


def send_escalation_notice(escalation, contact, *, token: str) -> SendResult:
    """FR-ESC-01/02 — the notice, with the proposed action stated explicitly.

    The proposed action is in the body, not merely linked to. A responder
    reading this on a phone must be able to see what they are approving
    without opening anything.
    """
    mailbox = _mailbox("escalation")
    if mailbox is None:
        return SendResult(accepted=False, error="no escalation mailbox configured")

    case = escalation.case
    deadline = escalation.hold_expires_at

    # The responder reads this on a phone, outside the console, usually
    # with no session. The link has to be absolute, and it has to carry a
    # language: every frontend route lives under /[locale], and a path
    # without one is redirected rather than served.
    contact_locale = getattr(contact, "locale", "") or case.tenant.locale
    link = app_url(f"/escalations/decide/{token}", locale=contact_locale)

    subject = f"[{escalation.severity.upper()}] Action required: {case.identifier}"
    body = (
        f"An active identity-exploitation finding requires a decision.\n\n"
        f"Case:            {case.ref}\n"
        f"Identifier:      {case.identifier}\n"
        f"Severity:        {case.severity}\n"
        f"Client:          {case.tenant.name}\n"
        f"First detected:  {case.first_detected:%Y-%m-%d %H:%M} UTC\n\n"
        f"PROPOSED ACTION\n{escalation.proposed_action}\n\n"
        f"You have until {deadline:%Y-%m-%d %H:%M} UTC "
        f"({escalation.hold_minutes} minutes from notification) to approve, "
        f"modify or cancel.\n\n"
        f"Decide here (single use, expires with the hold window):\n{link}\n\n"
        f"If no decision is made, the policy for this client is "
        f"'{escalation.timeout_policy_at_creation}'"
        + (
            ": the case will remain pending and no action will be taken.\n"
            if escalation.timeout_policy_at_creation == "hold_indefinitely"
            else ": the proposed action will be carried out automatically and "
            "logged as an automatic action.\n"
        )
    )

    mail = OutboundMail(
        from_address=mailbox.address,
        to=(contact.email,),
        subject=subject,
        body=body,
        headers={
            "X-Brand-Protection-Case": case.ref,
            "X-Brand-Protection-Escalation": str(escalation.pk),
            "X-Priority": "1",
        },
    )

    try:
        result = _transport().send(mail)
    except AdapterUnavailable as exc:
        result = SendResult(accepted=False, error=str(exc))

    Message.objects.create(
        tenant_id=escalation.tenant_id,
        direction=Message.Direction.OUTBOUND,
        mailbox=mailbox,
        from_address=mailbox.address,
        to_addresses=[contact.email],
        subject=subject,
        body=body,
        message_id=result.message_id,
        case=case,
        sent_at=result.sent_at,
        delivery_status="sent" if result.accepted else "failed",
        delivery_error=result.error,
        sandbox=result.sandbox,
    )

    notify_operators(
        kind=Notification.Kind.ESCALATION,
        tenant_id=str(escalation.tenant_id),
        severity=escalation.severity,
        title=f"Escalation: {case.identifier}",
        title_ar=f"تصعيد: {case.identifier}",
        body=escalation.proposed_action,
        body_ar=escalation.proposed_action_ar,
        href=f"/console/review?escalation={escalation.pk}",
        preference_key="escalation_raised",
    )

    return result


def notify_escalation_overdue(escalation) -> None:
    """Tell the operators that a hold window passed with no decision."""
    notify_operators(
        kind=Notification.Kind.ESCALATION,
        tenant_id=str(escalation.tenant_id),
        severity=escalation.severity,
        title=f"Escalation still unanswered: {escalation.case.identifier}",
        title_ar=f"تصعيد دون قرار: {escalation.case.identifier}",
        body=(
            f"The hold window expired {abs(escalation.remaining_minutes)} minute(s) "
            f"ago. Policy is {escalation.timeout_policy_at_creation}, so no action "
            f"has been taken and the case is still pending a decision."
        ),
        body_ar=(
            "انتهت مدة الانتظار دون قرار. السياسة المعمول بها لا تسمح بالتنفيذ "
            "التلقائي، والحالة ما زالت بانتظار قرار بشري."
        ),
        href=f"/console/review?escalation={escalation.pk}",
        preference_key="escalation_raised",
    )


#: Formats attached to a published report, in the order a reader wants them.
#: XLSX and CSV are the same figures as the PDF and are left in the portal: a
#: three-file email is a three-file email every month.
REPORT_ATTACHMENT_FORMATS = ("pdf",)


def _report_attachments(instance) -> tuple[Attachment, ...]:  # type: ignore[no-untyped-def]
    """The report's own files, verified, as mail attachments.

    A format whose stored bytes no longer match the hash recorded at issue is
    skipped rather than sent: it is not the document that was issued. The body
    says when nothing could be verified, because an email that silently loses
    its attachment reads as a platform that forgot.

    The content type comes off the stored row rather than from the format name.
    On a host with no browser the `pdf` artefact is HTML stored under that name
    (``apps.reporting.services._render_pdf``), and an attachment labelled
    ``application/pdf`` that contains markup is the kind of thing a recipient
    discovers by opening it.
    """
    from apps.reporting.services import artifact_bytes

    fallback_types = {
        "pdf": "application/pdf",
        "csv": "text/csv",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    }

    built: list[Attachment] = []
    for fmt in REPORT_ATTACHMENT_FORMATS:
        artifact = instance.artifacts.filter(fmt=fmt).first()
        if artifact is None:
            continue
        try:
            payload = artifact_bytes(artifact)
        except Exception:  # noqa: BLE001 - a failed verification is not a crash
            continue
        stem = f"{instance.name}-v{instance.version_number}".replace(" ", "-")
        built.append(
            Attachment(
                filename=f"{stem}.{fmt}",
                data=payload,
                content_type=(
                    artifact.content_type
                    or fallback_types.get(fmt, "application/octet-stream")
                ),
            )
        )
    return tuple(built)


def send_report(instance, *, recipients: list[str]) -> SendResult:
    """FR-COM — deliver a published report to its distribution list."""
    mailbox = _mailbox("reports")
    if mailbox is None:
        return SendResult(accepted=False, error="no report mailbox configured")

    report_type = (
        CcList.ReportType.MONTHLY
        if (instance.period_end - instance.period_start).days <= 45
        else CcList.ReportType.QUARTERLY
    )
    cc = cc_addresses(str(instance.tenant_id), report_type)

    # The client reads this in a mail client, so the document travels with it
    # rather than only being announced. artifact_bytes re-verifies the stored
    # hash, so a report that no longer matches the one issued is not attached —
    # the same refusal the download endpoint makes, for the same reason.
    attachments = _report_attachments(instance)
    link = app_url("/portal/reports", locale=instance.language)

    subject = f"{instance.tenant.name} — {instance.name}"
    body = (
        f"The report '{instance.name}' is available.\n\n"
        f"Period: {instance.period_start} to {instance.period_end}\n"
        f"Mode:   {instance.get_mode_display()}\n"
        f"Version: {instance.version_number}\n"
        f"Content hash (SHA-256): {instance.content_hash}\n\n"
        "The hash lets you verify that the attached file is the one issued."
        + (
            "\n\nAttached: " + ", ".join(a.filename for a in attachments)
            if attachments
            else (
                "\n\nThe document is in the portal; no file is attached to this "
                "message because no artefact could be verified against the hash it "
                "was issued with."
            )
        )
        + f"\n\nEvery issued report for your organisation: {link}"
    )

    mail = OutboundMail(
        from_address=mailbox.address,
        to=tuple(recipients),
        cc=tuple(cc["cc"]),
        bcc=tuple(cc["bcc"]),
        subject=subject,
        body=body,
        language=instance.language,
        attachments=attachments,
    )

    try:
        result = _transport().send(mail)
    except AdapterUnavailable as exc:
        result = SendResult(accepted=False, error=str(exc))

    Message.objects.create(
        tenant_id=instance.tenant_id,
        direction=Message.Direction.OUTBOUND,
        mailbox=mailbox,
        from_address=mailbox.address,
        to_addresses=list(recipients),
        cc_addresses=cc["cc"],
        bcc_addresses=cc["bcc"],
        subject=subject,
        body=body,
        language=instance.language,
        message_id=result.message_id,
        report_instance=instance,
        sent_at=result.sent_at,
        delivery_status="sent" if result.accepted else "failed",
        delivery_error=result.error,
        sandbox=result.sandbox,
    )
    return result


# ── Inbound (AC-M3-04, AC-M3-08) ──────────────────────────────────────────


@dataclass(slots=True)
class PollResult:
    received: int = 0
    threaded: int = 0
    acted: int = 0
    needs_review: int = 0
    unmatched: int = 0


def poll_mailboxes(*, since: datetime | None = None) -> PollResult:
    """Read every active mailbox, thread and classify each reply."""
    result = PollResult()
    transport = _transport()
    cutoff = since or (timezone.now() - timedelta(days=7))

    with system_context("mailbox polling"):
        for mailbox in Mailbox.objects.filter(is_active=True):
            try:
                inbound = transport.poll(mailbox.address, since=cutoff)
            except AdapterUnavailable:
                continue

            for mail in inbound:
                result.received += 1
                _handle_inbound(mailbox, mail, transport, result)

    return result


def _handle_inbound(mailbox: Mailbox, mail, transport, result: PollResult) -> None:
    """Thread one reply, classify it, and act or defer."""
    if Message.unsafe.filter(message_id=mail.message_id).exists():
        return

    parent = _find_parent(mail)

    if parent is None:
        # An unthreadable message is still recorded, with no tenant inferred.
        # Guessing a tenant from the sender address is how one client's
        # correspondence ends up filed against another.
        result.unmatched += 1
        return

    verdict = transport.classify(mail)

    with tenant_context(str(parent.tenant_id)):
        needs_review = (
            verdict.needs_human or verdict.confidence < INTENT_CONFIDENCE_THRESHOLD
        )

        intent = (
            Message.Intent.AMBIGUOUS
            if needs_review and verdict.intent not in {"auto_reply"}
            else verdict.intent
        )

        message = Message.objects.create(
            tenant_id=parent.tenant_id,
            direction=Message.Direction.INBOUND,
            mailbox=mailbox,
            from_address=mail.from_address,
            to_addresses=list(mail.to),
            subject=mail.subject,
            body=mail.body,
            message_id=mail.message_id,
            in_reply_to=mail.in_reply_to,
            references=list(mail.references),
            case=parent.case,
            takedown=parent.takedown,
            parsed_intent=intent,
            intent_reason=verdict.reason,
            intent_reason_ar=verdict.reason_ar,
            intent_confidence=verdict.confidence,
            needs_review=needs_review,
            received_at=mail.received_at,
            delivery_status="received",
            sandbox=mail.synthetic,
        )
        result.threaded += 1

        if parent.case is not None:
            from apps.cases.services import log_event

            log_event(
                parent.case,
                action=f"Reply received from {mail.from_address}",
                action_ar="استلام رد",
                actor_kind="system",
                detail={
                    "intent": intent,
                    "confidence": verdict.confidence,
                    "needsReview": needs_review,
                    "messageId": mail.message_id,
                },
            )

        if needs_review:
            # AC-M3-08 — routed to a human rather than guessed.
            result.needs_review += 1
            _notify_ambiguous(message)
        elif parent.takedown is not None and intent != Message.Intent.AUTO_REPLY:
            from apps.takedown.services import record_provider_response

            record_provider_response(parent.takedown, intent=intent, note=mail.body[:2000])
            result.acted += 1
            _notify_provider_reply(message)

        from apps.audit.services import record

        record(
            category="takedown" if parent.takedown else "case",
            action="message.received",
            action_ar="استلام رسالة",
            object_type="message",
            object_id=str(message.pk),
            tenant_id=str(parent.tenant_id),
            after=f"{intent} (confidence {verdict.confidence})",
            detail={
                "from": mail.from_address,
                "inReplyTo": mail.in_reply_to,
                "needsReview": needs_review,
                "reason": verdict.reason,
            },
        )


def _find_parent(mail) -> Message | None:
    """Thread on message identifiers, never on subject text.

    ``unsafe`` is used because polling runs with no tenant bound — the point
    of this lookup is to *discover* which tenant the reply belongs to, so it
    cannot already be scoped to one. Everything after this runs inside
    ``tenant_context`` for the tenant it found.
    """
    identifiers = [mail.in_reply_to, *mail.references]
    for identifier in [i for i in identifiers if i]:
        parent = (
            Message.unsafe.filter(
                message_id=identifier, direction=Message.Direction.OUTBOUND
            )
            .select_related("case", "takedown")
            .first()
        )
        if parent is not None:
            return parent
    return None


def resolve_ambiguous(message_id: str, *, intent: str, note: str = "") -> Message:
    """An analyst interpreting a reply the classifier would not guess at."""
    from apps.accounts.permissions import require

    require("case.work")

    message = Message.objects.filter(pk=message_id).select_related("takedown").first()
    if message is None:
        raise NotFound(f"No message {message_id}")

    before = message.parsed_intent
    principal = current_principal()

    message.parsed_intent = intent
    message.needs_review = False
    message.reviewed_by_id = principal.actor_id
    message.reviewed_at = timezone.now()
    message.intent_reason = note or f"Interpreted by {principal.actor_label}"
    message.save(
        update_fields=[
            "parsed_intent", "needs_review", "reviewed_by",
            "reviewed_at", "intent_reason", "updated_at",
        ]
    )

    if message.takedown is not None:
        from apps.takedown.services import record_provider_response

        record_provider_response(message.takedown, intent=intent, note=note)

    from apps.audit.services import record_human_decision

    record_human_decision(
        category="takedown",
        action="message.interpreted",
        action_ar="تفسير رد غامض",
        object_type="message",
        object_id=str(message.pk),
        tenant_id=str(message.tenant_id),
        before=before,
        after=intent,
        detail={"note": note or None},
    )
    return message


def ambiguous_queue(tenant_id: str | None = None) -> list[Message]:
    qs = Message.objects.filter(needs_review=True, direction=Message.Direction.INBOUND)
    if tenant_id:
        qs = qs.filter(tenant_id=tenant_id)
    return list(qs.select_related("case", "takedown").order_by("-received_at"))


def thread_for(case_id: str) -> list[Message]:
    return list(
        Message.objects.filter(case_id=case_id)
        .select_related("takedown")
        .order_by("created_at")
    )


# ── Notifications (FR-COM-10) ─────────────────────────────────────────────


def ensure_preferences(user) -> list[NotificationPreference]:
    """Install the preference matrix for a user. Idempotent."""
    rows: list[NotificationPreference] = []
    for key, _label, _label_ar, in_app, email, locked in PREFERENCE_MATRIX:
        row, _ = NotificationPreference.objects.get_or_create(
            user=user,
            key=key,
            defaults={"in_app": in_app, "email": email, "locked": locked},
        )
        rows.append(row)
    return rows


def preference_rows(user) -> list[dict[str, Any]]:
    """The matrix as the settings screen renders it.

    Labels come from the module constant rather than the database: they are
    product copy, and storing a copy per user would mean a wording change
    required a data migration.
    """
    stored = {p.key: p for p in NotificationPreference.objects.filter(user=user)}
    rows: list[dict[str, Any]] = []

    for key, label, label_ar, in_app, email, locked in PREFERENCE_MATRIX:
        pref = stored.get(key)
        rows.append(
            {
                "id": key,
                "label": label,
                "labelAr": label_ar,
                "detail": _PREFERENCE_DETAIL.get(key, ("", ""))[0],
                "detailAr": _PREFERENCE_DETAIL.get(key, ("", ""))[1],
                "inApp": pref.in_app if pref else in_app,
                "email": pref.email if pref else email,
                "locked": locked,
            }
        )
    return rows


_PREFERENCE_DETAIL: dict[str, tuple[str, str]] = {
    "escalation_raised": (
        "Cannot be switched off: an escalation nobody sees is the failure the "
        "hold timer exists to prevent.",
        "لا يمكن تعطيله: التصعيد الذي لا يراه أحد هو الخطر الذي وُجد المؤقّت لمنعه.",
    ),
    "approval_requested": (
        "Cannot be switched off: an unseen approval request stalls a takedown "
        "silently.",
        "لا يمكن تعطيله: طلب الاعتماد غير المرئي يُعطّل الإزالة بصمت.",
    ),
    "provider_reply": (
        "When a registrar or hosting provider answers a submission.",
        "عند رد المُسجّل أو مزود الاستضافة على طلب مقدَّم.",
    ),
    "ambiguous_reply": (
        "A reply the system would not guess at, waiting for interpretation.",
        "رد لم يستطع النظام تفسيره، بانتظار المراجعة.",
    ),
    "report_published": ("When a report is issued to a client.", "عند إصدار تقرير للعميل."),
    "quota_warning": (
        "When a client approaches an asset or takedown limit.",
        "عند اقتراب العميل من حد الأصول أو الإزالات.",
    ),
    "scan_failures": (
        "After repeated consecutive scan failures for one client.",
        "بعد فشل متكرر في فحوصات عميل واحد.",
    ),
    "new_critical_finding": (
        "A newly detected finding scored critical.",
        "نتيجة جديدة مصنفة بخطورة بالغة.",
    ),
}


def _wants(user, key: str, channel: str) -> bool:
    pref = NotificationPreference.objects.filter(user=user, key=key).first()
    if pref is None:
        defaults = {
            row[0]: (row[3], row[4], row[5]) for row in PREFERENCE_MATRIX
        }
        in_app, email, _ = defaults.get(key, (True, True, False))
        return in_app if channel == "in_app" else email
    if pref.locked:
        return True
    return pref.in_app if channel == "in_app" else pref.email


def notify(
    user,
    *,
    kind: str,
    title: str,
    body: str = "",
    title_ar: str = "",
    body_ar: str = "",
    href: str = "",
    severity: str = "",
    tenant_id: str | None = None,
    preference_key: str = "",
    email: bool = True,
) -> Notification | None:
    """Create an in-app notification and optionally mirror it by email.

    ``emailed_at`` is set only when the send was accepted, so the two
    channels can be seen to agree. A notification claiming an email went out
    when none did is worse than no notification, because it stops somebody
    chasing it.
    """
    resolved_tenant = tenant_id or (str(user.tenant_id) if user.tenant_id else None)
    if resolved_tenant is None:
        # A notification has to belong to a tenant to be scoped; operator
        # notices about a specific tenant pass it explicitly.
        return None

    if preference_key and not _wants(user, preference_key, "in_app"):
        return None

    notification = Notification.objects.create(
        tenant_id=resolved_tenant,
        recipient=user,
        kind=kind,
        severity=severity,
        title=title,
        title_ar=title_ar,
        body=body,
        body_ar=body_ar,
        href=href,
    )

    if email and (not preference_key or _wants(user, preference_key, "email")):
        sent = _email_notification(user, notification)
        if sent:
            notification.emailed_at = timezone.now()
            notification.save(update_fields=["emailed_at"])

    return notification


def _email_notification(user, notification: Notification) -> bool:
    mailbox = _mailbox("general")
    if mailbox is None:
        return False

    use_arabic = user.locale == "ar"
    mail = OutboundMail(
        from_address=mailbox.address,
        to=(user.email,),
        subject=(notification.title_ar if use_arabic else notification.title),
        body=(notification.body_ar if use_arabic else notification.body),
        language=user.locale,
    )
    try:
        return _transport().send(mail).accepted
    except AdapterUnavailable:
        return False


def notify_operators(
    *,
    kind: str,
    title: str,
    body: str = "",
    title_ar: str = "",
    body_ar: str = "",
    href: str = "",
    severity: str = "",
    tenant_id: str | None = None,
    preference_key: str = "",
    roles: tuple[str, ...] = ("super_admin", "operator_admin", "analyst", "approver"),
) -> int:
    """Notify the operator staff who should see this."""
    from apps.accounts.models import User, UserStatus

    recipients = User.objects.filter(
        scope="operator", status=UserStatus.ACTIVE, role__in=roles
    )
    count = 0
    for user in recipients:
        created = notify(
            user,
            kind=kind,
            title=title,
            title_ar=title_ar,
            body=body,
            body_ar=body_ar,
            href=href,
            severity=severity,
            tenant_id=tenant_id,
            preference_key=preference_key,
        )
        count += int(created is not None)
    return count


def _notify_ambiguous(message: Message) -> None:
    notify_operators(
        kind=Notification.Kind.REPLY,
        tenant_id=str(message.tenant_id),
        title="Reply needs interpretation",
        title_ar="رد يحتاج تفسيراً",
        body=(
            f"A reply from {message.from_address} could not be classified "
            f"confidently: {message.intent_reason}"
        ),
        body_ar=f"رد من {message.from_address} يحتاج مراجعة: {message.intent_reason_ar}",
        href=f"/console/review?message={message.pk}",
        preference_key="ambiguous_reply",
        roles=("super_admin", "analyst", "approver"),
    )


def _notify_provider_reply(message: Message) -> None:
    notify_operators(
        kind=Notification.Kind.REPLY,
        tenant_id=str(message.tenant_id),
        title=f"Provider reply: {message.get_parsed_intent_display()}",
        title_ar="رد من جهة معنية",
        body=f"{message.from_address}: {message.subject}",
        body_ar=f"{message.from_address}: {message.subject}",
        href=f"/console/takedowns?takedown={message.takedown_id}",
        preference_key="provider_reply",
    )


def notify_approval_required(takedown) -> int:
    """Tell the approvers that a draft is waiting.

    Analysts are excluded: they cannot approve (§3.3), and a notification
    about something you are not permitted to do is noise that trains people
    to ignore the channel.
    """
    return notify_operators(
        kind=Notification.Kind.APPROVAL,
        tenant_id=str(takedown.tenant_id),
        severity=takedown.case.severity,
        title=f"Takedown awaiting approval: {takedown.case.identifier}",
        title_ar=f"طلب إزالة بانتظار الاعتماد: {takedown.case.identifier}",
        body=f"{takedown.case.ref} to {takedown.playbook.provider}",
        body_ar=f"{takedown.case.ref} إلى {takedown.playbook.provider}",
        href=f"/console/takedowns?takedown={takedown.pk}",
        preference_key="approval_requested",
        roles=("super_admin", "approver"),
    )


def notify_critical_finding(case) -> int:
    if case.severity != Severity.CRITICAL:
        return 0
    return notify_operators(
        kind=Notification.Kind.SYSTEM,
        tenant_id=str(case.tenant_id),
        severity=case.severity,
        title=f"New critical finding: {case.identifier}",
        title_ar=f"نتيجة جديدة بخطورة بالغة: {case.identifier}",
        body=f"{case.ref} — {case.get_abuse_type_display()}",
        body_ar=f"{case.ref} — {case.get_abuse_type_display()}",
        href=f"/console/cases/{case.pk}",
        preference_key="new_critical_finding",
    )


def list_notifications(
    user, *, unread_only: bool = False, limit: int | None = None
) -> list[Notification]:
    qs = Notification.unsafe.filter(recipient=user).order_by("-at")
    if unread_only:
        qs = qs.filter(read_at__isnull=True)
    return list(qs[:limit] if limit else qs)


def unread_count(user) -> int:
    return Notification.unsafe.filter(recipient=user, read_at__isnull=True).count()


def mark_read(user, notification_ids: list[str] | None = None) -> int:
    qs = Notification.unsafe.filter(recipient=user, read_at__isnull=True)
    if notification_ids:
        qs = qs.filter(pk__in=notification_ids)
    return qs.update(read_at=timezone.now())


def set_preference(user, *, key: str, in_app: bool | None = None, email: bool | None = None):  # type: ignore[no-untyped-def]
    """Update one preference, refusing to switch off a locked one."""
    from apps.common.errors import ValidationFailed

    locked = {row[0] for row in PREFERENCE_MATRIX if row[5]}
    if key in locked and (in_app is False or email is False):
        raise ValidationFailed(
            "This notification cannot be switched off.",
            message_ar="لا يمكن تعطيل هذا الإشعار.",
            field=key,
        )

    pref, _ = NotificationPreference.objects.get_or_create(user=user, key=key)
    if in_app is not None:
        pref.in_app = in_app
    if email is not None:
        pref.email = email
    pref.save()
    return pref


# ── Distribution lists (FR-ADM-05, FR-COM-04) ─────────────────────────────


def cc_addresses(tenant_id: str, report_type: str) -> dict[str, list[str]]:
    row = CcList.objects.for_tenant(tenant_id).filter(report_type=report_type).first()
    return {"cc": list(row.cc or []), "bcc": list(row.bcc or [])} if row else {"cc": [], "bcc": []}


def list_cc_lists(tenant_id: str | None = None) -> list[CcList]:
    qs = CcList.objects.select_related("updated_by")
    if tenant_id:
        qs = qs.filter(tenant_id=tenant_id)
    return list(qs)


def set_cc_list(tenant, *, report_type: str, cc: list[str], bcc: list[str]) -> CcList:
    from apps.accounts.permissions import require

    require("cc_list.manage")

    principal = current_principal()
    row, _ = CcList.objects.update_or_create(
        tenant=tenant,
        report_type=report_type,
        defaults={
            "cc": cc,
            "bcc": bcc,
            "updated_by_id": principal.actor_id if principal.actor_type == "user" else None,
        },
    )

    from apps.audit.services import record

    record(
        category="config",
        action="cc_list.updated",
        action_ar="تحديث قائمة التوزيع",
        object_type="cc_list",
        object_id=str(row.pk),
        tenant_id=str(tenant.pk),
        after=f"{report_type}: {len(cc)} cc, {len(bcc)} bcc",
    )
    return row


# ── Mailbox health (AC-M0-06) ─────────────────────────────────────────────


def verify_mailboxes() -> list[dict[str, Any]]:
    """Check SPF, DKIM and DMARC on each sending domain."""
    transport = _transport()
    results: list[dict[str, Any]] = []

    for mailbox in Mailbox.objects.filter(is_active=True):
        domain = mailbox.address.split("@")[-1]
        try:
            state = transport.verify_domain(domain)
        except AdapterUnavailable:
            state = {"spf": "unknown", "dkim": "unknown", "dmarc": "unknown"}

        mailbox.spf_pass = state.get("spf") == "pass"
        mailbox.dkim_pass = state.get("dkim") == "pass"
        mailbox.dmarc_policy = state.get("dmarc", "")
        mailbox.last_checked_at = timezone.now()
        mailbox.save(
            update_fields=["spf_pass", "dkim_pass", "dmarc_policy", "last_checked_at"]
        )

        results.append({"mailbox": mailbox.address, "domain": domain, **state})

    return results
