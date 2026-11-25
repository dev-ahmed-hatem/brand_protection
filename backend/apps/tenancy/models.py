"""Tenants, packages, quotas and per-tenant keys.

Package limits are rows, not constants (FR-QTA-01). That is the difference
between an operator_admin granting a client twenty more domains from the admin
console and a developer shipping a release to do it, and AC-M1-01 requires the
former. The same reason drives :class:`PackageOverride` being a table rather
than a mutable column: FR-QTA-03 wants the change history, and a history you
derive from an audit log after the fact is one you cannot show in a quota
screen.
"""

from __future__ import annotations

from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.common.enums import Cadence, Locale, PackageTier, TenantLifecycle, TimeoutPolicy
from apps.common.models import TimestampedModel, UUIDModel


class LimitName(models.TextChoices):
    """The limits a package defines. Mirrors QuotaLimit.key on the frontend."""

    DOMAINS = "domains", _("Monitored domains and brand keywords")
    HANDLES = "handles", _("Social handles and brand terms")
    TAKEDOWNS = "takedowns", _("Included takedown requests per month")
    INTERVAL = "interval", _("Minimum scan interval")


#: Sentinel for an unlimited numeric limit. Stored as a string like every
#: other limit value, because `interval` is a cadence name and the table holds
#: one value column for all of them (FR-QTA-01).
UNLIMITED = "unlimited"


class Package(UUIDModel, TimestampedModel):
    tier = models.CharField(max_length=20, choices=PackageTier.choices, unique=True)
    name = models.CharField(max_length=80)
    name_ar = models.CharField(max_length=80)
    #: Advertised but not delivered in this engagement (RISK-04). Held as
    #: data so the admin console can show a package honestly rather than
    #: implying a capability the platform does not have yet.
    roadmap_features = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    def limit(self, name: str) -> str | None:
        row = self.limits.filter(limit_name=name).first()
        return row.limit_value if row else None


class PackageLimit(UUIDModel):
    package = models.ForeignKey(Package, on_delete=models.CASCADE, related_name="limits")
    limit_name = models.CharField(max_length=40, choices=LimitName.choices)
    #: One text column for every limit. Numeric limits hold digits or
    #: ``unlimited``; ``interval`` holds a cadence name.
    limit_value = models.CharField(max_length=40)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["package", "limit_name"], name="uniq_package_limit"
            )
        ]
        ordering = ["package", "limit_name"]

    def __str__(self) -> str:
        return f"{self.package.tier}.{self.limit_name}={self.limit_value}"


class Tenant(UUIDModel, TimestampedModel):
    """A protected brand. The root of every isolation decision in the system."""

    name = models.CharField(max_length=160)
    name_ar = models.CharField(max_length=160)
    short_name = models.CharField(max_length=40)
    sector = models.CharField(max_length=80)
    sector_ar = models.CharField(max_length=80)

    package = models.ForeignKey(Package, on_delete=models.PROTECT, related_name="tenants")
    lifecycle = models.CharField(
        max_length=20, choices=TenantLifecycle.choices, default=TenantLifecycle.ONBOARDING
    )

    #: Two-letter mark and accent colour, used in place of a logo file so the
    #: console can identify a tenant without an upload having happened yet.
    mark = models.CharField(max_length=4)
    accent = models.CharField(max_length=24, default="#3f6cb4")

    default_cadence = models.CharField(
        max_length=20, choices=Cadence.choices, default=Cadence.DAILY
    )

    # ── Policy (FR-RBAC-01, FR-ESC-03, FR-ESC-05) ─────────────────────────
    four_eyes_required = models.BooleanField(default=True)

    #: Whether this client compels a second factor on its own portal users.
    #:
    #: A FLOOR, not a switch. Raising it forces every user in the tenant to
    #: enrol; lowering it does not disable anybody's second factor, it only
    #: returns the choice to each user. The deployment-wide
    #: ``MFA_TENANT_REQUIRED`` sits above it and cannot be lowered from here,
    #: which is the point of having both: the operator sets the floor for
    #: everyone, and a client who wants more than the floor can have it
    #: without the operator editing settings for one account.
    mfa_required = models.BooleanField(default=False)
    hold_minutes = models.PositiveIntegerField(default=30)
    timeout_policy = models.CharField(
        max_length=24, choices=TimeoutPolicy.choices, default=TimeoutPolicy.HOLD_INDEFINITELY
    )

    # ── Locale and retention ──────────────────────────────────────────────
    locale = models.CharField(max_length=2, choices=Locale.choices, default=Locale.EN)
    timezone = models.CharField(max_length=64, default="Asia/Riyadh")
    retention_years = models.PositiveSmallIntegerField(default=7)

    class Meta:
        ordering = ["name"]
        indexes = [models.Index(fields=["lifecycle"])]

    def __str__(self) -> str:
        return self.name

    # ── Derived state ─────────────────────────────────────────────────────

    @property
    def is_scanning(self) -> bool:
        """FR-TEN-05 — scans stop at ``suspended`` and beyond."""
        return self.lifecycle in {TenantLifecycle.ONBOARDING, TenantLifecycle.ACTIVE}

    @property
    def brand_seed(self) -> BrandAuthorisation | None:
        return self.brand_authorisations.order_by("-effective_from").first()

    def may_submit_takedowns(self) -> bool:
        """FR-TEN-06 — a valid brand-seed authorisation gates submission."""
        seed = self.brand_seed
        return bool(seed and seed.is_valid())


class BrandAuthorisation(UUIDModel, TimestampedModel):
    """FR-TEN-06 — written authority to act on a brand owner's behalf.

    Takedown submission is blocked without a valid record. Modelled as its own
    table with dates rather than a flag on the tenant, because the question
    asked at submission time is "was this authorised *on this date*", and a
    boolean cannot answer that after it expires.
    """

    tenant = models.ForeignKey(
        Tenant, on_delete=models.CASCADE, related_name="brand_authorisations"
    )
    authorising_party = models.CharField(max_length=160)
    authorising_party_ar = models.CharField(max_length=160, blank=True)
    document_name = models.CharField(max_length=255)
    document_sha256 = models.CharField(max_length=64, blank=True)
    effective_from = models.DateField()
    expires_at = models.DateField(null=True, blank=True)
    recorded_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["-effective_from"]

    def is_valid(self, *, on: object = None) -> bool:
        today = on or timezone.localdate()
        if self.effective_from > today:  # type: ignore[operator]
            return False
        return not (self.expires_at and self.expires_at < today)  # type: ignore[operator]

    def __str__(self) -> str:
        return f"{self.tenant.short_name} ← {self.authorising_party}"


class PackageOverride(UUIDModel):
    """FR-QTA-02/03 — a custom quota, with its own change history.

    Rows are never updated. Changing an override writes another row, so the
    quota screen can show who moved a limit, from what, to what and why,
    which is what FR-QTA-03 asks for.
    """

    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name="overrides")
    limit_name = models.CharField(max_length=40, choices=LimitName.choices)
    old_value = models.CharField(max_length=40, blank=True)
    new_value = models.CharField(max_length=40)
    reason = models.TextField()
    reason_ar = models.TextField(blank=True)
    changed_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, related_name="+"
    )
    changed_at = models.DateTimeField(default=timezone.now, db_index=True)

    #: Strictly increasing per (tenant, limit_name), assigned by the service.
    #:
    #: Timestamps are not sufficient to order this history. The clock has
    #: coarser granularity than a transaction on some platforms, so two
    #: overrides applied in quick succession can share a ``changed_at`` — and
    #: then "what did this change from?" has two equally valid answers and the
    #: quota screen shows whichever the database happened to return. An
    #: explicit sequence removes the ambiguity.
    sequence = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["-sequence", "-changed_at"]
        indexes = [
            models.Index(fields=["tenant", "limit_name", "-sequence"]),
            models.Index(fields=["tenant", "limit_name", "-changed_at"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "limit_name", "sequence"],
                name="uniq_override_sequence",
            )
        ]

    def __str__(self) -> str:
        return f"{self.tenant.short_name}.{self.limit_name}={self.new_value}"


class TenantKey(UUIDModel):
    """Per-tenant data encryption key, wrapped under the master key.

    ``destroyed_at`` is the crypto-shredding marker (FR-FDB-08): the wrapped
    key material is cleared and the row is kept, so an erasure can be proven
    to have happened rather than merely leaving an absence.
    """

    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name="keys")
    wrapped_dek = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    rotated_at = models.DateTimeField(null=True, blank=True)
    destroyed_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["tenant"],
                condition=models.Q(is_active=True),
                name="uniq_active_tenant_key",
            )
        ]

    @property
    def destroyed(self) -> bool:
        return self.destroyed_at is not None

    def __str__(self) -> str:
        state = "destroyed" if self.destroyed else "active" if self.is_active else "retired"
        return f"key({self.tenant.short_name}, {state})"
