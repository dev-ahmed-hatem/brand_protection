"""Notification, correspondence and distribution-list endpoints."""

from __future__ import annotations

from typing import Any

from django.http import HttpRequest

from apps.accounts.permissions import require
from apps.common.auth import current_user, operator_scope, session_auth
from apps.common.context import tenant_context
from apps.common.schemas import CamelRouter, CamelSchema, Ok
from apps.tenancy.services import get_tenant

from . import services
from .models import Message, Notification

notifications_router = CamelRouter(auth=session_auth)


class MarkReadIn(CamelSchema):
    ids: list[str] | None = None


class ResolveIn(CamelSchema):
    intent: str
    note: str = ""


class CcListIn(CamelSchema):
    report_type: str
    cc: list[str] = []
    bcc: list[str] = []


def notification_out(notification: Notification) -> dict[str, Any]:
    """Mirrors Notification in frontend/src/lib/types.ts."""
    return {
        "id": str(notification.pk),
        "at": notification.at,
        "kind": notification.kind,
        "severity": notification.severity or None,
        "title": notification.title,
        "titleAr": notification.title_ar,
        "body": notification.body,
        "bodyAr": notification.body_ar,
        "tenantId": str(notification.tenant_id) if notification.tenant_id else None,
        "href": notification.href or None,
        "read": notification.read,
        # Kept so the two channels can be *seen* to agree. A notification
        # claiming an email went out when none did is worse than none at all.
        "emailedAt": notification.emailed_at,
    }


# ── Notifications (FR-COM-10) ─────────────────────────────────────────────


@notifications_router.get("", response=dict)
def list_notifications(request: HttpRequest, unread_only: bool = False, limit: int = 50):  # type: ignore[no-untyped-def]
    """Your own notifications.

    Takes no user id, by the same rule as ``currentUser``: a user id in a URL
    is how an IDOR gets built.
    """
    user = current_user(request)
    return {
        "unread": services.unread_count(user),
        "items": [
            notification_out(n)
            for n in services.list_notifications(
                user, unread_only=unread_only, limit=limit
            )
        ],
    }


@notifications_router.post("/read", response=dict)
def mark_read(request: HttpRequest, payload: MarkReadIn):  # type: ignore[no-untyped-def]
    user = current_user(request)
    marked = services.mark_read(user, payload.ids)
    return {"marked": marked, "unread": services.unread_count(user)}


# ── Inbound correspondence (AC-M3-08) ─────────────────────────────────────


@notifications_router.get("/messages", response=dict)
def list_messages(  # type: ignore[no-untyped-def]
    request: HttpRequest,
    tenant: str | None = None,
    needs_review: bool = False,
    limit: int = 100,
):
    require("operations.view")

    with operator_scope(request, tenant, reason="correspondence list"):
        qs = Message.objects.select_related("case", "takedown", "mailbox")
        if tenant:
            qs = qs.filter(tenant_id=tenant)
        if needs_review:
            qs = qs.filter(needs_review=True, direction=Message.Direction.INBOUND)

        total = qs.count()
        rows = qs.order_by("-created_at")[:limit]

        return {
            "total": total,
            "items": [
                {
                    "id": str(m.pk),
                    "tenantId": str(m.tenant_id),
                    "direction": m.direction,
                    "from": m.from_address,
                    "to": m.to_addresses,
                    "subject": m.subject,
                    "excerpt": m.body[:280],
                    "at": m.at,
                    "caseId": str(m.case_id) if m.case_id else None,
                    "caseRef": m.case.ref if m.case else None,
                    "takedownId": str(m.takedown_id) if m.takedown_id else None,
                    "intent": m.parsed_intent,
                    "intentReason": m.intent_reason,
                    "intentReasonAr": m.intent_reason_ar,
                    "intentConfidence": m.intent_confidence,
                    "needsReview": m.needs_review,
                    "reviewedBy": m.reviewed_by.name if m.reviewed_by else None,
                    "deliveryStatus": m.delivery_status,
                    "deliveryError": m.delivery_error or None,
                    # True for the mock transport, so demo correspondence is
                    # never mistaken for a real submission to a provider.
                    "sandbox": m.sandbox,
                }
                for m in rows
            ],
        }


@notifications_router.post("/messages/{message_id}/resolve", response=dict)
def resolve_ambiguous(request: HttpRequest, message_id: str, payload: ResolveIn):  # type: ignore[no-untyped-def]
    """An analyst interpreting a reply the classifier would not guess at.

    This is the human half of AC-M3-08: the system routes what it cannot
    classify confidently, and a person decides what it meant.
    """
    require("case.work")

    with operator_scope(request, reason="ambiguous reply resolution"):
        message = Message.objects.filter(pk=message_id).first()
        if message is None:
            from apps.common.errors import NotFound

            raise NotFound(f"No message {message_id}")

    with tenant_context(str(message.tenant_id)):
        updated = services.resolve_ambiguous(
            message_id, intent=payload.intent, note=payload.note
        )
        return {
            "id": str(updated.pk),
            "intent": updated.parsed_intent,
            "needsReview": updated.needs_review,
            "reviewedAt": updated.reviewed_at,
        }


@notifications_router.post("/poll", response=dict)
def poll(request: HttpRequest):  # type: ignore[no-untyped-def]
    """Read the operator mailboxes now.

    Exposed so AC-M3-04 and AC-M3-08 can be demonstrated without waiting for
    a scheduler tick: submit a takedown, poll, and watch the reply thread
    onto it and either advance the state or land in the review queue.
    """
    require("platform.configure")

    result = services.poll_mailboxes()
    return {
        "received": result.received,
        "threaded": result.threaded,
        "acted": result.acted,
        "needsReview": result.needs_review,
        "unmatched": result.unmatched,
    }


@notifications_router.get("/mailboxes", response=list[dict])
def list_mailboxes(request: HttpRequest):  # type: ignore[no-untyped-def]
    """Operator mailboxes and their sending-domain health (AC-M0-06)."""
    require("operations.view")

    from .models import Mailbox

    return [
        {
            "id": str(mailbox.pk),
            "address": mailbox.address,
            "label": mailbox.label,
            "purpose": mailbox.purpose,
            "transport": mailbox.transport,
            "isActive": mailbox.is_active,
            "spf": "pass" if mailbox.spf_pass else "fail",
            "dkim": "pass" if mailbox.dkim_pass else "fail",
            "dmarc": mailbox.dmarc_policy or "none",
            "lastCheckedAt": mailbox.last_checked_at,
        }
        for mailbox in Mailbox.objects.all()
    ]


@notifications_router.post("/mailboxes/verify", response=list[dict])
def verify_mailboxes(request: HttpRequest):  # type: ignore[no-untyped-def]
    require("platform.configure")
    return services.verify_mailboxes()


@notifications_router.get("/outbox", response=list[dict])
def outbox(request: HttpRequest, limit: int = 50):  # type: ignore[no-untyped-def]
    """What the mock transport would have sent.

    Exists only while the mail adapter is mock-backed: without it, a demo has
    no way to show that a takedown submission produced a real, correctly
    addressed message. The endpoint reports its own synthetic nature.
    """
    require("operations.view")

    from adapters.base import mail_transport

    transport = mail_transport()
    entries = getattr(getattr(transport, "outbox", None), "messages", [])

    return [
        {
            "messageId": entry.message_id,
            "from": entry.mail.from_address,
            "to": list(entry.mail.to),
            "cc": list(entry.mail.cc),
            "subject": entry.mail.subject,
            "body": entry.mail.body[:2000],
            "attachments": [a.filename for a in entry.mail.attachments],
            "sentAt": entry.sent_at,
            "replied": entry.replied,
            "synthetic": True,
            "transport": transport.name,
        }
        for entry in list(entries)[-limit:]
    ]


# ── Distribution lists (FR-ADM-05, FR-COM-04) ─────────────────────────────


@notifications_router.get("/cc-lists", response=list[dict])
def list_cc_lists(request: HttpRequest, tenant: str | None = None):  # type: ignore[no-untyped-def]
    require("operations.view")

    with operator_scope(request, tenant, reason="distribution lists") as scoped:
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
            for row in services.list_cc_lists(scoped)
        ]


@notifications_router.put("/cc-lists/{tenant_id}", response=dict)
def set_cc_list(request: HttpRequest, tenant_id: str, payload: CcListIn):  # type: ignore[no-untyped-def]
    require("cc_list.manage")

    with operator_scope(request, tenant_id, reason="distribution list update"):
        row = services.set_cc_list(
            get_tenant(tenant_id),
            report_type=payload.report_type,
            cc=payload.cc,
            bcc=payload.bcc,
        )
        return {
            "id": str(row.pk),
            "reportType": row.report_type,
            "cc": row.cc,
            "bcc": row.bcc,
        }


@notifications_router.get("/preferences/matrix", response=list[dict])
def preference_matrix(request: HttpRequest):  # type: ignore[no-untyped-def]
    """The notification preference matrix for the signed-in user."""
    return services.preference_rows(current_user(request))


@notifications_router.post("/test", response=Ok)
def send_test(request: HttpRequest):  # type: ignore[no-untyped-def]
    """Send yourself a notification, to prove the channel works end to end.

    To the caller, with no recipient parameter. A test notification that
    could be aimed at an address of somebody's choosing is a way to send
    mail from this platform with none of the controls the real ones carry.

    An operator has no tenant of their own, and ``Notification`` is
    tenant-scoped, so one is borrowed purely for attribution — oldest first
    so the same operator gets the same row every time rather than whichever
    tenant the database happened to return. The notification is the
    caller's either way; the tenant is a required column, not an audience.
    """
    require("operations.view")

    user = current_user(request)
    if not user.tenant_id:
        from apps.tenancy.models import Tenant

        # `objects`, not `unsafe`: Tenant is the root of the isolation
        # hierarchy rather than a row inside it, so it is an ordinary model
        # with one manager. `Tenant.unsafe` never existed and this line
        # raised AttributeError for every operator who pressed the button.
        tenant = Tenant.objects.order_by("created_at").first()
        tenant_id = str(tenant.pk) if tenant else None
    else:
        tenant_id = str(user.tenant_id)

    if tenant_id is None:
        from apps.common.errors import Conflict

        raise Conflict("No tenant exists to attribute a test notification to")

    with tenant_context(tenant_id):
        services.notify(
            user,
            kind=Notification.Kind.SYSTEM,
            title="Test notification",
            title_ar="إشعار تجريبي",
            body="If you can see this, in-app notifications are working.",
            body_ar="إذا ظهر هذا الإشعار فإن الإشعارات داخل التطبيق تعمل.",
            tenant_id=tenant_id,
        )
    return {"ok": True}
