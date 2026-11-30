"""Takedown and playbook endpoints.

The approval endpoints are where AC-M3-02 and AC-M3-03 are demonstrated: an
analyst attempting to approve or submit is refused server-side, and the
drafting user cannot approve their own draft. Both refusals come from the
service layer, so they hold for any caller — including a management command
or a bulk action, not only this router.
"""

from __future__ import annotations

from typing import Any

from django.http import HttpRequest

from apps.accounts.permissions import has, require
from apps.common.auth import operator_scope, session_auth
from apps.common.context import tenant_context
from apps.common.errors import ValidationFailed
from apps.common.schemas import CamelRouter, CamelSchema

from . import services
from .models import Playbook, Takedown

takedown_router = CamelRouter(auth=session_auth)


class DraftIn(CamelSchema):
    case_id: str
    playbook_id: str | None = None
    use_agent: bool = True
    subject: str = ""
    body: str = ""
    subject_ar: str = ""
    body_ar: str = ""
    language: str = ""


class EditIn(CamelSchema):
    subject: str | None = None
    body: str | None = None
    subject_ar: str | None = None
    body_ar: str | None = None


class ApproveIn(CamelSchema):
    note: str = ""


class RejectIn(CamelSchema):
    reason: str
    reason_ar: str = ""


class SubmitIn(CamelSchema):
    #: Defaults to the draft's own flag, which is sandbox unless an operator
    #: deliberately turned it off. The safe default is the one that cannot
    #: email a real abuse desk during a demo.
    sandbox: bool | None = None


class PlaybookIn(CamelSchema):
    """A new playbook.

    Required is the set without which it cannot be selected or sent: who it
    addresses, what kind of provider that is, through which channel, and to
    what destination. Everything else has a default that is safe to live with
    — ``requires_brand_seed`` on, because asserting someone else's trade mark
    with no authority on file is the expensive mistake (FR-TEN-06), and an
    empty ``applies_to``, which means *any* abuse type rather than none.
    """

    provider: str
    kind: str
    channel: str
    destination: str
    provider_ar: str = ""
    applies_to: list[str] = []
    requires_brand_seed: bool = True
    language: str = "en"
    escalate_after_days: int = 7
    expected_response_days: int = 5
    escalation_path: str = ""
    escalation_path_ar: str = ""
    policy_citation: str = ""
    subject_template: str = ""
    body_template: str = ""
    subject_template_ar: str = ""
    body_template_ar: str = ""
    is_active: bool = True


class PlaybookPatchIn(CamelSchema):
    """An edit to a playbook: a field left out is left alone.

    ``PlaybookIn`` served both verbs until this slice, which made the PATCH a
    full replace wearing the wrong name. Every field it did not mention
    arrived carrying a default, so an edit that sent only a destination also
    turned ``requires_brand_seed`` back on, blanked all four templates, reset
    both day windows, and un-retired a playbook that had been deactivated.
    Nothing refused it and nothing recorded what it had done.

    Every field here is optional, the handler passes on only the ones that
    were actually sent, and the service compares each against what was there
    — which is also what lets the audit record name the fields that moved
    rather than claiming that all of them did.
    """

    provider: str | None = None
    kind: str | None = None
    channel: str | None = None
    destination: str | None = None
    provider_ar: str | None = None
    applies_to: list[str] | None = None
    requires_brand_seed: bool | None = None
    language: str | None = None
    escalate_after_days: int | None = None
    expected_response_days: int | None = None
    escalation_path: str | None = None
    escalation_path_ar: str | None = None
    policy_citation: str | None = None
    subject_template: str | None = None
    body_template: str | None = None
    subject_template_ar: str | None = None
    body_template_ar: str | None = None
    is_active: bool | None = None


def takedown_row_out(takedown: Takedown) -> dict[str, Any]:
    """A takedown with just enough of its case for a list row.

    ``canApprove`` comes from ``takedown_out``, which computes it for the
    current principal so the console can disable the button — the server
    re-checks on the call, because FR-RBAC-02 is explicit that hiding a
    control is never the control.
    """
    from apps.cases.serializers import takedown_out

    return {
        **takedown_out(takedown),
        "caseId": str(takedown.case_id),
        "caseRef": takedown.case.ref,
        "tenantId": str(takedown.tenant_id),
        "identifier": takedown.case.identifier,
        "severity": takedown.case.severity,
        "caseState": takedown.case.state,
        "playbookKind": takedown.playbook.kind,
        "destination": takedown.playbook.destination,
        "dueForEscalation": takedown.due_for_escalation,
        "fourEyesRequired": takedown.case.tenant.four_eyes_required,
    }


def playbook_out(playbook: Playbook) -> dict[str, Any]:
    """Mirrors ProviderPlaybook in frontend/src/lib/types.ts.

    Three keys here are about the difference between reading a playbook and
    editing one.

    ``appliesTo`` is the *resolved* list: an empty ``applies_to`` means the
    playbook is selected for any abuse type, and ``applies_to_types`` expands
    that to the full vocabulary so a reader sees what it will actually match.
    Round-tripped through an edit form, that expansion is lossy in the
    dangerous direction — a playbook that matched anything would come back
    pinned to today's eleven types, and the next type added to the platform
    would silently stop selecting it. ``appliesToAll`` carries the
    distinction the expansion destroys, so the editor can offer "any" as the
    thing it actually is.

    ``outcomesAsOf`` is ``recomputed_at``, named for what it means rather
    than for the column: the figures move both on a full recomputation and
    incrementally as takedowns resolve, so the only true reading of that
    timestamp is "the numbers are current as of".

    The four templates are served because this is the screen that edits them.
    They are what is sent to a provider over our signature, and an editor that
    could not show the current wording could only replace it blind.
    """
    outcome = getattr(playbook, "outcome", None)
    return {
        "id": str(playbook.pk),
        "provider": playbook.provider,
        "providerAr": playbook.provider_ar or playbook.provider,
        "kind": playbook.kind,
        "channel": playbook.channel,
        "destination": playbook.destination,
        "appliesTo": playbook.applies_to_types,
        "appliesToAll": not playbook.applies_to,
        "subjectTemplate": playbook.subject_template,
        "bodyTemplate": playbook.body_template,
        "subjectTemplateAr": playbook.subject_template_ar,
        "bodyTemplateAr": playbook.body_template_ar,
        "outcomesAsOf": outcome.recomputed_at if outcome else None,
        "escalateAfterDays": playbook.escalate_after_days,
        "expectedResponseDays": playbook.expected_response_days,
        "escalationPath": playbook.escalation_path,
        "escalationPathAr": playbook.escalation_path_ar,
        "requiresBrandSeed": playbook.requires_brand_seed,
        "policyCitation": playbook.policy_citation or None,
        "submitted90d": outcome.submitted_90d if outcome else 0,
        "removed90d": outcome.removed_90d if outcome else 0,
        "rejected90d": outcome.rejected_90d if outcome else 0,
        "medianHours": outcome.median_hours if outcome else 0.0,
        "removalRate": round(outcome.removal_rate, 3) if outcome else 0.0,
        "language": playbook.language,
        "isActive": playbook.is_active,
        "updatedBy": playbook.updated_by.name if playbook.updated_by else None,
        "updatedAt": playbook.updated_at,
    }


def _load(takedown_id: str) -> Takedown:
    return services.get_takedown(takedown_id)


# ── Lists ─────────────────────────────────────────────────────────────────


@takedown_router.get("", response=dict)
def list_takedowns(  # type: ignore[no-untyped-def]
    request: HttpRequest,
    tenant: str | None = None,
    state: str | None = None,
    limit: int = 200,
):
    require("findings.view_own_tenant")

    with operator_scope(request, tenant, reason="takedown list") as scoped:
        qs = services.list_takedowns(scoped, states=[state] if state else None)
        total = qs.count()
        rows = qs.select_related(
            "case", "case__tenant", "playbook", "playbook__outcome",
            "drafted_by", "approved_by",
        ).order_by("-drafted_at")[:limit]

        return {
            "total": total,
            "items": [takedown_row_out(takedown) for takedown in rows],
        }


@takedown_router.get("/pipeline", response=list[dict])
def pipeline(request: HttpRequest, tenant: str | None = None):  # type: ignore[no-untyped-def]
    require("findings.view_own_tenant")
    with operator_scope(request, tenant, reason="takedown pipeline") as scoped:
        return services.pipeline(scoped)


@takedown_router.get("/{takedown_id}", response=dict)
def get_takedown(request: HttpRequest, takedown_id: str):  # type: ignore[no-untyped-def]
    require("findings.view_own_tenant")

    with operator_scope(request, reason="takedown detail"):
        takedown = _load(takedown_id)

    with tenant_context(str(takedown.tenant_id)):
        takedown = _load(takedown_id)
        return {
            **takedown_row_out(takedown),
            "events": [
                {
                    "id": str(event.pk),
                    "at": event.occurred_at,
                    "actorKind": event.actor_kind,
                    "actor": event.actor,
                    "action": event.action,
                    "actionAr": event.action_ar or event.action,
                    "from": event.from_state or None,
                    "to": event.to_state or None,
                    "note": event.note or None,
                }
                for event in takedown.events.order_by("occurred_at")
            ],
            "messages": [
                {
                    "id": str(m.pk),
                    "direction": m.direction,
                    "from": m.from_address,
                    "subject": m.subject,
                    "body": m.body,
                    "at": m.at,
                    "intent": m.parsed_intent,
                    "intentConfidence": m.intent_confidence,
                    "needsReview": m.needs_review,
                    "sandbox": m.sandbox,
                }
                for m in takedown.messages.order_by("created_at")
            ],
        }


# ── Drafting and approval ─────────────────────────────────────────────────


@takedown_router.post("/draft", response=dict)
def draft(request: HttpRequest, payload: DraftIn):  # type: ignore[no-untyped-def]
    """FR-AI-04 / FR-TKD — produce a draft into the approval queue."""
    require("takedown.draft")

    from apps.cases.services import get_case

    with operator_scope(request, reason="takedown draft"):
        case = get_case(payload.case_id)

    with tenant_context(str(case.tenant_id)):
        case = get_case(payload.case_id)
        playbook = None
        if payload.playbook_id:
            playbook = Playbook.objects.filter(pk=payload.playbook_id).first()

        result = services.draft(
            case,
            playbook=playbook,
            use_agent=payload.use_agent,
            subject=payload.subject,
            body=payload.body,
            subject_ar=payload.subject_ar,
            body_ar=payload.body_ar,
            language=payload.language,
        )
        return {
            **takedown_row_out(result.takedown),
            "agentInvocationId": result.agent_invocation_id,
        }


@takedown_router.patch("/{takedown_id}", response=dict)
def edit(request: HttpRequest, takedown_id: str, payload: EditIn):  # type: ignore[no-untyped-def]
    require("takedown.draft")

    with operator_scope(request, reason="takedown edit"):
        takedown = _load(takedown_id)

    with tenant_context(str(takedown.tenant_id)):
        return takedown_row_out(
            services.edit_draft(
                _load(takedown_id),
                subject=payload.subject,
                body=payload.body,
                subject_ar=payload.subject_ar,
                body_ar=payload.body_ar,
            )
        )


@takedown_router.post("/{takedown_id}/request-approval", response=dict)
def request_approval(request: HttpRequest, takedown_id: str):  # type: ignore[no-untyped-def]
    with operator_scope(request, reason="approval request"):
        takedown = _load(takedown_id)

    with tenant_context(str(takedown.tenant_id)):
        takedown = services.request_approval(_load(takedown_id))

        from apps.comms.services import notify_approval_required

        notify_approval_required(takedown)
        return takedown_row_out(takedown)


@takedown_router.post("/{takedown_id}/approve", response=dict)
def approve(request: HttpRequest, takedown_id: str, payload: ApproveIn):  # type: ignore[no-untyped-def]
    """AC-M3-02 / AC-M3-03 — role and four-eyes both enforced server-side."""
    with operator_scope(request, reason="takedown approval"):
        takedown = _load(takedown_id)

    with tenant_context(str(takedown.tenant_id)):
        return takedown_row_out(services.approve(_load(takedown_id), note=payload.note))


@takedown_router.post("/{takedown_id}/reject", response=dict)
def reject(request: HttpRequest, takedown_id: str, payload: RejectIn):  # type: ignore[no-untyped-def]
    with operator_scope(request, reason="draft returned"):
        takedown = _load(takedown_id)

    with tenant_context(str(takedown.tenant_id)):
        return takedown_row_out(
            services.reject_draft(
                _load(takedown_id), reason=payload.reason, reason_ar=payload.reason_ar
            )
        )


@takedown_router.post("/{takedown_id}/submit", response=dict)
def submit(request: HttpRequest, takedown_id: str, payload: SubmitIn):  # type: ignore[no-untyped-def]
    """Send an approved takedown.

    Three gates were already cleared or are cleared here: the approver role,
    four-eyes at approval, and a valid brand-seed authorisation at submission
    (FR-TEN-06) — the last one checked now rather than at drafting, because
    the question is whether we were authorised when we acted.
    """
    with operator_scope(request, reason="takedown submission"):
        takedown = _load(takedown_id)

    with tenant_context(str(takedown.tenant_id)):
        return takedown_row_out(
            services.submit(_load(takedown_id), sandbox=payload.sandbox)
        )


@takedown_router.post("/{takedown_id}/escalate", response=dict)
def escalate(request: HttpRequest, takedown_id: str, reason: str = ""):  # type: ignore[no-untyped-def]
    require("takedown.approve")

    with operator_scope(request, reason="takedown escalation"):
        takedown = _load(takedown_id)

    with tenant_context(str(takedown.tenant_id)):
        return takedown_row_out(services.escalate(_load(takedown_id), reason=reason))


@takedown_router.get("/{takedown_id}/preview", response=dict)
def preview(request: HttpRequest, takedown_id: str):  # type: ignore[no-untyped-def]
    """The rendered request and its manifest, as it would be sent.

    The manifest is rebuilt and re-verified for the preview, so an approver
    sees the current verification state of every object they are about to
    attest to — rather than the state recorded when the draft was written.
    """
    require("takedown.draft")

    with operator_scope(request, reason="takedown preview"):
        takedown = _load(takedown_id)

    with tenant_context(str(takedown.tenant_id)):
        takedown = _load(takedown_id)
        manifest = services.build_manifest(takedown.case)
        return {
            "subject": takedown.subject,
            "subjectAr": takedown.subject_ar,
            "body": takedown.body,
            "bodyAr": takedown.body_ar,
            "destination": takedown.playbook.destination,
            "channel": takedown.channel,
            "language": takedown.language,
            "sandbox": takedown.sandbox,
            "manifest": manifest,
            "allVerified": all(item["verified"] for item in manifest),
            "canApprove": has("takedown.approve"),
        }


# ── Playbooks (FR-ADM-11) ─────────────────────────────────────────────────


@takedown_router.get("/playbooks/list", response=list[dict])
def list_playbooks(request: HttpRequest, active_only: bool = False):  # type: ignore[no-untyped-def]
    require("operations.view")
    return [playbook_out(p) for p in services.list_playbooks(active_only=active_only)]


@takedown_router.get("/playbooks/placeholders", response=dict)
def template_placeholders(request: HttpRequest):  # type: ignore[no-untyped-def]
    """The placeholders a playbook template may contain (FR-ADM-11).

    Served rather than copied into the editor, for the same reason the case
    screen reads ``stateOptions`` instead of keeping its own copy of the state
    machine: substitution happens in ``render_from_template``, so the list of
    names that actually get filled in belongs to that module. An editor
    offering a name the renderer does not fill would be offering a typo.
    """
    require("operations.view")
    return {"placeholders": list(services.TEMPLATE_PLACEHOLDERS)}


@takedown_router.post("/playbooks", response=dict)
def create_playbook(request: HttpRequest, payload: PlaybookIn):  # type: ignore[no-untyped-def]
    require("playbook.manage")
    playbook = services.upsert_playbook(None, **payload.dict(by_alias=False))
    return playbook_out(playbook)


@takedown_router.patch("/playbooks/{playbook_id}", response=dict)
def patch_playbook(request: HttpRequest, playbook_id: str, payload: PlaybookPatchIn):  # type: ignore[no-untyped-def]
    """Change the fields the caller named, and only those.

    ``exclude_unset`` is the whole of the difference between a PATCH and a
    PUT here. A field absent from the body is absent from what the service
    receives, so it keeps the value it had — and the audit record names what
    moved instead of everything that exists. Sending an explicit ``null`` is
    not "leave it alone": it is excluded too, because none of these columns
    are nullable and there is no field whose meaning is "unset".
    """
    require("playbook.manage")
    fields = {
        key: value
        for key, value in payload.dict(by_alias=False, exclude_unset=True).items()
        if value is not None
    }
    if not fields:
        raise ValidationFailed(
            "That edit named no fields to change.",
            message_ar="لم يُحدَّد أي حقل للتعديل.",
        )
    playbook = services.upsert_playbook(playbook_id, **fields)
    return playbook_out(playbook)


@takedown_router.post("/playbooks/recompute", response=dict)
def recompute_outcomes(request: HttpRequest):  # type: ignore[no-untyped-def]
    """Recompute 90-day playbook effectiveness from the takedown rows."""
    require("playbook.manage")
    return {"playbooks": services.recompute_outcomes()}


@takedown_router.get("/due-for-escalation", response=list[dict])
def due_for_escalation(request: HttpRequest):  # type: ignore[no-untyped-def]
    """Submissions a provider has not acted on within the playbook window."""
    require("operations.view")

    with operator_scope(request, reason="escalation due list"):
        return [takedown_row_out(t) for t in services.due_for_escalation()]
