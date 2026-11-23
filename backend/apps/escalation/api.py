"""Escalation endpoints, including the signed decision link (FR-ESC-02).

The decision endpoint is the only unauthenticated mutating endpoint in the
platform, and it is worth being explicit about why that is acceptable: the
token is signed, single-use, time-limited, bound to one escalation, and was
sent to a named response contact. It authorises one decision on one case and
grants nothing else — no session, no read access, no second use. The
alternative, requiring a console sign-in, is what FR-ESC-02 explicitly rules
out by asking for a mobile-first decision page reachable from the email.
"""

from __future__ import annotations

from typing import Any

from django.http import HttpRequest

from apps.accounts.permissions import require
from apps.common.auth import operator_scope, session_auth
from apps.common.context import system_context, tenant_context
from apps.common.schemas import CamelRouter, CamelSchema

from . import services
from .models import Escalation

escalation_router = CamelRouter(auth=session_auth)


class DecisionIn(CamelSchema):
    outcome: str  # approved | modified | cancelled
    modification: str = ""
    modification_ar: str = ""
    note: str = ""


class RaiseIn(CamelSchema):
    case_id: str
    proposed_action: str = ""
    proposed_action_ar: str = ""
    hold_minutes: int | None = None


class ContactIn(CamelSchema):
    name: str
    email: str
    name_ar: str = ""
    phone: str = ""
    tier: str = "primary"
    role_title: str = ""
    min_severity: str = ""
    is_active: bool = True


def escalation_out(escalation: Escalation) -> dict[str, Any]:
    """Mirrors Escalation in frontend/src/lib/types.ts.

    ``remainingMinutes`` goes negative once the window has passed rather than
    being clamped: the review queue shows how long an escalation has been
    sitting past its deadline, and that is the number an operator needs.
    """
    return {
        "id": str(escalation.pk),
        "caseId": str(escalation.case_id),
        "caseRef": escalation.case.ref,
        "tenantId": str(escalation.tenant_id),
        "identifier": escalation.case.identifier,
        "severity": escalation.severity,
        "raisedAt": escalation.raised_at,
        "notifiedAt": escalation.notified_at,
        "holdMinutes": escalation.hold_minutes,
        "holdExpiresAt": escalation.hold_expires_at,
        "remainingMinutes": escalation.remaining_minutes,
        "expired": escalation.expired,
        "policy": escalation.timeout_policy_at_creation,
        "outcome": escalation.outcome,
        "resolvedAt": escalation.resolved_at,
        "proposedAction": escalation.proposed_action,
        "proposedActionAr": escalation.proposed_action_ar,
        "notified": escalation.notified_contacts or [],
        "secondaryNotified": escalation.secondary_notified_at is not None,
        "secondaryDueAt": escalation.secondary_due_at,
        "decisions": [
            {
                "id": str(decision.pk),
                "outcome": decision.outcome,
                "decidedBy": decision.decided_by.name if decision.decided_by else None,
                "decidedAt": decision.decided_at,
                "modification": decision.modification or None,
                "note": decision.note or None,
                "channel": decision.channel,
                # FR-ESC-06 / FR-AUD-05: a timer firing is never presented as
                # a person deciding.
                "wasHuman": decision.was_human,
            }
            for decision in escalation.decisions.select_related("decided_by").order_by(
                "decided_at"
            )
        ],
    }


@escalation_router.get("", response=list[dict])
def list_escalations(  # type: ignore[no-untyped-def]
    request: HttpRequest, tenant: str | None = None, pending_only: bool = False
):
    require("operations.view")

    with operator_scope(request, tenant, reason="escalation list") as scoped:
        return [
            escalation_out(escalation)
            for escalation in services.list_escalations(
                scoped, pending_only=pending_only
            ).select_related("case")
        ]


@escalation_router.get("/{escalation_id}", response=dict)
def get_escalation(request: HttpRequest, escalation_id: str):  # type: ignore[no-untyped-def]
    require("operations.view")

    with operator_scope(request, reason="escalation detail"):
        escalation = services.get_escalation(escalation_id)

    with tenant_context(str(escalation.tenant_id)):
        return escalation_out(services.get_escalation(escalation_id))


@escalation_router.post("/raise", response=dict)
def raise_escalation(request: HttpRequest, payload: RaiseIn):  # type: ignore[no-untyped-def]
    """Raise an escalation for a case (FR-ESC-01).

    Permitted for an approver or super_admin only: raising one notifies named
    response contacts out of hours and starts a timer that, under
    ``auto_proceed``, can lead to action.
    """
    require("escalation.decide")

    from apps.cases.services import get_case

    with operator_scope(request, reason="escalation raise"):
        case = get_case(payload.case_id)

    with tenant_context(str(case.tenant_id)):
        result = services.raise_escalation(
            get_case(payload.case_id),
            proposed_action=payload.proposed_action,
            proposed_action_ar=payload.proposed_action_ar,
            hold_minutes=payload.hold_minutes,
        )
        return {
            **escalation_out(result.escalation),
            "notifiedNow": result.notified,
        }


@escalation_router.post("/{escalation_id}/decide", response=dict)
def decide(request: HttpRequest, escalation_id: str, payload: DecisionIn):  # type: ignore[no-untyped-def]
    """FR-ESC-04 — decide from the console."""
    require("escalation.decide")

    with operator_scope(request, reason="escalation decision"):
        escalation = services.get_escalation(escalation_id)

    with tenant_context(str(escalation.tenant_id)):
        escalation = services.get_escalation(escalation_id)
        services.decide(
            escalation,
            outcome=payload.outcome,
            modification=payload.modification,
            modification_ar=payload.modification_ar,
            note=payload.note,
            channel="console",
        )
        return escalation_out(services.get_escalation(escalation_id))


# ── The signed decision link (FR-ESC-02) ──────────────────────────────────


@escalation_router.get("/decide/{token}", response=dict, auth=None)
def decision_page(request: HttpRequest, token: str):  # type: ignore[no-untyped-def]
    """What a signed decision link opens.

    Returns only what the responder needs to decide — the case, the proposed
    action, the deadline and the policy — and no other tenant data. The link
    is not consumed by viewing it, only by deciding, so a responder can read
    the page, think, and come back.
    """
    with system_context("escalation decision link"):
        escalation, link = services.resolve_decision_link(token)

        with tenant_context(str(escalation.tenant_id)):
            case = escalation.case
            return {
                "escalationId": str(escalation.pk),
                "caseRef": case.ref,
                "identifier": case.identifier,
                "punycode": case.punycode or None,
                "severity": escalation.severity,
                "abuseType": case.abuse_type,
                "hostingState": case.hosting_state,
                "tenantName": case.tenant.name,
                "tenantNameAr": case.tenant.name_ar,
                "firstDetected": case.first_detected,
                "proposedAction": escalation.proposed_action,
                "proposedActionAr": escalation.proposed_action_ar,
                "holdExpiresAt": escalation.hold_expires_at,
                "remainingMinutes": escalation.remaining_minutes,
                "policy": escalation.timeout_policy_at_creation,
                "outcome": escalation.outcome,
                "stillPending": escalation.pending,
                "contact": link.contact.name if link.contact else None,
                "evidenceCount": case.evidence_objects.count(),
            }


@escalation_router.post("/decide/{token}", response=dict, auth=None)
def decide_via_link(request: HttpRequest, token: str, payload: DecisionIn):  # type: ignore[no-untyped-def]
    """Record a decision made through a signed link.

    The link is consumed here and nowhere else, so a forwarded email cannot
    be used twice.
    """
    with system_context("escalation decision link"):
        escalation, link = services.resolve_decision_link(token)

        with tenant_context(str(escalation.tenant_id)):
            services.decide(
                escalation,
                outcome=payload.outcome,
                modification=payload.modification,
                modification_ar=payload.modification_ar,
                note=payload.note,
                channel="signed_link",
                link=link,
            )
            return {
                "escalationId": str(escalation.pk),
                "outcome": escalation.outcome,
                "resolvedAt": escalation.resolved_at,
            }


# ── Contacts (FR-ESC-01, FR-ESC-08) ───────────────────────────────────────


@escalation_router.get("/contacts/{tenant_id}", response=list[dict])
def list_contacts(request: HttpRequest, tenant_id: str):  # type: ignore[no-untyped-def]
    require("escalation.configure")

    with operator_scope(request, tenant_id, reason="escalation contacts") as scoped:
        return [
            {
                "id": str(contact.pk),
                "name": contact.name,
                "nameAr": contact.name_ar,
                "email": contact.email,
                "phone": contact.phone,
                "tier": contact.tier,
                "roleTitle": contact.role_title,
                "minSeverity": contact.min_severity or None,
                "isActive": contact.is_active,
            }
            for contact in services.list_contacts(str(scoped))
        ]


@escalation_router.post("/contacts/{tenant_id}", response=dict)
def create_contact(request: HttpRequest, tenant_id: str, payload: ContactIn):  # type: ignore[no-untyped-def]
    require("escalation.configure")

    from apps.tenancy.services import get_tenant

    with operator_scope(request, tenant_id, reason="escalation contact"):
        contact = services.upsert_contact(
            get_tenant(tenant_id),
            name=payload.name,
            name_ar=payload.name_ar,
            email=payload.email,
            phone=payload.phone,
            tier=payload.tier,
            role_title=payload.role_title,
            min_severity=payload.min_severity,
            is_active=payload.is_active,
        )
        return {"id": str(contact.pk), "name": contact.name, "tier": contact.tier}


@escalation_router.post("/expire-due", response=dict)
def expire_due(request: HttpRequest):  # type: ignore[no-untyped-def]
    """Run the hold-timer sweep now (AC-M3-07).

    Exposed so the acceptance criterion can be demonstrated without waiting
    for a scheduler tick. Under the default policy it takes no action and
    records that the window passed; under ``auto_proceed`` it carries out the
    proposed action and logs it as ``acted_on_timeout``.
    """
    require("platform.configure")
    return services.expire_due()
