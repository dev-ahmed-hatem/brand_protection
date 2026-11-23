"""Agent invocations, prompt templates and the spend ledger.

Agents are reasoning-only (FR-AI). They consume data and emit validated
structured output; the application performs every action. Nothing in this
module writes a case state, submits anything or sends anything — which is why
``AgentInvocation`` records a *proposal* and a *reviewer decision* rather than
an outcome.

FR-AI-06 fixes what every invocation must record, and the column list below is
that requirement line by line: provider, model identifier and version, prompt
template id and version, input references as ids rather than copies, raw
output, parsed output, confidence, token usage, latency, cost, reviewer
decision and resulting action.

"Input references (ids, not copies)" is worth dwelling on. Storing the prompt
text would duplicate collected page content — which may contain personal data
— into a second table with a different retention path. Storing the evidence
ids means the audit record stays small, stays accurate, and crypto-shreds with
the tenant key along with everything else.
"""

from __future__ import annotations

from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.common.enums import (
    AbuseType,
    AgentKind,
    ReviewerDecision,
    Severity,
)
from apps.common.models import TenantScopedModel, TimestampedModel, UUIDModel


class PromptTemplate(UUIDModel, TimestampedModel):
    """A versioned prompt. Never edited in place.

    FR-AI-11 requires quality to be measured against a golden dataset before
    any prompt change is released, which only means something if the prompt a
    result came from can still be retrieved. So a change creates a new
    version row and the old one stays readable.
    """

    template_id = models.CharField(max_length=60)
    version = models.PositiveIntegerField(default=1)
    agent_kind = models.CharField(max_length=20, choices=AgentKind.choices)

    #: The instruction half only. Collected content is never concatenated
    #: into this; it is passed separately inside data delimiters (FR-AI-07).
    system_prompt = models.TextField()
    task_prompt = models.TextField()
    #: JSON Schema the output is validated against (FR-AI-09).
    output_schema = models.JSONField(default=dict)

    max_tokens = models.PositiveIntegerField(default=1500)
    temperature = models.FloatField(default=0.0)

    is_active = models.BooleanField(default=True)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["template_id", "-version"]
        constraints = [
            models.UniqueConstraint(
                fields=["template_id", "version"], name="uniq_prompt_template_version"
            )
        ]

    def __str__(self) -> str:
        return f"{self.template_id} v{self.version}"


class AgentInvocation(TenantScopedModel):
    """One agent run (FR-AI-06). The AI audit record."""

    class Outcome(models.TextChoices):
        OK = "ok", _("Valid output")
        #: Output failed schema validation after the bounded retries, so the
        #: finding was routed to human review (FR-AI-09).
        SCHEMA_INVALID = "schema_invalid", _("Invalid output")
        #: Provider unreachable. Detection, scoring and case creation continue
        #: unaffected (FR-AI-10).
        UNAVAILABLE = "unavailable", _("Provider unavailable")
        #: Spend cap reached. Enrichment pauses; detection does not.
        BUDGET_EXCEEDED = "budget_exceeded", _("Budget cap reached")

    case = models.ForeignKey(
        "cases.Case",
        on_delete=models.CASCADE,
        related_name="agent_invocations",
        null=True,
        blank=True,
    )
    finding = models.ForeignKey(
        "detection.Finding",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="agent_invocations",
    )

    agent_kind = models.CharField(max_length=20, choices=AgentKind.choices, db_index=True)
    provider = models.CharField(max_length=80)
    model_id = models.CharField(max_length=120)
    model_version = models.CharField(max_length=80, blank=True)
    prompt_template = models.ForeignKey(
        PromptTemplate, on_delete=models.SET_NULL, null=True, blank=True, related_name="invocations"
    )
    prompt_template_id_text = models.CharField(max_length=60, blank=True)
    prompt_version = models.PositiveIntegerField(default=0)

    #: Evidence object ids and finding ids the context was built from — ids,
    #: never copies (FR-AI-06).
    input_refs = models.JSONField(default=list, blank=True)

    raw_output = models.TextField(blank=True)
    parsed_output = models.JSONField(null=True, blank=True)
    outcome = models.CharField(max_length=20, choices=Outcome.choices, default=Outcome.OK)
    confidence = models.FloatField(null=True, blank=True)

    tokens_in = models.PositiveIntegerField(default=0)
    tokens_out = models.PositiveIntegerField(default=0)
    latency_ms = models.PositiveIntegerField(default=0)
    cost_usd = models.DecimalField(max_digits=10, decimal_places=6, default=0)

    retries = models.PositiveSmallIntegerField(default=0)
    #: Whether the untrusted-content delimiters were present and intact. Part
    #: of making a prompt-injection attempt observable in the audit record
    #: (AC-M2-08) rather than merely ineffective.
    data_boundary_enforced = models.BooleanField(default=True)
    redaction_applied = models.BooleanField(default=True)
    redacted_entity_counts = models.JSONField(default=dict, blank=True)

    ran_at = models.DateTimeField(default=timezone.now, db_index=True)

    # ── Human review (FR-AI-12) ───────────────────────────────────────────
    reviewer_decision = models.CharField(
        max_length=10, choices=ReviewerDecision.choices, default=ReviewerDecision.PENDING
    )
    reviewed_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.TextField(blank=True)
    #: What the application did as a consequence, if anything.
    resulting_action = models.CharField(max_length=120, blank=True)

    # ── Proposal (never applied without review) ───────────────────────────
    proposed_abuse_type = models.CharField(max_length=32, choices=AbuseType.choices, blank=True)
    proposed_severity = models.CharField(max_length=16, choices=Severity.choices, blank=True)
    proposed_duplicate_of = models.CharField(max_length=64, blank=True)
    next_steps = models.JSONField(default=list, blank=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ["-ran_at"]
        indexes = [
            models.Index(fields=["tenant", "-ran_at"]),
            models.Index(fields=["case", "-ran_at"]),
            models.Index(fields=["agent_kind", "reviewer_decision"]),
        ]

    def __str__(self) -> str:
        return f"{self.agent_kind} on {self.case_id} ({self.outcome})"

    @property
    def succeeded(self) -> bool:
        return self.outcome == self.Outcome.OK


class AgentClaim(TenantScopedModel):
    """One assertion from an agent, and what it cites.

    FR-AI-02 requires every assertion to cite a specific evidence object id,
    and inferences to be labelled as inferences. Claims are rows rather than a
    JSON blob so that "unsupported claim rate" (FR-AI-11, AC-M4-05) is a query
    — a fact claim with an empty ``cites`` list is exactly an unsupported
    claim, and counting them should not require parsing stored JSON.
    """

    class Kind(models.TextChoices):
        FACT = "fact", _("Observed fact")
        INFERENCE = "inference", _("Inference")

    invocation = models.ForeignKey(
        AgentInvocation, on_delete=models.CASCADE, related_name="claims"
    )
    kind = models.CharField(max_length=10, choices=Kind.choices)
    text = models.TextField()
    text_ar = models.TextField(blank=True)
    #: Evidence object ids. Empty on a fact claim is a quality defect.
    cites = models.JSONField(default=list, blank=True)
    ordinal = models.PositiveSmallIntegerField(default=0)

    class Meta(TenantScopedModel.Meta):
        ordering = ["ordinal"]

    def __str__(self) -> str:
        return f"[{self.kind}] {self.text[:60]}"

    @property
    def unsupported(self) -> bool:
        """A factual claim citing nothing. The metric FR-AI-11 tracks."""
        return self.kind == self.Kind.FACT and not self.cites


class AgentSpend(models.Model):
    """Monthly LLM spend per tenant, and the cap that pauses enrichment.

    Architecture §7.5 controls cost structurally. Reaching a cap pauses agent
    enrichment and raises an alert; detection is unaffected. A counter table
    rather than a sum over invocations because the check runs before every
    invocation and must not get slower as history grows.
    """

    PLATFORM_SCOPE = "__platform__"

    tenant = models.ForeignKey(
        "tenancy.Tenant",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="agent_spend",
    )
    #: Tenant id, or ``__platform__`` for the global cap. A discriminator
    #: rather than a nullable unique column: both engines treat NULLs as
    #: distinct in a unique index, so a constraint on (tenant, period) would
    #: permit several rows for the same platform-wide month — and the one
    #: engine-level fix for that, `nulls_distinct=False`, does not exist on
    #: SQLite, where Django would skip the constraint without failing.
    scope_key = models.CharField(max_length=64)
    #: First day of the month, so a row is one tenant-month.
    period = models.DateField()
    spent_usd = models.DecimalField(max_digits=12, decimal_places=6, default=0)
    cap_usd = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    invocations = models.PositiveIntegerField(default=0)
    paused_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-period"]
        constraints = [
            models.UniqueConstraint(
                fields=["scope_key", "period"], name="uniq_scope_month_spend"
            )
        ]

    def __str__(self) -> str:
        scope = self.tenant.short_name if self.tenant else "platform"
        return f"{scope} {self.period:%Y-%m}: ${self.spent_usd}"

    @property
    def paused(self) -> bool:
        return self.paused_at is not None
