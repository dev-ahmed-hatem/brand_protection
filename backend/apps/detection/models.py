"""Scan runs, raw candidates and raised findings.

The three tables are a funnel, and they are separate because they have wildly
different volumes and lifetimes (Architecture §4.2: roughly 4–8 million
candidates a month against 2–10 thousand findings):

``ScanRun``   one execution, with its counts and outcome (FR-SCH-07).
``Candidate`` every raw potential match, *including the rejected ones* — a
              rejection reason is data, and "why did we not raise this?" is a
              question an analyst asks far more often than it sounds.
``Finding``   what survived triage into something worth a case.

A finding carries an ``identity_key``: the stable identity of the abuse, not
of the detection. Re-detecting the same look-alike domain in a later scan must
update the same case rather than open a second one (AC-M1-05), and the key is
what makes that a lookup rather than a guess.
"""

from __future__ import annotations

from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.common.enums import (
    AbuseType,
    CandidateSource,
    DetectionSource,
    HostingState,
    Milestone,
    Platform,
    Severity,
)
from apps.common.models import TenantScopedModel


class ScanRun(TenantScopedModel):
    """One execution of a scan for one tenant (FR-SCH-07)."""

    class Trigger(models.TextChoices):
        SCHEDULED = "scheduled", _("Scheduled")
        MANUAL = "manual", _("Manual")
        RETRY = "retry", _("Retry")

    class Status(models.TextChoices):
        RUNNING = "running", _("Running")
        SUCCEEDED = "succeeded", _("Succeeded")
        #: Some sources answered and some did not. Distinct from failed,
        #: because the findings produced are still valid and must not be
        #: discarded, and distinct from succeeded because coverage was partial.
        PARTIAL = "partial", _("Partial")
        FAILED = "failed", _("Failed")

    trigger = models.CharField(max_length=12, choices=Trigger.choices)
    source = models.CharField(max_length=12, choices=DetectionSource.choices)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.RUNNING)

    started_at = models.DateTimeField(default=timezone.now, db_index=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    assets_checked = models.PositiveIntegerField(default=0)
    candidates_found = models.PositiveIntegerField(default=0)
    findings_raised = models.PositiveIntegerField(default=0)
    errors = models.PositiveIntegerField(default=0)
    error_summary = models.TextField(blank=True)

    #: Which adapter produced this run, recorded so a demo built on mock data
    #: is never mistaken for a live scan when the real providers land.
    provider = models.CharField(max_length=80, blank=True)
    triggered_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta(TenantScopedModel.Meta):
        ordering = ["-started_at"]
        indexes = [models.Index(fields=["tenant", "-started_at"])]

    def __str__(self) -> str:
        return f"{self.source} scan {self.started_at:%Y-%m-%d %H:%M} ({self.status})"

    @property
    def duration_seconds(self) -> float:
        end = self.finished_at or timezone.now()
        return (end - self.started_at).total_seconds()


class Candidate(TenantScopedModel):
    """A raw potential match, kept whether or not it was raised.

    High volume and narrow by design. In production this table is
    range-partitioned monthly on ``observed_at`` (Architecture §4.2), which is
    what makes retention a partition drop rather than a mass delete.
    """

    scan_run = models.ForeignKey(
        ScanRun, on_delete=models.CASCADE, related_name="candidates", null=True, blank=True
    )
    asset = models.ForeignKey(
        "assets.Asset", on_delete=models.SET_NULL, null=True, blank=True, related_name="candidates"
    )

    source = models.CharField(max_length=12, choices=CandidateSource.choices, db_index=True)
    raw_value = models.CharField(max_length=512)
    normalised_value = models.CharField(max_length=255, db_index=True)
    #: Which permutation class produced it (homoglyph, insertion, bitsquat…),
    #: so FR-DOM-01 coverage can be measured rather than asserted.
    permutation_kind = models.CharField(max_length=40, blank=True)

    observed_at = models.DateTimeField(default=timezone.now, db_index=True)
    #: Empty when the candidate was raised as a finding. Populated otherwise,
    #: with the reason: allowlisted, suppressed, below_threshold, unregistered.
    rejected_reason = models.CharField(max_length=40, blank=True, db_index=True)
    rejected_detail = models.CharField(max_length=255, blank=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ["-observed_at"]
        indexes = [
            models.Index(fields=["tenant", "normalised_value"]),
            models.Index(fields=["tenant", "-observed_at"]),
            models.Index(fields=["scan_run", "rejected_reason"]),
        ]

    def __str__(self) -> str:
        return f"{self.normalised_value} via {self.source}"

    @property
    def raised(self) -> bool:
        return not self.rejected_reason


class Finding(TenantScopedModel):
    """A detection worth acting on, attached to exactly one case.

    Severity lives on both the finding and its case: the finding records what
    *this* detection scored, and the case records the current working severity,
    which an analyst may have overridden. Keeping both is what lets a severity
    override be shown as an override rather than silently becoming the truth.
    """

    case = models.ForeignKey(
        "cases.Case", on_delete=models.CASCADE, related_name="findings", null=True, blank=True
    )
    candidate = models.ForeignKey(
        Candidate, on_delete=models.SET_NULL, null=True, blank=True, related_name="findings"
    )
    scan_run = models.ForeignKey(
        ScanRun, on_delete=models.SET_NULL, null=True, blank=True, related_name="findings"
    )
    asset = models.ForeignKey(
        "assets.Asset", on_delete=models.SET_NULL, null=True, blank=True, related_name="findings"
    )

    #: Stable identity of the abuse. Unique per tenant together with the case,
    #: and the basis of deduplication (FR-CASE-01).
    identity_key = models.CharField(max_length=255, db_index=True)
    identifier = models.CharField(max_length=512)
    #: Punycode form where the identifier is an IDN (FR-DOM-02). Both forms
    #: are stored because a screen must be able to show the Unicode a victim
    #: would see *and* the ASCII that was actually registered.
    punycode = models.CharField(max_length=255, blank=True)
    #: Whether the identifier mixes scripts in a way designed to deceive.
    confusable = models.BooleanField(default=False)

    # ── Channel (FR-CASE-01) ──────────────────────────────────────────────
    # Blank for a domain, which is the channel that needs no naming: the
    # identifier *is* the address. For everything else the identifier is only
    # unique within a platform — @stcpay.ksa on Instagram and on TikTok are two
    # accounts, possibly two people — so without this they would deduplicate
    # onto one case and halve the count a client reads in a report.
    platform = models.CharField(
        max_length=16, choices=Platform.choices, blank=True, db_index=True
    )
    #: The platform's own id for the account, where it gives one. Kept beside
    #: the handle rather than instead of it, because a handle is what a victim
    #: sees and an id is what survives the account being renamed — and an
    #: impersonator renaming the account is the ordinary case, not the rare one.
    account_id = models.CharField(max_length=128, blank=True)

    severity = models.CharField(max_length=16, choices=Severity.choices, db_index=True)
    abuse_type = models.CharField(max_length=32, choices=AbuseType.choices)
    hosting_state = models.CharField(
        max_length=32, choices=HostingState.choices, default=HostingState.UNREGISTERED
    )
    source = models.CharField(max_length=12, choices=DetectionSource.choices)
    milestone = models.CharField(max_length=2, choices=Milestone.choices, default=Milestone.M1)

    score = models.IntegerField(default=0)
    score_max = models.IntegerField(default=100)

    first_seen_at = models.DateTimeField(default=timezone.now, db_index=True)
    last_seen_at = models.DateTimeField(default=timezone.now, db_index=True)
    detections = models.PositiveIntegerField(default=1)

    # ── Enrichment ────────────────────────────────────────────────────────
    # Queried columns are explicit; the long tail stays in JSON. The split is
    # by whether a screen filters or sorts on the value, not by importance.
    registrar = models.CharField(max_length=160, blank=True)
    registrant = models.CharField(max_length=255, blank=True)
    registered_at = models.DateTimeField(null=True, blank=True)
    ip = models.CharField(max_length=45, blank=True)
    asn = models.CharField(max_length=40, blank=True)
    country = models.CharField(max_length=2, blank=True)
    has_mx = models.BooleanField(default=False)
    cert_issuer = models.CharField(max_length=160, blank=True)
    cert_first_seen = models.DateTimeField(null=True, blank=True)
    final_url = models.CharField(max_length=1024, blank=True)
    #: nameservers, redirect chain, raw RDAP and DNS answers.
    enrichment = models.JSONField(default=dict, blank=True)

    # ── Visual similarity (FR-SCORE-07, D-19) ─────────────────────────────
    # The three-stage ladder, each stage recorded separately so the cost
    # control can be audited: vision is null unless both cheaper stages passed.
    phash_score = models.FloatField(null=True, blank=True)
    clip_score = models.FloatField(null=True, blank=True)
    vision_score = models.FloatField(null=True, blank=True)
    visual_reference = models.CharField(max_length=255, blank=True)

    #: FR-AI-10 — set when the model gateway was unavailable at detection, so
    #: the gap is visible rather than looking like an agent that found nothing.
    agent_enrichment_missing = models.BooleanField(default=False)

    #: Material facts at detection, hashed. Compared against a suppression to
    #: decide whether the subject has materially changed (FR-AST-04).
    fingerprint = models.CharField(max_length=64, blank=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ["-last_seen_at"]
        indexes = [
            models.Index(fields=["tenant", "identity_key"]),
            models.Index(fields=["tenant", "severity", "-last_seen_at"]),
            models.Index(fields=["case", "-last_seen_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.identifier} ({self.severity})"

    @property
    def display_identifier(self) -> str:
        """What a person should read, which for an IDN is the Unicode form."""
        return self.identifier


class FeedCursor(models.Model):
    """Where each collection feed has read up to.

    Not tenant-scoped: certificate-transparency logs and newly-registered-domain
    zone files are global streams read once and matched against every tenant's
    assets. Reading them per tenant would multiply the external request volume
    by the tenant count for no benefit, and would breach the free-tier rate
    limits that A-17 depends on.
    """

    feed = models.CharField(max_length=60, unique=True)
    #: Opaque to us: a log index, a tree size, a timestamp, or a file date.
    position = models.CharField(max_length=255, blank=True)
    last_run_at = models.DateTimeField(null=True, blank=True)
    last_success_at = models.DateTimeField(null=True, blank=True)
    consecutive_failures = models.PositiveIntegerField(default=0)
    last_error = models.TextField(blank=True)
    records_seen = models.PositiveBigIntegerField(default=0)

    class Meta:
        ordering = ["feed"]

    def __str__(self) -> str:
        return f"{self.feed} @ {self.position or 'start'}"
