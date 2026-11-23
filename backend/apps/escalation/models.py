"""Identity-exploitation escalation and the hold timer.

This module implements the resolution of RISK-01 — a direct contradiction
between the SOW and the Proposal on whether the platform may act
automatically. The settled position (D-08) is that the timeout policy is
configurable per tenant and per action type, and that it defaults to
``hold_indefinitely``: on expiry, nothing happens and the case stays pending a
human decision.

Three design points follow from that and are not negotiable in code:

* ``timeout_policy_at_creation`` is captured on the escalation row. The policy
  can be changed while a timer is running, and the only honest answer to
  "what rule was this escalation created under?" is the one recorded at the
  time (FR-ESC-07 audits the change; this column makes the escalation itself
  unambiguous).
* An outcome of ``acted_on_timeout`` is a distinct value, never recorded as an
  approval (FR-ESC-06). It is visibly distinguishable in the audit trail and
  in reports.
* The secondary ladder fires at a fraction of the hold window (FR-ESC-08,
  default 50%), because an escalation nobody sees is precisely the failure the
  hold timer exists to prevent.
"""

from __future__ import annotations

from datetime import timedelta

from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.common.enums import EscalationOutcome, Severity, TimeoutPolicy
from apps.common.models import AppendOnlyModel, TenantScopedModel


class EscalationContact(TenantScopedModel):
    """Who is notified, and in what order (FR-ESC-01, FR-ESC-08)."""

    class Tier(models.TextChoices):
        PRIMARY = "primary", _("Primary")
        SECONDARY = "secondary", _("Secondary")

    name = models.CharField(max_length=160)
    name_ar = models.CharField(max_length=160, blank=True)
    email = models.EmailField()
    phone = models.CharField(max_length=40, blank=True)
    tier = models.CharField(max_length=10, choices=Tier.choices, default=Tier.PRIMARY)
    role_title = models.CharField(max_length=160, blank=True)
    is_active = models.BooleanField(default=True)
    #: Null means every severity. Otherwise the contact is only raised for
    #: escalations at or above this level.
    min_severity = models.CharField(max_length=16, choices=Severity.choices, blank=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ["tier", "name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.tier})"


class Escalation(TenantScopedModel):
    """One hold-timer instance against one case."""

    case = models.ForeignKey(
        "cases.Case", on_delete=models.CASCADE, related_name="escalations"
    )

    #: Stated explicitly in the notification, because FR-ESC-01 requires the
    #: responder to see what they are approving before they approve it.
    proposed_action = models.CharField(max_length=255)
    proposed_action_ar = models.CharField(max_length=255, blank=True)
    severity = models.CharField(max_length=16, choices=Severity.choices)

    raised_at = models.DateTimeField(default=timezone.now, db_index=True)
    notified_at = models.DateTimeField(null=True, blank=True)
    hold_minutes = models.PositiveIntegerField(default=30)
    hold_expires_at = models.DateTimeField(db_index=True)

    #: The policy in force when this escalation was created, not the tenant's
    #: current one. See the module docstring.
    timeout_policy_at_creation = models.CharField(
        max_length=24, choices=TimeoutPolicy.choices, default=TimeoutPolicy.HOLD_INDEFINITELY
    )

    outcome = models.CharField(
        max_length=20, choices=EscalationOutcome.choices, default=EscalationOutcome.STILL_PENDING
    )
    resolved_at = models.DateTimeField(null=True, blank=True)

    notified_contacts = models.JSONField(default=list, blank=True)
    secondary_notified_at = models.DateTimeField(null=True, blank=True)
    #: FR-ESC-08 — when the ladder should escalate if nobody has answered.
    secondary_due_at = models.DateTimeField(null=True, blank=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ["hold_expires_at"]
        indexes = [
            models.Index(fields=["tenant", "outcome", "hold_expires_at"]),
            models.Index(fields=["outcome", "hold_expires_at"]),
        ]

    def __str__(self) -> str:
        return f"escalation on {self.case_id} ({self.outcome})"

    def save(self, *args: object, **kwargs: object) -> None:
        if not self.hold_expires_at:
            self.hold_expires_at = self.raised_at + timedelta(minutes=self.hold_minutes)
        if not self.secondary_due_at:
            from django.conf import settings

            fraction = float(settings.ESCALATION_SECONDARY_FRACTION)
            self.secondary_due_at = self.raised_at + timedelta(
                minutes=self.hold_minutes * fraction
            )
        super().save(*args, **kwargs)  # type: ignore[arg-type]

    @property
    def pending(self) -> bool:
        return self.outcome == EscalationOutcome.STILL_PENDING

    @property
    def remaining_minutes(self) -> int:
        """Minutes left in the hold window; negative once it has expired.

        Negative rather than clamped to zero on purpose: the review queue
        shows how long an escalation has been sitting past its window, and
        that is the number an operator needs.
        """
        delta = self.hold_expires_at - timezone.now()
        return int(delta.total_seconds() // 60)

    @property
    def expired(self) -> bool:
        return timezone.now() >= self.hold_expires_at


class EscalationDecision(TenantScopedModel, AppendOnlyModel):
    """FR-ESC-04 — a decision, or the record of a timer having fired.

    Append-only, and the actor is nullable precisely because a timeout
    decision has no human actor. A null ``decided_by`` together with
    ``acted_on_timeout`` is the shape of "nobody decided this"; it must never
    be filled in with a system user that reads like a person.
    """

    escalation = models.ForeignKey(
        Escalation, on_delete=models.CASCADE, related_name="decisions"
    )
    outcome = models.CharField(max_length=20, choices=EscalationOutcome.choices)
    decided_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    decided_at = models.DateTimeField(default=timezone.now, db_index=True)
    #: Present when the outcome is ``modified``.
    modification = models.TextField(blank=True)
    modification_ar = models.TextField(blank=True)
    note = models.TextField(blank=True)
    source_ip = models.GenericIPAddressField(null=True, blank=True)
    #: Whether it arrived through the signed email link or the console.
    channel = models.CharField(max_length=20, default="console")

    class Meta(TenantScopedModel.Meta):
        ordering = ["decided_at"]

    def __str__(self) -> str:
        who = self.decided_by.name if self.decided_by else "timer"
        return f"{self.outcome} by {who}"

    @property
    def was_human(self) -> bool:
        return self.outcome != EscalationOutcome.ACTED_ON_TIMEOUT


class DecisionLink(TenantScopedModel):
    """A signed, single-use, time-limited link to a decision page (FR-ESC-02).

    Stored as a fingerprint, consumed on first use, and bound to one
    escalation and one outcome-capable session. The token is not a credential
    for the platform: following it opens a decision page for that escalation
    only, which is what keeps a forwarded email from becoming an account.
    """

    escalation = models.ForeignKey(
        Escalation, on_delete=models.CASCADE, related_name="decision_links"
    )
    contact = models.ForeignKey(
        EscalationContact, on_delete=models.SET_NULL, null=True, blank=True, related_name="links"
    )
    token_fingerprint = models.CharField(max_length=64, unique=True)
    issued_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    used_ip = models.GenericIPAddressField(null=True, blank=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ["-issued_at"]

    @property
    def spent(self) -> bool:
        return self.used_at is not None or self.expires_at <= timezone.now()

    def __str__(self) -> str:
        return f"decision link for {self.escalation_id}"
