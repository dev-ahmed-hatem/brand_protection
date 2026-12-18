"""Serialisation of a case into the shape the console and portal render.

The frontend's ``Case`` interface is a composite: one object carrying the
case, its latest finding's enrichment, its score factors, its evidence, its
agent runs, its timeline, its comments and its takedown. That shape is the
contract (``lib/types.ts``), so it is assembled here rather than asking every
screen to stitch six responses together.

The portal variant is the part that matters for isolation. FR-POR-07 keeps
internal comments and agent internals out of the client's view, and
:func:`portal_case_detail` is the single place that strips them — so no screen
can leak by forgetting to filter. The frontend's ``portalCase`` does the same
stripping in its mock layer, and the two agree deliberately.
"""

from __future__ import annotations

from typing import Any

from .models import Case, CaseComment

# ── Parts ─────────────────────────────────────────────────────────────────


def score_factor_out(factor) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    return {
        "id": str(factor.pk),
        "label": factor.factor_label,
        "labelAr": factor.factor_label_ar,
        "weight": factor.contribution,
        "detail": factor.detail or None,
        "detailAr": factor.detail_ar or None,
        "mandatory": factor.mandatory,
    }


def evidence_out(obj, *, include_payload: bool = False) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    """One evidence object.

    ``payload`` is only ever included for textual artefacts, and only as
    escaped-safe text — FR-CAP-06 forbids rendering captured content as live
    HTML, so the API hands over text and the UI shows it escaped or in a
    scripting-disabled iframe.
    """
    payload = None
    if include_payload and obj.kind in {
        "dom", "headers", "rdap", "dns", "tls", "capture_failure"
    }:
        from apps.evidence.services import inert_text

        payload = inert_text(obj, limit=20_000)

    return {
        "id": str(obj.pk),
        "kind": obj.kind,
        "capturedAt": obj.captured_at,
        "sha256": obj.sha256,
        "chainIndex": obj.chain_index,
        "sizeBytes": obj.byte_size,
        "agentVersion": obj.capture_agent_version,
        "verified": obj.last_verify_ok,
        "payload": payload,
        "note": obj.note or None,
        "noteAr": obj.note_ar or None,
        "contentType": obj.content_type,
        "tiered": obj.tiered_at is not None,
        # Whether a real browser produced this or the deterministic mock did.
        # Read from the agent version the capture recorded, the same way
        # `agent_run_out` reads it off the provider: one source of truth per
        # artefact rather than a flag somebody has to remember to set.
        "synthetic": "mock" in (obj.capture_agent_version or "").lower(),
    }


def agent_run_out(invocation) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    """Mirrors AgentRun. Carries the full FR-AI-06 audit record."""
    claims = [
        {
            "text": claim.text,
            "textAr": claim.text_ar,
            "kind": claim.kind,
            "cites": claim.cites or [],
            "unsupported": claim.unsupported,
        }
        for claim in invocation.claims.all()
    ]

    proposal = None
    if invocation.proposed_abuse_type or invocation.proposed_severity:
        proposal = {
            "abuseType": invocation.proposed_abuse_type or None,
            "severity": invocation.proposed_severity or None,
            "duplicateOf": invocation.proposed_duplicate_of or None,
        }

    return {
        "id": str(invocation.pk),
        "kind": invocation.agent_kind,
        "model": invocation.model_id,
        "modelVersion": invocation.model_version,
        "provider": invocation.provider,
        "promptTemplate": invocation.prompt_template_id_text,
        "promptVersion": invocation.prompt_version,
        "confidence": invocation.confidence,
        "tokensIn": invocation.tokens_in,
        "tokensOut": invocation.tokens_out,
        "latencyMs": invocation.latency_ms,
        "costUsd": float(invocation.cost_usd),
        "ranAt": invocation.ran_at,
        "reviewed": invocation.reviewer_decision,
        "reviewedBy": invocation.reviewed_by.name if invocation.reviewed_by else None,
        "reviewNote": invocation.review_note or None,
        "outcome": invocation.outcome,
        "retries": invocation.retries,
        "inputRefs": invocation.input_refs or [],
        "redactedEntities": invocation.redacted_entity_counts or {},
        "dataBoundaryEnforced": invocation.data_boundary_enforced,
        "claims": claims,
        "proposal": proposal,
        "nextSteps": invocation.next_steps or [],
        "resultingAction": invocation.resulting_action or None,
        # True whenever the output came from the mock provider, so a demo is
        # never mistaken for live model output.
        "synthetic": "mock" in invocation.provider.lower(),
    }


def event_out(event) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    return {
        "id": str(event.pk),
        "at": event.occurred_at,
        "actorKind": event.actor_kind,
        "actor": event.actor,
        "action": event.action,
        "actionAr": event.action_ar or event.action,
        "from": event.from_state or None,
        "to": event.to_state or None,
        "reason": event.reason or None,
        "reasonAr": event.reason_ar or None,
        "detail": event.detail,
    }


def comment_out(comment: CaseComment) -> dict[str, Any]:
    return {
        "id": str(comment.pk),
        "at": comment.posted_at,
        "author": comment.author_label,
        "role": comment.author_role or None,
        "visibility": comment.visibility,
        "body": comment.body,
        "bodyAr": comment.body_ar,
    }


def takedown_out(takedown, *, redact_body: bool = False) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    """Mirrors TakedownDraft.

    ``redact_body`` is the portal view: a client sees that a request was sent,
    to whom and what came back, but not the drafted text or the manifest. The
    body names the operator's reporting party and cites internal references,
    and the manifest enumerates evidence ids — neither belongs in a client
    portal (FR-POR-07).

    ``canApprove`` is computed for the principal doing the asking: the approve
    capability, plus four-eyes where the tenant requires it. It is there so a
    console can disable a button it knows will be refused — the server still
    re-checks on the call, because FR-RBAC-02 is explicit that hiding a
    control is never the control.
    """
    from apps.takedown import services as takedown_services

    can_approve = False
    if takedown.state == "pending_approval":
        try:
            takedown_services.assert_can_approve(takedown)
        except Exception:  # noqa: BLE001 - any refusal means "no"
            can_approve = False
        else:
            can_approve = True

    return {
        "canApprove": can_approve,
        "id": str(takedown.pk),
        "provider": takedown.playbook.provider,
        "providerAr": takedown.playbook.provider_ar or takedown.playbook.provider,
        "playbook": str(takedown.playbook.pk),
        "channel": takedown.channel,
        "state": takedown.state,
        "subject": "" if redact_body else takedown.subject,
        "subjectAr": "" if redact_body else takedown.subject_ar,
        "body": "" if redact_body else takedown.body,
        "bodyAr": "" if redact_body else takedown.body_ar,
        "draftedBy": takedown.drafted_by.name if takedown.drafted_by else "system",
        "draftedAt": takedown.drafted_at,
        "approvedBy": takedown.approved_by.name if takedown.approved_by else None,
        "approvedAt": takedown.approved_at,
        "submittedAt": takedown.submitted_at,
        "resolvedAt": takedown.resolved_at,
        "daysOpen": takedown.days_open,
        "escalateAfterDays": takedown.escalate_after_days,
        "escalatedAt": takedown.escalated_at,
        "sandbox": takedown.sandbox,
        "rejectionReason": takedown.rejection_reason or None,
        "manifest": (
            []
            if redact_body
            else [
                {
                    "evidenceId": item.get("evidenceId"),
                    "label": item.get("label"),
                    "labelAr": item.get("labelAr"),
                    "sha256": item.get("sha256"),
                    "verified": item.get("verified", True),
                }
                for item in (takedown.evidence_manifest or [])
            ]
        ),
    }


def whois_out(finding) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    """Registration and infrastructure enrichment.

    Returned even with no finding attached, with empty values rather than
    null, because the case screen renders a fixed table and a missing key
    reads as a bug where an empty cell reads as "not known".
    """
    if finding is None:
        return {
            "registrar": "",
            "registrant": None,
            "registeredAt": None,
            "nameservers": [],
            "ip": "",
            "asn": "",
            "country": "",
            "mx": False,
            "certIssuer": None,
            "certFirstSeen": None,
            "redirectChain": [],
            "finalUrl": "",
        }

    enrichment = finding.enrichment or {}
    return {
        "registrar": finding.registrar,
        "registrant": finding.registrant or None,
        "registeredAt": finding.registered_at,
        "nameservers": enrichment.get("nameservers") or [],
        "ip": finding.ip,
        "asn": finding.asn,
        "country": finding.country,
        "mx": finding.has_mx,
        "certIssuer": finding.cert_issuer or None,
        "certFirstSeen": finding.cert_first_seen,
        "redirectChain": enrichment.get("redirectChain") or [],
        "finalUrl": finding.final_url,
    }


def visual_out(finding) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    """The three-stage similarity ladder (FR-SCORE-07, D-19).

    Each stage is reported separately, and ``vision`` stays null unless both
    cheaper stages passed — which is what makes the cost control in
    Architecture §7.5 auditable from the data rather than taken on trust.
    """
    if finding is None:
        return {"phash": 0.0, "clip": 0.0, "vision": None, "reference": ""}
    return {
        "phash": finding.phash_score or 0.0,
        "clip": finding.clip_score or 0.0,
        "vision": finding.vision_score,
        "reference": finding.visual_reference,
    }


# ── Whole case ────────────────────────────────────────────────────────────


def case_list_out(case: Case) -> dict[str, Any]:
    """The flat shape a case table row needs.

    Deliberately without evidence, agent runs, events or comments: a case list
    of several hundred rows must not trigger four joins per row, and no table
    column shows any of them.
    """
    finding = case.latest_finding
    return {
        "id": str(case.pk),
        "ref": case.ref,
        "tenantId": str(case.tenant_id),
        "identifier": case.identifier,
        "punycode": case.punycode or None,
        "confusable": case.confusable,
        "severity": case.severity,
        "severityOverriddenBy": (
            case.severity_overridden_by.name if case.severity_overridden_by else None
        ),
        "state": case.state,
        "abuseType": case.abuse_type,
        "hostingState": case.hosting_state,
        # Empty string rather than null for a domain: the frontend union is
        # `Platform | ""`, and a table that filters on it reads "" as "the
        # channel that needs no naming" without a null check per row.
        "platform": case.platform,
        "source": case.source,
        "milestone": case.milestone,
        "firstDetected": case.first_detected,
        "lastSeen": case.last_seen,
        "detections": case.detections,
        "assignee": case.assignee.name if case.assignee else None,
        "assigneeId": str(case.assignee_id) if case.assignee_id else None,
        "score": case.score,
        "scoreMax": case.score_max,
        "campaignId": str(case.campaign_id) if case.campaign_id else None,
        "ageDays": case.age_days,
        "isOpen": case.is_open,
        "agentEnrichmentMissing": case.agent_enrichment_missing,
        "remediationConfirmedBy": (
            case.remediation_confirmed_by.name if case.remediation_confirmed_by else None
        ),
        "remediationConfirmedAt": case.remediation_confirmed_at,
        "registrar": finding.registrar if finding else "",
        "ip": finding.ip if finding else "",
    }


def case_detail_out(case: Case) -> dict[str, Any]:
    """The full composite the case screen renders."""
    from apps.scoring.services import factors_for

    from .services import permitted_transitions

    finding = case.latest_finding
    takedown = case.takedowns.order_by("-drafted_at").select_related(
        "playbook", "drafted_by", "approved_by"
    ).first()

    return {
        **case_list_out(case),
        "factors": [
            score_factor_out(factor)
            for factor in (factors_for(str(finding.pk)) if finding else [])
        ],
        "evidence": [
            evidence_out(obj, include_payload=True)
            for obj in case.evidence_objects.order_by("chain_index")
        ],
        "agentRuns": [
            agent_run_out(invocation)
            for invocation in case.agent_invocations.prefetch_related("claims")
            .select_related("reviewed_by")
            .order_by("-ran_at")
        ],
        "events": [event_out(event) for event in case.events.order_by("occurred_at")],
        "comments": [
            comment_out(comment) for comment in case.comments.order_by("posted_at")
        ],
        # The legal next moves for this case, from the state machine that owns
        # them. The screen draws the control; the service decides what the
        # control may offer.
        "stateOptions": permitted_transitions(case),
        "takedown": takedown_out(takedown) if takedown else None,
        "takedowns": [
            takedown_out(t)
            for t in case.takedowns.select_related(
                "playbook", "drafted_by", "approved_by"
            ).order_by("-drafted_at")
        ],
        "relatedCaseIds": [
            {
                "id": str(relation.related_case_id),
                "ref": relation.related_case.ref,
                "attribute": relation.attribute,
                "attributeAr": relation.attribute_ar or relation.attribute,
                "sharedValue": relation.shared_value,
                "confidence": relation.confidence,
                "accepted": relation.accepted,
            }
            for relation in case.relations.select_related("related_case").order_by(
                "-confidence"
            )
        ],
        "escalations": [
            {
                "id": str(escalation.pk),
                "raisedAt": escalation.raised_at,
                "holdMinutes": escalation.hold_minutes,
                "remainingMinutes": escalation.remaining_minutes,
                "policy": escalation.timeout_policy_at_creation,
                "outcome": escalation.outcome,
                "proposedAction": escalation.proposed_action,
                "proposedActionAr": escalation.proposed_action_ar,
            }
            for escalation in case.escalations.order_by("-raised_at")
        ],
        "whois": whois_out(finding),
        "visual": visual_out(finding),
        "findings": [
            {
                "id": str(f.pk),
                "severity": f.severity,
                "score": f.score,
                "hostingState": f.hosting_state,
                "firstSeenAt": f.first_seen_at,
                "lastSeenAt": f.last_seen_at,
                "source": f.source,
                "platform": f.platform,
                "accountId": f.account_id or None,
                "agentEnrichmentMissing": f.agent_enrichment_missing,
            }
            for f in case.findings.order_by("-last_seen_at")
        ],
    }


def portal_case_detail_out(case: Case) -> dict[str, Any]:
    """The client's view of a case (FR-POR-07).

    Three things are removed, in one place so it cannot be forgotten:

    * internal comments — only ``client_visible`` ones remain;
    * agent runs entirely — a client has no use for prompt templates, token
      counts or a model's rejected proposals, and the raw output may quote
      collected content;
    * the takedown body and manifest — see :func:`takedown_out`.
    """
    detail = case_detail_out(case)

    detail["comments"] = [
        comment
        for comment in detail["comments"]
        if comment["visibility"] == CaseComment.Visibility.CLIENT_VISIBLE
    ]
    detail["agentRuns"] = []

    takedown = case.takedowns.order_by("-drafted_at").select_related(
        "playbook", "drafted_by", "approved_by"
    ).first()
    detail["takedown"] = takedown_out(takedown, redact_body=True) if takedown else None
    detail["takedowns"] = [
        takedown_out(t, redact_body=True)
        for t in case.takedowns.select_related(
            "playbook", "drafted_by", "approved_by"
        ).order_by("-drafted_at")
    ]

    # The evidence list stays — a client is entitled to see what was captured
    # on their behalf — but the inline payloads do not, because a DOM capture
    # is attacker-controlled content and the portal is the surface least able
    # to render it safely.
    detail["evidence"] = [
        {**item, "payload": None}
        for item in detail["evidence"]
    ]

    # A client never moves a case through the workflow — their one write is
    # confirming remediation (FR-POR-08). Sending the operator state machine
    # to the portal would describe decisions they cannot make.
    detail["stateOptions"] = []

    return detail
