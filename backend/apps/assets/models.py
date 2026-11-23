"""Monitored assets, allowlists, suppressions and discovered inventory.

The allowlist and the suppression list look similar and are deliberately
separate tables, because they answer different questions:

* An **allowlist entry** says *this is ours* — it must never raise a finding
  at all (FR-AST-03). It is permanent until removed and has no expiry.
* A **suppression** says *we looked at this and it was nothing* — silence it
  for a period, and re-raise it if it materially changes (FR-AST-04). It
  carries an expiry and a fingerprint of the thing that was judged.

Collapsing them would lose the re-raise behaviour, which is the part that
stops a suppressed parked domain from staying quiet after it sprouts a login
form.
"""

from __future__ import annotations

from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.common.enums import AssetType, Cadence, Severity
from apps.common.models import TenantScopedModel, UUIDModel


class Asset(TenantScopedModel):
    """One monitored item (FR-AST-02)."""

    label = models.CharField(max_length=160)
    label_ar = models.CharField(max_length=160, blank=True)
    asset_type = models.CharField(max_length=20, choices=AssetType.choices, db_index=True)
    value = models.CharField(max_length=255)
    #: Lowercased, punycode-encoded, stripped of a leading "www." or "@".
    #: Matching and uniqueness both work on this, never on `value`, so that
    #: "Example.COM" and "example.com" cannot both be monitored as separate
    #: assets and billed twice against the domain quota.
    normalised_value = models.CharField(max_length=255, db_index=True)

    cadence_override = models.CharField(
        max_length=20, choices=Cadence.choices, blank=True
    )
    #: Raises the floor for findings derived from this asset. A bank's primary
    #: login domain warrants a higher floor than a marketing microsite.
    severity_floor = models.CharField(max_length=16, choices=Severity.choices, blank=True)

    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta(TenantScopedModel.Meta):
        ordering = ["asset_type", "label"]
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "asset_type", "normalised_value"],
                name="uniq_tenant_asset_value",
            )
        ]
        indexes = [
            models.Index(fields=["tenant", "asset_type", "is_active"]),
        ]

    def __str__(self) -> str:
        return f"{self.label} ({self.asset_type})"


class AllowlistEntry(TenantScopedModel):
    """Must-never-alert (FR-AST-03)."""

    class PatternType(models.TextChoices):
        EXACT = "exact", _("Exact match")
        SUFFIX = "suffix", _("Domain suffix")
        REGEX = "regex", _("Regular expression")
        CIDR = "cidr", _("IP range")

    class Source(models.TextChoices):
        ONBOARDING = "onboarding", _("Onboarding")
        EASM = "easm", _("Asset discovery")
        ANALYST = "analyst", _("Analyst")

    pattern = models.CharField(max_length=255)
    pattern_type = models.CharField(
        max_length=12, choices=PatternType.choices, default=PatternType.EXACT
    )
    source = models.CharField(max_length=12, choices=Source.choices)
    note = models.CharField(max_length=255, blank=True)
    note_ar = models.CharField(max_length=255, blank=True)
    added_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta(TenantScopedModel.Meta):
        ordering = ["pattern"]
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "pattern", "pattern_type"], name="uniq_tenant_allowlist"
            )
        ]

    def __str__(self) -> str:
        return f"{self.pattern} ({self.pattern_type})"


class Suppression(TenantScopedModel):
    """A time-bounded false-positive silence (FR-AST-04)."""

    #: The stable identity of the thing suppressed — the same identity_key a
    #: finding carries, so a re-detection can be matched against it directly.
    identity_key = models.CharField(max_length=255, db_index=True)
    value = models.CharField(max_length=255)
    case_ref = models.CharField(max_length=40, blank=True)
    reason = models.TextField()
    reason_ar = models.TextField(blank=True)

    #: Hash of the material facts at the time of suppression. If a later
    #: detection hashes differently, the subject has materially changed and
    #: the suppression does not apply (FR-AST-04).
    fingerprint = models.CharField(max_length=64, blank=True)
    re_raise_on_change = models.BooleanField(default=True)

    suppressed_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    suppressed_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField(db_index=True)
    lifted_at = models.DateTimeField(null=True, blank=True)
    lifted_reason = models.CharField(max_length=120, blank=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ["expires_at"]
        indexes = [models.Index(fields=["tenant", "identity_key", "expires_at"])]

    def __str__(self) -> str:
        return f"suppress {self.value} until {self.expires_at:%Y-%m-%d}"

    @property
    def active(self) -> bool:
        return self.lifted_at is None and self.expires_at > timezone.now()


class BrandAsset(TenantScopedModel):
    """Reference material for visual comparison (FR-AST-05).

    Required at onboarding, because the three-stage similarity ladder
    (pHash → CLIP → LLM vision, D-19) has nothing to compare against without
    it, and a cloned login page that matches nothing scores as an ordinary
    look-alike rather than as a clone.
    """

    class Kind(models.TextChoices):
        LOGO = "logo", _("Logo")
        LOGIN_REFERENCE = "login_reference", _("Reference login page")
        COLOUR = "colour", _("Brand colour")

    kind = models.CharField(max_length=20, choices=Kind.choices)
    label = models.CharField(max_length=160)
    #: Path within the tenant's prefix in the evidence store, or a colour
    #: value for Kind.COLOUR.
    storage_path = models.CharField(max_length=500, blank=True)
    colour_value = models.CharField(max_length=24, blank=True)
    #: Perceptual hash of the reference image, so stage one of the ladder is a
    #: cheap integer comparison with no model loaded.
    phash = models.CharField(max_length=32, blank=True)
    sha256 = models.CharField(max_length=64, blank=True)
    uploaded_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta(TenantScopedModel.Meta):
        ordering = ["kind", "label"]

    def __str__(self) -> str:
        return f"{self.label} ({self.kind})"


class Executive(TenantScopedModel):
    """Named individual for impersonation detection (FR-AST-06).

    Personal data under PDPL, and a deliberately minimal record: a name, a
    role and the handles that are genuinely theirs. Enough to tell a real
    account from a fake one, and nothing more.
    """

    name = models.CharField(max_length=160)
    name_ar = models.CharField(max_length=160, blank=True)
    role_title = models.CharField(max_length=160)
    role_title_ar = models.CharField(max_length=160, blank=True)
    #: Official handles, per platform: {"linkedin": "...", "x": "..."}.
    official_handles = models.JSONField(default=dict, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.name} — {self.role_title}"


class DiscoveredAsset(TenantScopedModel):
    """Passive EASM inventory (FR-EASM, D-16 — passive only, no scanning).

    Classification starts as ``owned_unconfirmed`` and an operator confirms
    it; confirming is what feeds the allowlist (AC-M2-05). It is not
    auto-allowlisted on discovery, because a certificate for a subdomain is
    evidence that something exists, not evidence that it is ours.
    """

    class Classification(models.TextChoices):
        OWNED_CONFIRMED = "owned_confirmed", _("Owned — confirmed")
        OWNED_UNCONFIRMED = "owned_unconfirmed", _("Owned — unconfirmed")
        THIRD_PARTY = "third_party", _("Third party")
        NOT_OURS = "not_ours", _("Not ours")

    class Source(models.TextChoices):
        CT = "ct", _("Certificate Transparency")
        PASSIVE_DNS = "passive_dns", _("Passive DNS")

    host = models.CharField(max_length=255, db_index=True)
    classification = models.CharField(
        max_length=20,
        choices=Classification.choices,
        default=Classification.OWNED_UNCONFIRMED,
    )
    source = models.CharField(max_length=12, choices=Source.choices)
    first_seen = models.DateTimeField(default=timezone.now)
    last_seen = models.DateTimeField(default=timezone.now)
    ip = models.CharField(max_length=45, blank=True)
    cert_issuer = models.CharField(max_length=160, blank=True)
    cert_expiry = models.DateTimeField(null=True, blank=True)
    #: A CNAME pointing at a deprovisioned service is the subdomain-takeover
    #: signal; kept so the risk can be raised as a finding.
    cname_target = models.CharField(max_length=255, blank=True)
    resolves = models.BooleanField(default=True)
    classified_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta(TenantScopedModel.Meta):
        ordering = ["host"]
        constraints = [
            models.UniqueConstraint(fields=["tenant", "host"], name="uniq_tenant_discovered_host")
        ]

    def __str__(self) -> str:
        return self.host


class ScheduleOverride(UUIDModel):
    """Per-asset-type cadence for one tenant (FR-SCH-02, middle tier).

    The resolution order is asset override → tenant+asset-type → tenant
    default → package minimum. This table is the second of those four; the
    first lives on :class:`Asset`, the third on the tenant and the fourth in
    the package limits.
    """

    tenant = models.ForeignKey(
        "tenancy.Tenant", on_delete=models.CASCADE, related_name="schedule_overrides"
    )
    asset_type = models.CharField(max_length=20, choices=AssetType.choices)
    cadence = models.CharField(max_length=20, choices=Cadence.choices)
    updated_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "asset_type"], name="uniq_tenant_asset_type_cadence"
            )
        ]

    def __str__(self) -> str:
        return f"{self.asset_type} every {self.cadence}"
