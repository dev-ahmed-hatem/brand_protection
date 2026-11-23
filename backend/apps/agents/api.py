"""Agent endpoints: invocation, review and quality metrics.

Every endpoint here produces or reviews a *proposal*. None of them takes an
action on a case — FR-AI makes agents reasoning-only, and the application
performs every action, so there is deliberately no endpoint that applies an
agent's output automatically.
"""

from __future__ import annotations

from typing import Any

from django.http import HttpRequest

from apps.accounts.permissions import require
from apps.common.auth import operator_scope, session_auth
from apps.common.context import tenant_context
from apps.common.errors import NotFound
from apps.common.schemas import CamelRouter, CamelSchema

from . import services
from .models import AgentInvocation

agents_router = CamelRouter(auth=session_auth)


class ReviewIn(CamelSchema):
    decision: str  # accepted | rejected
    note: str = ""


class RunIn(CamelSchema):
    case_id: str


@agents_router.get("/invocations", response=dict)
def list_invocations(  # type: ignore[no-untyped-def]
    request: HttpRequest,
    tenant: str | None = None,
    kind: str | None = None,
    decision: str | None = None,
    limit: int = 100,
):
    require("agent_output.review")

    from apps.cases.serializers import agent_run_out

    with operator_scope(request, tenant, reason="agent invocation review"):
        qs = AgentInvocation.objects.select_related(
            "case", "reviewed_by"
        ).prefetch_related("claims")
        if tenant:
            qs = qs.filter(tenant_id=tenant)
        if kind:
            qs = qs.filter(agent_kind=kind)
        if decision:
            qs = qs.filter(reviewer_decision=decision)

        total = qs.count()
        rows = qs.order_by("-ran_at")[:limit]

        return {
            "total": total,
            "items": [
                {
                    **agent_run_out(invocation),
                    "caseId": str(invocation.case_id) if invocation.case_id else None,
                    "caseRef": invocation.case.ref if invocation.case else None,
                    "tenantId": str(invocation.tenant_id),
                }
                for invocation in rows
            ],
        }


@agents_router.get("/invocations/{invocation_id}", response=dict)
def get_invocation(request: HttpRequest, invocation_id: str):  # type: ignore[no-untyped-def]
    """The full audit record of one invocation, raw output included.

    FR-AI-06 requires the raw output to be retained, and a disagreement about
    what a model actually said is not settleable without it.
    """
    require("agent_output.review")

    with operator_scope(request, reason="agent invocation detail"):
        invocation = AgentInvocation.objects.filter(pk=invocation_id).first()
        if invocation is None:
            raise NotFound(f"No agent invocation {invocation_id}")

    with tenant_context(str(invocation.tenant_id)):
        import json

        return json.loads(services.dump_invocation(invocation))


@agents_router.post("/invocations/{invocation_id}/review", response=dict)
def review(request: HttpRequest, invocation_id: str, payload: ReviewIn):  # type: ignore[no-untyped-def]
    """FR-AI-12 — accept or reject agent output.

    A rejection feeds the evaluation set, which is why the note matters:
    "rejected" alone tells the golden-dataset maintainer nothing about what
    was wrong.
    """
    with operator_scope(request, reason="agent output review"):
        invocation = AgentInvocation.objects.filter(pk=invocation_id).first()
        if invocation is None:
            raise NotFound(f"No agent invocation {invocation_id}")

    with tenant_context(str(invocation.tenant_id)):
        from apps.cases.serializers import agent_run_out

        updated = services.review(
            invocation_id, decision=payload.decision, note=payload.note
        )
        return agent_run_out(updated)


@agents_router.post("/triage", response=dict)
def run_triage(request: HttpRequest, payload: RunIn):  # type: ignore[no-untyped-def]
    """FR-AI-01 — triage one finding on demand."""
    require("agent_output.review")

    from apps.cases.services import get_case

    with operator_scope(request, reason="manual triage"):
        case = get_case(payload.case_id)

    with tenant_context(str(case.tenant_id)):
        from apps.cases.serializers import agent_run_out

        result = services.run_triage(case=get_case(payload.case_id))
        return {
            "valid": result.valid,
            "unavailable": result.unavailable,
            "run": agent_run_out(result.invocation),
        }


@agents_router.post("/investigate", response=dict)
def run_investigation(request: HttpRequest, payload: RunIn):  # type: ignore[no-untyped-def]
    """FR-AI-02 — investigate one case on demand."""
    require("agent_output.review")

    from apps.cases.services import get_case

    with operator_scope(request, reason="manual investigation"):
        case = get_case(payload.case_id)

    with tenant_context(str(case.tenant_id)):
        from apps.cases.serializers import agent_run_out

        result = services.run_investigation(case=get_case(payload.case_id))
        return {
            "valid": result.valid,
            "unavailable": result.unavailable,
            "run": agent_run_out(result.invocation),
        }


@agents_router.get("/metrics", response=dict)
def metrics(request: HttpRequest, tenant: str | None = None, days: int = 30):  # type: ignore[no-untyped-def]
    """FR-AI-11 / AC-M4-05 — agent quality and spend.

    Measured from recorded review decisions and stored claims, so the numbers
    reflect what analysts actually did rather than a separate evaluation run.
    """
    require("operations.view")

    with operator_scope(request, tenant, reason="agent quality metrics") as scoped:
        return {
            **services.quality_metrics(tenant_id=scoped, days=days),
            **services.coverage_gap(tenant_id=scoped),
        }


@agents_router.get("/prompts", response=list[dict])
def list_prompts(request: HttpRequest):  # type: ignore[no-untyped-def]
    """The prompt catalogue, versioned.

    Shown because FR-AI-11 requires quality to be measured before any prompt
    change is released, which only means something if the operator can see
    which version is live.
    """
    require("operations.view")

    from .models import PromptTemplate

    return [
        {
            "id": str(template.pk),
            "templateId": template.template_id,
            "version": template.version,
            "agentKind": template.agent_kind,
            "isActive": template.is_active,
            "maxTokens": template.max_tokens,
            "temperature": template.temperature,
            "systemPrompt": template.system_prompt,
            "outputSchema": template.output_schema,
            "createdAt": template.created_at,
            "notes": template.notes,
        }
        for template in PromptTemplate.objects.all()
    ]


@agents_router.get("/spend", response=list[dict])
def spend(request: HttpRequest):  # type: ignore[no-untyped-def]
    """Monthly LLM spend per tenant and platform-wide (Architecture §7.5).

    Reaching a cap pauses agent enrichment and nothing else; detection,
    scoring and reporting are unaffected (FR-AI-10). The screen shows both
    numbers so that distinction is visible.
    """
    require("operations.view")

    from .models import AgentSpend

    return [
        {
            "scope": (row.tenant.short_name if row.tenant else "platform"),
            "tenantId": str(row.tenant_id) if row.tenant_id else None,
            "period": row.period,
            "spentUsd": float(row.spent_usd),
            "capUsd": float(row.cap_usd) if row.cap_usd is not None else None,
            "invocations": row.invocations,
            "paused": row.paused,
            "pausedAt": row.paused_at,
        }
        for row in AgentSpend.objects.select_related("tenant").order_by(
            "-period", "scope_key"
        )
    ]


@agents_router.get("/unsupported-claims", response=dict)
def unsupported_claims(request: HttpRequest, tenant: str | None = None, limit: int = 50):  # type: ignore[no-untyped-def]
    """Factual claims citing no evidence — the FR-AI-11 numerator.

    A query rather than a computed figure, so a reviewer can read the actual
    claims and judge whether the metric is measuring what they think.
    """
    require("agent_output.review")

    from .models import AgentClaim

    with operator_scope(request, tenant, reason="unsupported claim review"):
        qs = AgentClaim.objects.filter(kind=AgentClaim.Kind.FACT).select_related(
            "invocation", "invocation__case"
        )
        if tenant:
            qs = qs.filter(tenant_id=tenant)

        rows: list[dict[str, Any]] = []
        for claim in qs.order_by("-invocation__ran_at")[: limit * 4]:
            if not claim.unsupported:
                continue
            rows.append(
                {
                    "id": str(claim.pk),
                    "text": claim.text,
                    "textAr": claim.text_ar,
                    "agentKind": claim.invocation.agent_kind,
                    "invocationId": str(claim.invocation_id),
                    "caseRef": (
                        claim.invocation.case.ref if claim.invocation.case else None
                    ),
                    "ranAt": claim.invocation.ran_at,
                }
            )
            if len(rows) >= limit:
                break

        return {"total": len(rows), "items": rows}
