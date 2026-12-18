"""Cases, their history, comments and campaign grouping.

A case is the durable identity of one piece of abuse, not of one detection
(FR-CASE-01). Its ``identity_key`` is unique per tenant, which is the
constraint that makes AC-M1-05 true at the database level rather than by
convention: a second detection of the same look-alike domain cannot create a
second case, because the unique index will not let it.

``CaseEvent`` is append-only (FR-CASE-03). The case row carries current state
and the event table carries how it got there; the two must never disagree, so
every transition goes through ``services.transition`` and nothing else writes
``state``.
"""

from __future__ import annotations

from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.common.enums import (
    AbuseType,
    ActorKind,
    CaseState,
    DetectionSource,
    HostingState,
    Milestone,
    Platform,
    Role,
    Severity,
)
from apps.common.models import AppendOnlyModel, TenantScopedModel


class Campaign(TenantScopedModel):
    """FR-CASE-06 — cases that share infrastructure or content.

    Tenant-scoped deliberately. A campaign that spanned tenants would be a
    cross-tenant object with no owner, and the first screen to render it would
    leak one client's case reference to another. Shared infrastructure across
    tenants is a real and interesting signal, but it belongs in an operator
    analysis view with its own audited read path, not in this table.
    """

    label = models.CharField(max_length=160)
    label_ar = models.CharField(max_length=160, blank=True)
    #: The attribute that grouped them: cert, nameserver, ip, registrant, asn,
    #: content_fingerprint.
    shared_attribute = models.CharField(max_length=40)
    shared_value = models.CharField(max_length=255, blank=True)
    first_seen = models.DateTimeField(default=timezone.now)
    last_seen = models.DateTimeField(default=timezone.now)

    class Meta(TenantScopedModel.Meta):
        ordering = ["-last_seen"]

    def __str__(self) -> str:
        return self.label


class Case(TenantScopedModel):
    """One piece of abuse, tracked from detection to resolution."""

    #: Human-facing reference, e.g. BP-2026-0412. Unique per tenant so two
    #: clients can both have a "BP-2026-0001" without collision.
    ref = models.CharField(max_length=40, db_index=True)

    #: tenant + asset_type + normalised identifier (FR-CASE-01).
    identity_key = models.CharField(max_length=255, db_index=True)
    identifier = models.CharField(max_length=512)
    punycode = models.CharField(max_length=255, blank=True)
    confusable = models.BooleanField(default=False)

    state = models.CharField(
        max_length=24, choices=CaseState.choices, default=CaseState.NEW, db_index=True
    )
    severity = models.CharField(max_length=16, choices=Severity.choices, db_index=True)
    #: Set when a human overrode the computed severity (FR-SCORE-06). The
    #: detail lives in scoring.SeverityOverride; this is the flag a list view
    #: needs without a join.
    severity_overridden_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    abuse_type = models.CharField(max_length=32, choices=AbuseType.choices, db_index=True)
    hosting_state = models.CharField(max_length=32, choices=HostingState.choices)
    source = models.CharField(max_length=12, choices=DetectionSource.choices)
    #: Mirrors Finding.platform. Blank for a domain. Held on the case as well
    #: as the finding for the same reason severity is: a screen that filters
    #: cases by channel must not have to join through to a finding to do it.
    platform = models.CharField(
        max_length=16, choices=Platform.choices, blank=True, db_index=True
    )
    milestone = models.CharField(max_length=2, choices=Milestone.choices, default=Milestone.M1)

    assignee = models.ForeignKey(
        "accounts.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_cases",
    )
    campaign = models.ForeignKey(
        Campaign, on_delete=models.SET_NULL, null=True, blank=True, related_name="cases"
    )

    #: Denormalised from the findings, because every case list sorts and
    #: filters on them and the alternative is an aggregate per row.
    score = models.IntegerField(default=0)
    score_max = models.IntegerField(default=100)
    detections = models.PositiveIntegerField(default=1)
    first_detected = models.DateTimeField(default=timezone.now, db_index=True)
    last_seen = models.DateTimeField(default=timezone.now, db_index=True)

    opened_at = models.DateTimeField(default=timezone.now)
    closed_at = models.DateTimeField(null=True, blank=True)
    reopen_count = models.PositiveIntegerField(default=0)

    #: FR-TKD / FR-POR-06 — remediation confirmed by the client or operator.
    remediation_confirmed_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    remediation_confirmed_at = models.DateTimeField(null=True, blank=True)

    agent_enrichment_missing = models.BooleanField(default=False)

    class Meta(TenantScopedModel.Meta):
        ordering = ["-last_seen"]
        constraints = [
            # FR-CASE-01 at the database level: this is what stops a duplicate
            # case, not the lookup in the service layer.
            models.UniqueConstraint(
                fields=["tenant", "identity_key"], name="uniq_tenant_case_identity"
            ),
            models.UniqueConstraint(fields=["tenant", "ref"], name="uniq_tenant_case_ref"),
        ]
        indexes = [
            models.Index(fields=["tenant", "state", "-last_seen"]),
            models.Index(fields=["tenant", "severity", "-last_seen"]),
            models.Index(fields=["tenant", "-first_detected"]),
        ]

    def __str__(self) -> str:
        return f"{self.ref} {self.identifier}"

    @property
    def is_open(self) -> bool:
        from apps.common.enums import OPEN_STATES

        return self.state in OPEN_STATES

    @property
    def age_days(self) -> int:
        return (timezone.now() - self.first_detected).days

    @property
    def latest_finding(self):  # type: ignore[no-untyped-def]
        return self.findings.order_by("-last_seen_at").first()


class CaseEvent(TenantScopedModel, AppendOnlyModel):
    """FR-CASE-03 — every transition and action, append-only.

    Carries an actor kind, because an agent proposing a triage outcome and an
    analyst accepting it are two different events by two different kinds of
    actor, and a timeline that flattened them would make the agent look like
    it had acted.
    """

    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="events")

    actor_kind = models.CharField(max_length=10, choices=ActorKind.choices)
    actor = models.CharField(max_length=200)
    actor_id = models.CharField(max_length=64, blank=True)

    action = models.CharField(max_length=120)
    action_ar = models.CharField(max_length=160, blank=True)
    from_state = models.CharField(max_length=24, choices=CaseState.choices, blank=True)
    to_state = models.CharField(max_length=24, choices=CaseState.choices, blank=True)
    reason = models.TextField(blank=True)
    reason_ar = models.TextField(blank=True)
    detail = models.JSONField(null=True, blank=True)

    occurred_at = models.DateTimeField(default=timezone.now, db_index=True)
    correlation_id = models.CharField(max_length=64, blank=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ["occurred_at"]
        indexes = [models.Index(fields=["case", "occurred_at"])]

    def __str__(self) -> str:
        return f"{self.action} by {self.actor}"


class CaseComment(TenantScopedModel):
    """FR-CASE-05 — internal or client-visible.

    Visibility is a column on the comment rather than a separate table, and
    the portal read path filters on it in one place (``portal_case``) so no
    screen can leak an internal note by forgetting to filter.
    """

    class Visibility(models.TextChoices):
        INTERNAL = "internal", _("Internal")
        CLIENT_VISIBLE = "client_visible", _("Visible to client")

    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, related_name="case_comments"
    )
    author_label = models.CharField(max_length=200)
    author_role = models.CharField(max_length=20, choices=Role.choices, blank=True)

    visibility = models.CharField(
        max_length=16, choices=Visibility.choices, default=Visibility.INTERNAL
    )
    body = models.TextField()
    body_ar = models.TextField(blank=True)
    posted_at = models.DateTimeField(default=timezone.now, db_index=True)
    edited_at = models.DateTimeField(null=True, blank=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ["posted_at"]
        indexes = [models.Index(fields=["case", "posted_at"])]

    def __str__(self) -> str:
        return f"comment by {self.author_label} ({self.visibility})"


class CaseRelation(TenantScopedModel):
    """A link between two cases, with the attribute that produced it.

    FR-CASE-06 requires the shared attribute and a confidence level, because
    "these two cases are related" is not actionable and "these two cases share
    a nameserver, confidence 0.9" is.
    """

    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="relations")
    related_case = models.ForeignKey(
        Case, on_delete=models.CASCADE, related_name="inbound_relations"
    )
    attribute = models.CharField(max_length=40)
    attribute_ar = models.CharField(max_length=80, blank=True)
    shared_value = models.CharField(max_length=255, blank=True)
    confidence = models.FloatField(default=0.5)
    #: Whether a rule or an agent proposed it. An agent suggestion is a
    #: suggestion until a human accepts it (FR-AI-02, FR-AI-12).
    proposed_by = models.CharField(
        max_length=10, choices=ActorKind.choices, default=ActorKind.SYSTEM
    )
    accepted = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta(TenantScopedModel.Meta):
        ordering = ["-confidence"]
        constraints = [
            models.UniqueConstraint(
                fields=["case", "related_case", "attribute"], name="uniq_case_relation"
            ),
            models.CheckConstraint(
                condition=~models.Q(case=models.F("related_case")),
                name="case_relation_not_self",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.case_id} ↔ {self.related_case_id} via {self.attribute}"
