"""The explainable weighted rule engine (FR-SCORE-02).

Two tables, and the division between them is the whole design:

``ScoringRule``   the configurable catalogue — weights, which abuse types a
                  rule applies to, whether it is mandatory and what severity
                  floor it forces. Editable by ``super_admin`` from the admin
                  console with change audit (FR-SCORE-03), which is why it is
                  data rather than a module of constants.

``ScoreFactor``   one row per factor that actually contributed to one
                  finding's score. FR-SCORE-02 says every score carries its
                  contributing factors and their individual weights — so this
                  table *is* that requirement, not a derived explanation
                  reconstructed afterwards.

The distinction matters because weights change. A score explained by joining
to the current rule catalogue would silently re-explain historical findings
with today's weights; a score explained by its own stored factors keeps saying
what it actually meant at the time.

No opaque model output ever sets a severity. An agent proposes; the rules
decide (FR-SCORE-02, FR-AI-01).
"""

from __future__ import annotations

from django.db import models
from django.utils import timezone

from apps.common.enums import AbuseType, Severity
from apps.common.models import TenantScopedModel, TimestampedModel, UUIDModel


class ScoringRule(UUIDModel, TimestampedModel):
    """A configurable rule in the catalogue.

    Not tenant-scoped: the catalogue is platform-wide, and a tenant's
    particular sensitivity is expressed through the severity floor on its
    assets rather than through a private copy of every rule. One catalogue
    also means a weight change can be reasoned about globally, which is what
    FR-AI-11-style quality measurement needs.
    """

    code = models.CharField(max_length=60, unique=True)
    label = models.CharField(max_length=160)
    label_ar = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    description_ar = models.TextField(blank=True)

    weight = models.IntegerField(
        help_text="Points contributed when this factor is present. May be negative."
    )
    enabled = models.BooleanField(default=True)

    #: FR-SCORE-04/05 — a mandatory rule cannot be disabled, and when it fires
    #: it forces its floor regardless of the arithmetic. A live credential
    #: form on a brand look-alike is `high` or above whatever else is true.
    mandatory = models.BooleanField(default=False)
    severity_floor = models.CharField(max_length=16, choices=Severity.choices, blank=True)

    #: Empty means "every abuse type".
    applies_to = models.JSONField(default=list, blank=True)

    updated_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["-mandatory", "-weight", "code"]

    def __str__(self) -> str:
        return f"{self.code} ({self.weight:+d})"

    def applies_to_abuse_type(self, abuse_type: str) -> bool:
        return not self.applies_to or abuse_type in self.applies_to

    @property
    def applies_to_types(self) -> list[str]:
        return list(self.applies_to) if self.applies_to else list(AbuseType.values)


class ScoreFactor(TenantScopedModel):
    """One contributing factor, recorded against one finding.

    Labels are denormalised rather than joined, for the reason in the module
    docstring: this row has to keep explaining the score it produced even
    after the rule that produced it is reworded or retired.
    """

    finding = models.ForeignKey(
        "detection.Finding", on_delete=models.CASCADE, related_name="score_factors"
    )
    rule = models.ForeignKey(
        ScoringRule, on_delete=models.SET_NULL, null=True, blank=True, related_name="factors"
    )

    factor_code = models.CharField(max_length=60)
    factor_label = models.CharField(max_length=160)
    factor_label_ar = models.CharField(max_length=160, blank=True)

    #: The rule's weight as it stood when this score was computed.
    weight = models.IntegerField()
    #: What it actually contributed. Usually equal to the weight; lower where
    #: a factor is scaled by a similarity score rather than being binary.
    contribution = models.IntegerField()

    #: Why this factor fired, in a form a person can read. "Login form
    #: detected on live page" explains a score; "rule 14 matched" does not.
    detail = models.CharField(max_length=255, blank=True)
    detail_ar = models.CharField(max_length=255, blank=True)
    mandatory = models.BooleanField(default=False)

    computed_at = models.DateTimeField(default=timezone.now)

    class Meta(TenantScopedModel.Meta):
        ordering = ["-contribution", "factor_code"]
        indexes = [models.Index(fields=["finding", "-contribution"])]
        constraints = [
            models.UniqueConstraint(
                fields=["finding", "factor_code"], name="uniq_finding_factor"
            )
        ]

    def __str__(self) -> str:
        return f"{self.factor_label} ({self.contribution:+d})"


class SeverityOverride(TenantScopedModel):
    """FR-SCORE-06 — a manual severity change, with a mandatory reason.

    Its own table rather than an audit-log lookup, because the case screen
    shows *who* overrode the computed severity next to the severity itself,
    and an override is a fact about the case rather than only an event in its
    history.
    """

    case = models.ForeignKey(
        "cases.Case", on_delete=models.CASCADE, related_name="severity_overrides"
    )
    from_severity = models.CharField(max_length=16, choices=Severity.choices)
    to_severity = models.CharField(max_length=16, choices=Severity.choices)
    reason = models.TextField()
    reason_ar = models.TextField(blank=True)
    overridden_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, related_name="+"
    )
    overridden_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ["-overridden_at"]

    def __str__(self) -> str:
        return f"{self.from_severity} → {self.to_severity}"
