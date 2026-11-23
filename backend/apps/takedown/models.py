"""Provider playbooks and takedown submissions.

A playbook is how a takedown is addressed: to whom, through what channel, in
what tone, with what evidence, and when it escalates (FR-ADM-11). It is data
so that an operator_admin can add a registrar on a Tuesday without a
deployment, and because the observed outcomes per playbook — submitted,
removed, median hours — are what make one worth keeping over another.

The takedown state machine is separate from the case state machine and they
advance together. That is deliberate: a case can be ``submitted`` while its
takedown is ``acknowledged``, and collapsing the two would lose the provider's
side of the story, which is the half a client actually asks about.

Four-eyes (FR-RBAC-01) is enforced in the service layer against
``drafted_by``, and ``approved_by`` is a separate column so the constraint is
checkable after the fact by anyone reading the row.
"""

from __future__ import annotations

from django.db import models
from django.utils import timezone

from apps.common.enums import (
    AbuseType,
    Locale,
    PlaybookKind,
    TakedownChannel,
    TakedownState,
)
from apps.common.models import AppendOnlyModel, TenantScopedModel, TimestampedModel, UUIDModel


class Playbook(UUIDModel, TimestampedModel):
    """One provider's abuse channel and the rules for using it.

    Platform-wide rather than per tenant: a registrar's abuse address does not
    vary by client. Per-tenant variation lives in the CC lists and the brand
    authorisation, not here.
    """

    provider = models.CharField(max_length=160)
    provider_ar = models.CharField(max_length=160, blank=True)
    kind = models.CharField(max_length=16, choices=PlaybookKind.choices)
    channel = models.CharField(max_length=20, choices=TakedownChannel.choices)
    #: Abuse mailbox, API endpoint, or the URL of a web form a human must
    #: lodge by hand (DEV-05 excludes automating web forms).
    destination = models.CharField(max_length=500)

    #: Which abuse types select this playbook. Empty means any.
    applies_to = models.JSONField(default=list, blank=True)
    #: Additional selection rules — registrar name, ASN, TLD (JSONB).
    match_rules = models.JSONField(default=dict, blank=True)

    required_evidence = models.JSONField(default=list, blank=True)
    required_fields = models.JSONField(default=list, blank=True)
    #: FR-TEN-06 — most providers require proof of authority to act.
    requires_brand_seed = models.BooleanField(default=True)

    language = models.CharField(
        max_length=5,
        choices=[*Locale.choices, ("both", "Both")],
        default=Locale.EN,
    )
    subject_template = models.TextField(blank=True)
    body_template = models.TextField(blank=True)
    subject_template_ar = models.TextField(blank=True)
    body_template_ar = models.TextField(blank=True)

    expected_response_days = models.PositiveSmallIntegerField(default=5)
    escalate_after_days = models.PositiveSmallIntegerField(default=7)
    escalation_path = models.TextField(blank=True)
    escalation_path_ar = models.TextField(blank=True)
    #: The provider's own published policy this request cites. A takedown that
    #: quotes the recipient's terms is materially more likely to be actioned.
    policy_citation = models.CharField(max_length=500, blank=True)

    is_active = models.BooleanField(default=True)
    updated_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["provider"]

    def __str__(self) -> str:
        return f"{self.provider} ({self.channel})"

    def applies_to_abuse_type(self, abuse_type: str) -> bool:
        return not self.applies_to or abuse_type in self.applies_to

    @property
    def applies_to_types(self) -> list[str]:
        return list(self.applies_to) if self.applies_to else list(AbuseType.values)


class PlaybookOutcome(models.Model):
    """Rolling 90-day effectiveness per playbook.

    Maintained incrementally rather than aggregated on read, because the
    playbook list shows it on every row and RISK-10 makes it a number the
    operator will be looking at often: takedown effectiveness depends on
    factors outside our control, and this is how that becomes visible.
    """

    playbook = models.OneToOneField(
        Playbook, on_delete=models.CASCADE, related_name="outcome"
    )
    submitted_90d = models.PositiveIntegerField(default=0)
    removed_90d = models.PositiveIntegerField(default=0)
    rejected_90d = models.PositiveIntegerField(default=0)
    no_response_90d = models.PositiveIntegerField(default=0)
    median_hours = models.FloatField(default=0.0)
    recomputed_at = models.DateTimeField(default=timezone.now)

    def __str__(self) -> str:
        return f"{self.playbook.provider}: {self.removed_90d}/{self.submitted_90d}"

    @property
    def removal_rate(self) -> float:
        return self.removed_90d / self.submitted_90d if self.submitted_90d else 0.0


class Takedown(TenantScopedModel):
    """One submission against one case."""

    case = models.ForeignKey(
        "cases.Case", on_delete=models.CASCADE, related_name="takedowns"
    )
    playbook = models.ForeignKey(
        Playbook, on_delete=models.PROTECT, related_name="takedowns"
    )

    state = models.CharField(
        max_length=20, choices=TakedownState.choices, default=TakedownState.DRAFTED, db_index=True
    )
    channel = models.CharField(max_length=20, choices=TakedownChannel.choices)
    language = models.CharField(max_length=2, choices=Locale.choices, default=Locale.EN)

    subject = models.TextField()
    subject_ar = models.TextField(blank=True)
    body = models.TextField()
    body_ar = models.TextField(blank=True)

    # ── Separation of duties (FR-RBAC-01, AC-M3-03) ───────────────────────
    drafted_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, related_name="takedowns_drafted"
    )
    drafted_at = models.DateTimeField(default=timezone.now)
    #: Who last edited the draft. Four-eyes is checked against both this and
    #: ``drafted_by``: editing a draft and then approving it would otherwise
    #: slip past a check that only looked at the original author.
    last_edited_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    approved_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="takedowns_approved",
    )
    approved_at = models.DateTimeField(null=True, blank=True)

    submitted_at = models.DateTimeField(null=True, blank=True)
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    #: Message-ID of the outbound submission, so inbound replies thread to it
    #: (AC-M3-04) rather than being matched on subject text.
    message_id = models.CharField(max_length=255, blank=True)

    #: Evidence manifest: object ids with their labels and hashes, frozen at
    #: submission. Frozen because a manifest that re-derived itself would stop
    #: describing what was actually sent.
    evidence_manifest = models.JSONField(default=list, blank=True)

    #: AC-M3-04 — delivered through the provider sandbox rather than to the
    #: real abuse desk. True for every demo and test submission, and shown in
    #: the UI, so a sandbox submission is never mistaken for a real one.
    sandbox = models.BooleanField(default=True)
    #: Whether this submission consumed one of the tenant's monthly allowance.
    consumed_quota = models.BooleanField(default=False)

    escalate_after_days = models.PositiveSmallIntegerField(default=7)
    escalated_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.TextField(blank=True)
    rejection_reason_ar = models.TextField(blank=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ["-drafted_at"]
        indexes = [
            models.Index(fields=["tenant", "state", "-drafted_at"]),
            models.Index(fields=["case", "-drafted_at"]),
            models.Index(fields=["state", "submitted_at"]),
        ]

    def __str__(self) -> str:
        return f"takedown {self.pk} to {self.playbook.provider} ({self.state})"

    @property
    def days_open(self) -> int | None:
        """Days from submission to resolution, or to now if still open."""
        if not self.submitted_at:
            return None
        end = self.resolved_at or timezone.now()
        return (end - self.submitted_at).days

    @property
    def awaiting_approval(self) -> bool:
        return self.state == TakedownState.PENDING_APPROVAL

    @property
    def due_for_escalation(self) -> bool:
        if self.state != TakedownState.SUBMITTED or not self.submitted_at:
            return False
        if self.escalated_at:
            return False
        return (timezone.now() - self.submitted_at).days >= self.escalate_after_days


class TakedownEvent(TenantScopedModel, AppendOnlyModel):
    """Append-only history of one takedown."""

    takedown = models.ForeignKey(Takedown, on_delete=models.CASCADE, related_name="events")
    actor_kind = models.CharField(max_length=10, default="user")
    actor = models.CharField(max_length=200)
    action = models.CharField(max_length=120)
    action_ar = models.CharField(max_length=160, blank=True)
    from_state = models.CharField(max_length=20, choices=TakedownState.choices, blank=True)
    to_state = models.CharField(max_length=20, choices=TakedownState.choices, blank=True)
    note = models.TextField(blank=True)
    occurred_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ["occurred_at"]

    def __str__(self) -> str:
        return f"{self.action} ({self.from_state} → {self.to_state})"
