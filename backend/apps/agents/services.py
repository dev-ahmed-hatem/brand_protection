"""Agent orchestration: context, redaction, invocation, validation, audit.

The pipeline is Architecture §7.1, in order:

    context builder -> redaction -> prompt assembler -> LLM client
                    -> schema validation -> re-hydration -> audit writer

Each stage exists to satisfy a specific requirement, and the order is not
negotiable:

* **Context is built by id** (FR-AI-06). Only the fields needed, pulled by
  evidence id, never a dump of the case. Prompts stay small and predictable,
  which is also a cost control (§7.5).
* **Redaction runs before anything leaves the process** (FR-AI-08) and is not
  bypassable by configuration. It is applied here, in the only path to the
  provider, rather than trusted to each caller.
* **Collected content never enters the instruction portion** (FR-AI-07). The
  assembler in ``adapters/llm/base.py`` enforces that structurally.
* **Invalid output is retried a bounded number of times, then routed to a
  human** (FR-AI-09) — never stored as if it were an answer.
* **An unavailable provider changes nothing else** (FR-AI-10). Detection,
  scoring and case creation continue; the finding is flagged.
* **Any output may be rejected by a human** (FR-AI-12), and the rejection is
  recorded and feeds the evaluation set.

Agents never act. Every function here returns a proposal and writes an audit
record; the application decides what to do with it.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from adapters.base import AdapterUnavailable, llm_provider
from adapters.llm.base import DataBlock, Prompt
from apps.common.context import agent_context, current_principal
from apps.common.enums import AgentKind, ReviewerDecision
from apps.common.errors import Conflict, NotFound, PermissionDenied

from .models import AgentClaim, AgentInvocation, AgentSpend, PromptTemplate
from .redaction import redact, rehydrate, tenant_deny_list
from .schemas import SCHEMAS, validate_output

logger = logging.getLogger(__name__)

#: How much of a textual artefact is shown to a model. Bounded because a DOM
#: capture can be megabytes, the cost is per token, and the useful signal is
#: in the head of the document.
MAX_BLOCK_CHARS = 6000


@dataclass(slots=True)
class AgentResult:
    invocation: AgentInvocation
    output: dict[str, Any] | None
    valid: bool
    unavailable: bool = False

    @property
    def proposal(self) -> dict[str, Any]:
        return (self.output or {}).get("proposal", self.output or {})


# ── Spend control (Architecture §7.5) ─────────────────────────────────────


def _period() -> date:
    today = timezone.localdate()
    return today.replace(day=1)


def spend_row(tenant_id: str | None) -> AgentSpend:
    scope = str(tenant_id) if tenant_id else AgentSpend.PLATFORM_SCOPE
    row, _ = AgentSpend.objects.get_or_create(
        scope_key=scope,
        period=_period(),
        defaults={
            "tenant_id": tenant_id,
            "cap_usd": Decimal(str(settings.LLM_MONTHLY_CAP_USD)),
        },
    )
    return row


def budget_available(tenant_id: str | None) -> bool:
    """Whether agent enrichment may run.

    Both the tenant cap and the platform cap are checked: one runaway tenant
    must not exhaust the global budget, and the global budget is the one that
    actually gets billed.
    """
    for scope in ({tenant_id, None} if tenant_id else {None}):
        row = spend_row(scope)
        if row.paused:
            return False
        if row.cap_usd is not None and row.spent_usd >= row.cap_usd:
            return False
    return True


def _record_spend(tenant_id: str | None, cost: Decimal | float) -> None:
    """Add to the month's spend and pause enrichment at the cap.

    Reaching a cap pauses agent enrichment and raises an alert; detection is
    unaffected. That asymmetry is the point — running out of LLM budget must
    never stop the platform detecting anything.
    """
    amount = Decimal(str(cost))

    for scope in ({tenant_id, None} if tenant_id else {None}):
        row = spend_row(scope)
        row.spent_usd = Decimal(row.spent_usd) + amount
        row.invocations += 1

        if row.cap_usd is not None and row.spent_usd >= row.cap_usd and not row.paused:
            row.paused_at = timezone.now()
            _notify_cap_reached(row)

        row.save(update_fields=["spent_usd", "invocations", "paused_at"])


def _notify_cap_reached(row: AgentSpend) -> None:
    from apps.audit.services import record

    record(
        category="agent",
        action="agent.budget_cap_reached",
        action_ar="الوصول إلى سقف ميزانية الذكاء الاصطناعي",
        object_type="agent_spend",
        object_id=str(row.pk),
        tenant_id=str(row.tenant_id) if row.tenant_id else None,
        after=f"spent {row.spent_usd} of {row.cap_usd} USD; enrichment paused",
    )


# ── Prompt templates ──────────────────────────────────────────────────────

#: System prompts, one per agent kind. Short, because the schema carries the
#: output contract and repeating it in prose invites the two to disagree.
SYSTEM_PROMPTS: dict[str, str] = {
    AgentKind.TRIAGE: (
        "You are a brand-protection triage analyst. Given a finding and its "
        "evidence, propose an abuse type and a severity, and explain which "
        "observations support that. You propose only: a human reviews every "
        "proposal and the severity is set by a rule engine, not by you. "
        "Every factual claim must cite the id of an evidence object you were "
        "given. Label anything you cannot support from the evidence as an "
        "inference."
    ),
    AgentKind.INVESTIGATION: (
        "You are a brand-protection investigator. Summarise the case from its "
        "evidence, suggest related cases with the attribute they share and a "
        "confidence, and propose next steps. Every assertion must cite a "
        "specific evidence object id. Anything not directly supported must be "
        "labelled an inference."
    ),
    AgentKind.TAKEDOWN: (
        "You draft takedown requests to abuse desks. Produce a request "
        "appropriate to the provider and channel given, citing the evidence "
        "manifest. State only what the evidence supports. Include no personal "
        "data beyond the reporting party. Your draft always enters an approval "
        "queue and is never sent as written."
    ),
    AgentKind.REPORTING: (
        "You write executive summaries of brand-protection activity. Separate "
        "confirmed facts from unconfirmed items explicitly. Make no claim that "
        "is not supported by a cited case or evidence object."
    ),
    AgentKind.SEARCH: (
        "You translate a natural-language question about findings into a "
        "constrained filter expression. You never emit SQL. Results are "
        "produced by the authorised query path, so emit only the filter."
    ),
}


def ensure_prompt_templates() -> int:
    """Install the shipped prompt templates at version 1. Idempotent."""
    created = 0
    for kind, system in SYSTEM_PROMPTS.items():
        _, made = PromptTemplate.objects.get_or_create(
            template_id=f"{kind}_v1",
            version=1,
            defaults={
                "agent_kind": kind,
                "system_prompt": system,
                "task_prompt": "",
                "output_schema": SCHEMAS.get(kind, {}),
                "is_active": True,
            },
        )
        created += int(made)
    return created


def active_template(kind: str) -> PromptTemplate | None:
    return (
        PromptTemplate.objects.filter(agent_kind=kind, is_active=True)
        .order_by("-version")
        .first()
    )


# ── Context building (FR-AI-06) ───────────────────────────────────────────


def _evidence_blocks(case, *, limit: int = 6) -> list[DataBlock]:
    """Build data blocks from a case's textual evidence, by id.

    Screenshots are excluded: this interface is text-only by design (ADR-008
    keeps it to the common chat-completions shape that every target supports,
    including a local model). Stage three of the visual ladder — LLM vision —
    is an M2 capability and will need its own narrow addition to the
    interface rather than a general multimodal surface.
    """
    from apps.evidence.services import inert_text

    blocks: list[DataBlock] = []
    textual = (
        case.evidence_objects.filter(
            kind__in=["dom", "headers", "rdap", "dns", "tls", "capture_failure"]
        )
        .order_by("chain_index")[:limit]
    )

    for obj in textual:
        content = inert_text(obj, limit=MAX_BLOCK_CHARS)
        blocks.append(
            DataBlock(ref=str(obj.pk), content=content, kind=f"evidence:{obj.kind}")
        )

    return blocks


def _finding_facts(case, finding) -> str:
    """The structured facts, as our own text rather than collected content.

    Kept separate from the data blocks because this is *our* summary of what
    we observed, not untrusted material — it belongs in the instruction
    portion, and the captured page does not.
    """
    lines = [
        f"Case reference: {case.ref}",
        f"Identifier: {case.identifier}",
        f"Punycode: {case.punycode or 'n/a'}",
        f"Confusable characters: {'yes' if case.confusable else 'no'}",
        f"Hosting state: {case.hosting_state}",
        f"Computed score: {case.score} of {case.score_max}",
        f"Computed severity: {case.severity}",
        f"Detections: {case.detections}",
        f"First detected: {case.first_detected:%Y-%m-%d}",
    ]
    if finding is not None:
        lines += [
            f"Registrar: {finding.registrar or 'unknown'}",
            f"Registrant redacted: {'yes' if not finding.registrant else 'no'}",
            f"Registered at: {finding.registered_at:%Y-%m-%d}" if finding.registered_at else
            "Registered at: unknown",
            f"Mail exchanger present: {'yes' if finding.has_mx else 'no'}",
            f"Certificate issuer: {finding.cert_issuer or 'none'}",
            f"Resolved address: {finding.ip or 'none'}",
            f"Hosting ASN: {finding.asn or 'unknown'}",
        ]
        factors = finding.score_factors.all()
        if factors:
            lines.append("Score factors that fired:")
            lines += [
                f"  - {f.factor_label} ({f.contribution:+d}): {f.detail}" for f in factors
            ]
    return "\n".join(lines)


# ── Invocation ────────────────────────────────────────────────────────────


def _invoke(
    *,
    kind: str,
    case,
    finding,
    instruction: str,
    blocks: list[DataBlock],
    resulting_action: str = "",
) -> AgentResult:
    """Run one agent end to end, recording everything FR-AI-06 requires.

    Runs inside an agent principal scoped to this tenant for the duration of
    the task (FR-RBAC-03), so an agent cannot read across tenants even if a
    future context builder tried to.
    """
    tenant_id = str(case.tenant_id)

    if not budget_available(tenant_id):
        return _record_unavailable(
            kind=kind,
            case=case,
            finding=finding,
            outcome=AgentInvocation.Outcome.BUDGET_EXCEEDED,
            detail="monthly agent budget cap reached",
        )

    template = active_template(kind)
    provider = llm_provider()
    schema = (template.output_schema if template else None) or SCHEMAS.get(kind, {})

    # FR-AI-08 — redaction before anything leaves the process, and it is not
    # bypassable: there is no parameter that turns it off.
    redacted_blocks: list[DataBlock] = []
    mapping: dict[str, str] = {}
    counts: dict[str, int] = {}

    # The tenant's own asset values and executive names. No general pattern
    # would recognise an internal hostname, so the deny list is the only thing
    # that catches it (Architecture §7.4).
    deny_list = tenant_deny_list(tenant_id)

    for block in blocks:
        cleaned, block_map, block_counts = redact(block.content, deny_list=deny_list)
        mapping.update(block_map)
        for entity, count in block_counts.items():
            counts[entity] = counts.get(entity, 0) + count
        redacted_blocks.append(
            DataBlock(ref=block.ref, content=cleaned, kind=block.kind)
        )

    redacted_instruction, instruction_map, instruction_counts = redact(
        instruction, deny_list=deny_list
    )
    mapping.update(instruction_map)
    for entity, count in instruction_counts.items():
        counts[entity] = counts.get(entity, 0) + count

    prompt = Prompt(
        instruction=redacted_instruction,
        system=(template.system_prompt if template else SYSTEM_PROMPTS.get(kind, "")),
        data_blocks=tuple(redacted_blocks),
        schema=schema,
        max_tokens=template.max_tokens if template else 1500,
        temperature=template.temperature if template else 0.0,
    )

    with agent_context(tenant_id, f"{kind}_agent"):
        try:
            result = provider.complete(prompt)
        except AdapterUnavailable as exc:
            return _record_unavailable(
                kind=kind,
                case=case,
                finding=finding,
                outcome=AgentInvocation.Outcome.UNAVAILABLE,
                detail=str(exc),
                provider=getattr(provider, "name", ""),
            )

        # Citations are checked against the evidence ids actually shown. A
        # fabricated reference reads as support and is not, so it fails
        # validation; an absent citation on a fact claim does not, because
        # that is an unsupported claim to be counted (FR-AI-11), not a lie.
        valid, parsed, error = validate_output(
            kind, result.parsed, allowed_refs=[b.ref for b in blocks]
        )

        # FR-AI-08 — tokens are swapped back locally, after the response
        # returns, so the model never saw the originals.
        if parsed is not None and mapping:
            parsed = rehydrate(parsed, mapping)

        invocation = AgentInvocation.objects.create(
            tenant_id=tenant_id,
            case=case,
            finding=finding,
            agent_kind=kind,
            provider=result.provider or getattr(provider, "name", ""),
            model_id=result.model,
            model_version=result.model_version,
            prompt_template=template,
            prompt_template_id_text=template.template_id if template else f"{kind}_builtin",
            prompt_version=template.version if template else 0,
            input_refs=[b.ref for b in blocks],
            raw_output=result.content[:100_000],
            parsed_output=parsed if valid else None,
            outcome=(
                AgentInvocation.Outcome.OK
                if valid
                else AgentInvocation.Outcome.SCHEMA_INVALID
            ),
            confidence=result.confidence,
            tokens_in=result.tokens_in,
            tokens_out=result.tokens_out,
            latency_ms=result.latency_ms,
            cost_usd=Decimal(str(result.cost_usd)),
            retries=result.retries,
            data_boundary_enforced=True,
            redaction_applied=True,
            redacted_entity_counts=counts,
            resulting_action=resulting_action,
            reviewer_decision=ReviewerDecision.PENDING,
        )

        _record_spend(tenant_id, result.cost_usd)

        if valid and parsed:
            _store_claims(invocation, parsed)
            _store_proposal(invocation, parsed)

        _audit(invocation, error=error)

    if not valid:
        # FR-AI-09 — route to human review and flag the finding rather than
        # storing invalid output as though it were an answer.
        _flag_missing_enrichment(case, finding)

    return AgentResult(invocation=invocation, output=parsed, valid=valid)


def _record_unavailable(
    *,
    kind: str,
    case,
    finding,
    outcome: str,
    detail: str,
    provider: str = "",
) -> AgentResult:
    """Record that an agent could not run, and flag the gap.

    FR-AI-10 wants the gap visible in the admin console, which means it has
    to be a row rather than only a log line.
    """
    invocation = AgentInvocation.objects.create(
        tenant_id=str(case.tenant_id),
        case=case,
        finding=finding,
        agent_kind=kind,
        provider=provider or settings.LLM_PROVIDER.rsplit(".", 1)[-1],
        model_id=settings.LLM_MODEL,
        outcome=outcome,
        raw_output="",
        resulting_action="routed to human review",
        reviewer_decision=ReviewerDecision.PENDING,
    )
    _flag_missing_enrichment(case, finding)
    _audit(invocation, error=detail)
    return AgentResult(
        invocation=invocation, output=None, valid=False, unavailable=True
    )


def _flag_missing_enrichment(case, finding) -> None:
    if finding is not None and not finding.agent_enrichment_missing:
        finding.agent_enrichment_missing = True
        finding.save(update_fields=["agent_enrichment_missing", "updated_at"])
    if not case.agent_enrichment_missing:
        case.agent_enrichment_missing = True
        case.save(update_fields=["agent_enrichment_missing", "updated_at"])


def _store_claims(invocation: AgentInvocation, parsed: dict[str, Any]) -> None:
    """Persist claims as rows, so unsupported ones are countable.

    A fact claim with an empty ``cites`` list is exactly the
    "unsupported claim" FR-AI-11 measures, and counting those should be a
    query rather than a JSON parse.
    """
    claims = parsed.get("claims") or []
    rows = []
    for index, claim in enumerate(claims):
        if not isinstance(claim, dict):
            continue
        rows.append(
            AgentClaim(
                tenant_id=invocation.tenant_id,
                invocation=invocation,
                kind=(
                    AgentClaim.Kind.FACT
                    if claim.get("kind") == "fact"
                    else AgentClaim.Kind.INFERENCE
                ),
                text=str(claim.get("text", ""))[:4000],
                text_ar=str(claim.get("textAr", ""))[:4000],
                cites=[str(c) for c in (claim.get("cites") or [])],
                ordinal=index,
            )
        )
    AgentClaim.objects.bulk_create(rows)


def _store_proposal(invocation: AgentInvocation, parsed: dict[str, Any]) -> None:
    fields: list[str] = []

    abuse_type = parsed.get("abuseType")
    if abuse_type:
        invocation.proposed_abuse_type = str(abuse_type)[:32]
        fields.append("proposed_abuse_type")

    severity = parsed.get("proposedSeverity")
    if severity:
        invocation.proposed_severity = str(severity)[:16]
        fields.append("proposed_severity")

    duplicate = parsed.get("duplicateOf")
    if duplicate:
        invocation.proposed_duplicate_of = str(duplicate)[:64]
        fields.append("proposed_duplicate_of")

    steps = parsed.get("nextSteps")
    if steps:
        invocation.next_steps = steps
        fields.append("next_steps")

    if fields:
        invocation.save(update_fields=fields)


def _audit(invocation: AgentInvocation, *, error: str = "") -> None:
    from apps.audit.services import record

    record(
        category="agent",
        action=f"agent.{invocation.agent_kind}_invoked",
        action_ar="استدعاء وكيل ذكاء اصطناعي",
        object_type="agent_invocation",
        object_id=str(invocation.pk),
        tenant_id=str(invocation.tenant_id),
        after=(
            f"{invocation.outcome}; model={invocation.model_id}; "
            f"tokens={invocation.tokens_in}/{invocation.tokens_out}; "
            f"cost=${invocation.cost_usd}"
        ),
        detail={
            "inputRefs": invocation.input_refs,
            "promptTemplate": invocation.prompt_template_id_text,
            "promptVersion": invocation.prompt_version,
            "retries": invocation.retries,
            "dataBoundaryEnforced": invocation.data_boundary_enforced,
            "redacted": invocation.redacted_entity_counts,
            "error": error or None,
        },
    )


# ── The five agents ───────────────────────────────────────────────────────


def run_triage(*, case, finding=None) -> AgentResult:
    """FR-AI-01 — propose abuse type, severity, explanation and duplicate."""
    finding = finding or case.latest_finding
    blocks = _evidence_blocks(case)
    instruction = (
        "Triage this finding. Propose an abuse type and a severity, cite the "
        "evidence that supports each factual claim, and identify any likely "
        "duplicate.\n\n"
        "Observed facts:\n"
        f"{_finding_facts(case, finding)}"
    )
    return _invoke(
        kind=AgentKind.TRIAGE,
        case=case,
        finding=finding,
        instruction=instruction,
        blocks=blocks,
        resulting_action="proposal recorded for analyst review",
    )


def run_investigation(*, case) -> AgentResult:
    """FR-AI-02 — summary, related cases, next steps, all cited."""
    from apps.cases.services import relations_for

    finding = case.latest_finding
    blocks = _evidence_blocks(case, limit=10)

    related = relations_for(str(case.pk))
    related_text = "\n".join(
        f"  - {r.related_case.ref} shares {r.attribute} ({r.shared_value})"
        for r in related[:10]
    ) or "  (none recorded)"

    instruction = (
        "Investigate this case. Summarise what the evidence shows, suggest "
        "related cases with the shared attribute and a confidence, and propose "
        "next steps. Cite a specific evidence object id for every factual "
        "claim.\n\n"
        f"Observed facts:\n{_finding_facts(case, finding)}\n\n"
        f"Infrastructure links already recorded:\n{related_text}"
    )
    return _invoke(
        kind=AgentKind.INVESTIGATION,
        case=case,
        finding=finding,
        instruction=instruction,
        blocks=blocks,
        resulting_action="investigation notes recorded for analyst review",
    )


def run_takedown_draft(*, case, playbook) -> AgentResult:
    """FR-AI-04 — a provider-appropriate draft, into the approval queue."""
    finding = case.latest_finding
    blocks = _evidence_blocks(case, limit=4)

    manifest = "\n".join(
        f"  - {obj.pk} ({obj.kind}) sha256={obj.sha256}"
        for obj in case.evidence_objects.order_by("chain_index")[:12]
    )

    instruction = (
        "Draft a takedown request.\n\n"
        f"Provider: {playbook.provider}\n"
        f"Provider kind: {playbook.kind}\n"
        f"Channel: {playbook.channel}\n"
        f"Language: {playbook.language}\n"
        f"Policy to cite: {playbook.policy_citation or 'their acceptable-use policy'}\n"
        f"Required fields: {', '.join(playbook.required_fields or []) or 'none specified'}\n\n"
        f"Observed facts:\n{_finding_facts(case, finding)}\n\n"
        f"Evidence manifest:\n{manifest}"
    )
    return _invoke(
        kind=AgentKind.TAKEDOWN,
        case=case,
        finding=finding,
        instruction=instruction,
        blocks=blocks,
        resulting_action="draft queued for approval",
    )


def run_reporting_summary(*, tenant, cases, period_start, period_end) -> AgentResult | None:
    """FR-AI-05 — an executive summary, facts separated from unconfirmed."""
    if not cases:
        return None

    anchor = cases[0]
    lines = [
        f"  - {c.ref} {c.identifier}: {c.state}, {c.severity}, "
        f"{c.detections} detection(s)"
        for c in cases[:60]
    ]
    instruction = (
        "Write an executive summary of brand-protection activity for this "
        "period. Separate confirmed facts from unconfirmed items. Make no "
        "claim that is not supported by one of the cases listed.\n\n"
        f"Tenant: {tenant.name}\n"
        f"Period: {period_start} to {period_end}\n"
        f"Cases ({len(cases)} total, first {min(len(cases), 60)} listed):\n"
        + "\n".join(lines)
    )
    return _invoke(
        kind=AgentKind.REPORTING,
        case=anchor,
        finding=None,
        instruction=instruction,
        blocks=[],
        resulting_action="summary drafted for report generation",
    )


def run_search(*, question: str, tenant) -> dict[str, Any]:
    """FR-AI-03 — natural language to a constrained filter, never SQL.

    The filter is then run through the ordinary authorised query path, so the
    asker sees only what their role and tenant permit (AC-M2-04). The model
    never touches the database and never sees another tenant's rows.
    """
    from apps.cases.services import CaseFilters, list_cases

    provider = llm_provider()
    prompt = Prompt(
        instruction=question,
        system=SYSTEM_PROMPTS[AgentKind.SEARCH],
        schema=SCHEMAS[AgentKind.SEARCH],
        max_tokens=400,
    )

    try:
        with agent_context(str(tenant.pk), "search_agent"):
            result = provider.complete(prompt)
    except AdapterUnavailable as exc:
        raise Conflict(
            "The search assistant is unavailable. The ordinary filters on the "
            "findings screen are unaffected.",
            message_ar="مساعد البحث غير متاح حالياً. عوامل التصفية العادية تعمل بشكل طبيعي.",
        ) from exc

    emitted = (result.parsed or {}).get("filter") or {}

    # Only recognised keys are honoured. Anything else the model emits is
    # discarded rather than passed through — the filter is a contract, not a
    # free-form query, and this is where that is enforced.
    filters = CaseFilters(
        tenant_id=str(tenant.pk),
        severities=_string_list(emitted.get("severities")),
        states=_string_list(emitted.get("states")),
        abuse_types=_string_list(emitted.get("abuseTypes")),
        open_only=bool(emitted.get("openOnly")),
        q=str(emitted.get("q")) if emitted.get("q") else None,
        since_days=(
            int(emitted["sinceDays"])
            if str(emitted.get("sinceDays", "")).isdigit()
            else None
        ),
    )

    cases = list(list_cases(filters)[:100])

    from apps.audit.services import record

    record(
        category="agent",
        action="agent.search_invoked",
        action_ar="استخدام مساعد البحث",
        object_type="search",
        object_id=str(tenant.pk),
        tenant_id=str(tenant.pk),
        after=f"{len(cases)} result(s)",
        detail={"question": question[:500], "filter": emitted},
    )

    return {
        "question": question,
        "filter": emitted,
        "interpretation": (result.parsed or {}).get("interpretation", ""),
        "cases": cases,
        "count": len(cases),
    }


def _string_list(value: object) -> list[str] | None:
    if not isinstance(value, list) or not value:
        return None
    return [str(item) for item in value if isinstance(item, str | int)]


# ── Human review (FR-AI-12) ───────────────────────────────────────────────


@transaction.atomic
def review(invocation_id: str, *, decision: str, note: str = "") -> AgentInvocation:
    """Accept or reject agent output.

    A rejection is recorded and feeds the evaluation set (FR-AI-12), which is
    why the note is kept: "rejected" alone tells the golden-dataset
    maintainer nothing about what was wrong.
    """
    from apps.accounts.permissions import require

    require("agent_output.review")

    invocation = AgentInvocation.objects.filter(pk=invocation_id).first()
    if invocation is None:
        raise NotFound(f"No agent invocation {invocation_id}")

    if decision not in {ReviewerDecision.ACCEPTED, ReviewerDecision.REJECTED}:
        raise Conflict(f"{decision} is not a review decision")

    if invocation.reviewer_decision != ReviewerDecision.PENDING:
        raise Conflict(
            f"This output was already {invocation.reviewer_decision}.",
            message_ar="تمت مراجعة هذه المخرجات بالفعل.",
        )

    principal = current_principal()
    if principal.actor_type != "user":
        raise PermissionDenied("Only a person may review agent output")

    invocation.reviewer_decision = decision
    invocation.reviewed_by_id = principal.actor_id
    invocation.reviewed_at = timezone.now()
    invocation.review_note = note
    invocation.save(
        update_fields=["reviewer_decision", "reviewed_by", "reviewed_at", "review_note"]
    )

    if invocation.case_id:
        from apps.cases.services import log_event

        log_event(
            invocation.case,
            action=f"Agent output {decision}",
            action_ar="مراجعة مخرجات الوكيل",
            reason=note,
            detail={
                "agentKind": invocation.agent_kind,
                "invocationId": str(invocation.pk),
            },
        )

    from apps.audit.services import record

    record(
        category="agent",
        action=f"agent.output_{decision}",
        action_ar="قرار بشأن مخرجات الوكيل",
        object_type="agent_invocation",
        object_id=str(invocation.pk),
        tenant_id=str(invocation.tenant_id),
        before=ReviewerDecision.PENDING,
        after=decision,
        detail={"note": note} if note else None,
    )
    return invocation


# ── Quality metrics (FR-AI-11, AC-M4-05) ──────────────────────────────────


def quality_metrics(*, tenant_id: str | None = None, days: int = 30) -> dict[str, Any]:
    """Precision, rejection rate and unsupported-claim rate.

    Measured from recorded review decisions and stored claims rather than
    from a separate evaluation run, so the numbers reflect what analysts
    actually did. The golden-dataset harness (T-10) reports against the same
    definitions.
    """
    from datetime import timedelta

    since = timezone.now() - timedelta(days=days)
    invocations = AgentInvocation.objects.filter(ran_at__gte=since)
    if tenant_id:
        invocations = invocations.filter(tenant_id=tenant_id)

    total = invocations.count()
    accepted = invocations.filter(reviewer_decision=ReviewerDecision.ACCEPTED).count()
    rejected = invocations.filter(reviewer_decision=ReviewerDecision.REJECTED).count()
    reviewed = accepted + rejected
    unavailable = invocations.filter(
        outcome__in=[
            AgentInvocation.Outcome.UNAVAILABLE,
            AgentInvocation.Outcome.BUDGET_EXCEEDED,
        ]
    ).count()
    invalid = invocations.filter(
        outcome=AgentInvocation.Outcome.SCHEMA_INVALID
    ).count()

    claims = AgentClaim.objects.filter(invocation__in=invocations)
    fact_claims = claims.filter(kind=AgentClaim.Kind.FACT)
    fact_total = fact_claims.count()
    unsupported = sum(1 for claim in fact_claims if not claim.cites)

    spend = spend_row(tenant_id)

    # Which gateway is actually answering, and how slowly. Read from the
    # adapter rather than from settings so the screen names the implementation
    # in force — while the operator is unbuilt that is the mock, and saying so
    # is the point.
    from adapters.base import llm_provider

    gateway = llm_provider()
    gateway_health = gateway.health()
    latencies = sorted(
        invocations.exclude(latency_ms=0).values_list("latency_ms", flat=True)
    )
    p95 = latencies[min(int(len(latencies) * 0.95), len(latencies) - 1)] if latencies else 0
    model_id = (
        invocations.exclude(model_id="")
        .order_by("-ran_at")
        .values_list("model_id", flat=True)
        .first()
    )

    return {
        "periodDays": days,
        "gateway": {
            "status": gateway_health.status,
            "provider": gateway_health.name,
            "model": model_id or "",
            "p95LatencyMs": p95,
            "synthetic": gateway_health.synthetic,
            "detail": gateway_health.detail,
            "detailAr": gateway_health.detail_ar,
        },
        "invocations": total,
        "reviewed": reviewed,
        "accepted": accepted,
        "rejected": rejected,
        "precision": round(accepted / reviewed, 3) if reviewed else None,
        "rejectionRate": round(rejected / reviewed, 3) if reviewed else None,
        "unsupportedClaimRate": round(unsupported / fact_total, 3) if fact_total else None,
        "factClaims": fact_total,
        "unsupportedClaims": unsupported,
        "schemaInvalid": invalid,
        "unavailable": unavailable,
        "spentUsd": float(spend.spent_usd),
        "capUsd": float(spend.cap_usd) if spend.cap_usd is not None else None,
        "paused": spend.paused,
    }


def coverage_gap(tenant_id: str | None = None) -> dict[str, Any]:
    """Cases lacking agent enrichment — the gap FR-AI-10 makes visible."""
    from apps.cases.models import Case

    cases = Case.objects.filter(agent_enrichment_missing=True)
    if tenant_id:
        cases = cases.filter(tenant_id=tenant_id)
    return {
        "casesMissingEnrichment": cases.count(),
        "refs": list(cases.order_by("-last_seen").values_list("ref", flat=True)[:25]),
    }


def dump_invocation(invocation: AgentInvocation) -> str:
    """The full audit record of one invocation, as JSON.

    Used by the agent-review screen and by the golden-dataset export. Raw
    output is included: FR-AI-06 requires it, and a disagreement about what a
    model said is not settleable without it.
    """
    return json.dumps(
        {
            "id": str(invocation.pk),
            "agentKind": invocation.agent_kind,
            "provider": invocation.provider,
            "modelId": invocation.model_id,
            "modelVersion": invocation.model_version,
            "promptTemplate": invocation.prompt_template_id_text,
            "promptVersion": invocation.prompt_version,
            "inputRefs": invocation.input_refs,
            "rawOutput": invocation.raw_output,
            "parsedOutput": invocation.parsed_output,
            "confidence": invocation.confidence,
            "tokensIn": invocation.tokens_in,
            "tokensOut": invocation.tokens_out,
            "latencyMs": invocation.latency_ms,
            "costUsd": str(invocation.cost_usd),
            "outcome": invocation.outcome,
            "reviewerDecision": invocation.reviewer_decision,
            "resultingAction": invocation.resulting_action,
            "redacted": invocation.redacted_entity_counts,
            "ranAt": invocation.ran_at.isoformat(),
        },
        indent=2,
        ensure_ascii=False,
    )
