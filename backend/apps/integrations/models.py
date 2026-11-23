"""API keys, webhooks, CEF output and external dependency health.

Two things here are security-load-bearing:

``ApiKey`` stores only a keyed hash and a display prefix. The secret is shown
once at creation and never again, so the table does not hand an attacker a
working credential for every tenant (FR-API-03).

``WebhookEndpoint`` stores its signing secret encrypted and exposes only a
prefix. Deliveries are signed over a timestamp and the body, so a captured
delivery cannot be replayed indefinitely (FR-API-05, AC-M3-09).

``Integration`` exists for a narrower reason worth stating: FR-API-07 wants an
operator to be able to tell "nothing to report" from "nothing arriving". A
connector that has been quiet for six hours is fine if it has no quota and
broken if it does, so the health row carries the last success, the last error
and the quota position rather than a single status word.
"""

from __future__ import annotations

from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.common.enums import Milestone, WebhookEvent
from apps.common.models import TenantScopedModel, TimestampedModel, UUIDModel


class ApiKey(TenantScopedModel):
    """A per-tenant machine credential (FR-API-03)."""

    class Status(models.TextChoices):
        ACTIVE = "active", _("Active")
        REVOKED = "revoked", _("Revoked")
        EXPIRED = "expired", _("Expired")

    label = models.CharField(max_length=120)
    #: First characters of the key, enough to identify it in a log.
    prefix = models.CharField(max_length=12, db_index=True)
    key_fingerprint = models.CharField(max_length=64, unique=True)

    scopes = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)

    created_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    last_used_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    #: FR-API-04 — requests per minute.
    rate_limit_per_min = models.PositiveIntegerField(default=120)

    class Meta(TenantScopedModel.Meta):
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["tenant", "status"])]

    def __str__(self) -> str:
        return f"{self.label} ({self.prefix}…)"

    @property
    def usable(self) -> bool:
        if self.status != self.Status.ACTIVE:
            return False
        return not (self.expires_at and self.expires_at <= timezone.now())

    def has_scope(self, scope: str) -> bool:
        return scope in (self.scopes or [])


class WebhookEndpoint(TenantScopedModel):
    """FR-API-05 — a signed outbound webhook destination."""

    class Status(models.TextChoices):
        ACTIVE = "active", _("Active")
        PAUSED = "paused", _("Paused")
        #: Distinct from paused: paused is a choice, failing is a condition.
        FAILING = "failing", _("Failing")

    url = models.URLField(max_length=500)
    events = models.JSONField(default=list, blank=True)
    secret_encrypted = models.TextField(blank=True)
    secret_prefix = models.CharField(max_length=12, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)

    created_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    last_delivery_at = models.DateTimeField(null=True, blank=True)

    #: Rolling 24h counters. What separates a quiet endpoint from a broken one.
    delivered_24h = models.PositiveIntegerField(default=0)
    failed_24h = models.PositiveIntegerField(default=0)
    consecutive_failures = models.PositiveIntegerField(default=0)

    class Meta(TenantScopedModel.Meta):
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.url

    def subscribes_to(self, event: str) -> bool:
        return event in (self.events or [])


class WebhookDelivery(TenantScopedModel):
    """One attempt at one delivery.

    Attempts are rows rather than a counter, because "it failed five times
    with a 502 and then succeeded" and "it failed once with a 401" need
    different responses, and a counter cannot tell them apart.
    """

    class Outcome(models.TextChoices):
        DELIVERED = "delivered", _("Delivered")
        RETRYING = "retrying", _("Retrying")
        FAILED = "failed", _("Failed")

    endpoint = models.ForeignKey(
        WebhookEndpoint, on_delete=models.CASCADE, related_name="deliveries"
    )
    event = models.CharField(max_length=40, choices=WebhookEvent.choices, db_index=True)
    object_id = models.CharField(max_length=64)
    payload = models.JSONField(default=dict, blank=True)

    at = models.DateTimeField(default=timezone.now, db_index=True)
    attempt = models.PositiveSmallIntegerField(default=1)
    max_attempts = models.PositiveSmallIntegerField(default=5)

    http_status = models.PositiveSmallIntegerField(null=True, blank=True)
    latency_ms = models.PositiveIntegerField(null=True, blank=True)
    outcome = models.CharField(max_length=10, choices=Outcome.choices)
    error = models.TextField(blank=True)
    error_ar = models.TextField(blank=True)
    next_retry_at = models.DateTimeField(null=True, blank=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ["-at"]
        indexes = [
            models.Index(fields=["endpoint", "-at"]),
            models.Index(fields=["outcome", "next_retry_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.event} → {self.endpoint_id} ({self.outcome})"


class CefTarget(TenantScopedModel):
    """FR-API-06 / D-17 — CEF syslog output to a tenant SIEM."""

    host = models.CharField(max_length=255)
    port = models.PositiveIntegerField(default=514)
    protocol = models.CharField(
        max_length=6, choices=[("udp", "UDP"), ("tcp", "TCP"), ("tls", "TLS")], default="tls"
    )
    is_active = models.BooleanField(default=True)
    last_sent_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True)
    sent_24h = models.PositiveIntegerField(default=0)
    failed_24h = models.PositiveIntegerField(default=0)

    class Meta(TenantScopedModel.Meta):
        ordering = ["host"]

    def __str__(self) -> str:
        return f"{self.host}:{self.port}/{self.protocol}"


class Integration(UUIDModel, TimestampedModel):
    """Health of one configured external dependency (FR-API-07).

    Platform-wide rows with a ``per_tenant`` flag, rather than one row per
    tenant per connector. Most of these are shared infrastructure — a CT log
    is read once for everybody — and the ones that genuinely are per tenant
    (CEF, webhooks) have their own tables above; this row describes the
    connector class and its health.
    """

    class Status(models.TextChoices):
        AVAILABLE = "available", _("Available")
        DEGRADED = "degraded", _("Degraded")
        UNAVAILABLE = "unavailable", _("Unavailable")
        #: Counted separately from unavailable on purpose: an M3 connector
        #: nobody has set up yet is not an outage.
        NOT_CONFIGURED = "not_configured", _("Not configured")

    class Category(models.TextChoices):
        COLLECTION = "collection", _("Collection")
        ENRICHMENT = "enrichment", _("Enrichment")
        SOCIAL = "social", _("Social")
        MAIL = "mail", _("Mail")
        AI = "ai", _("AI")
        OUTBOUND = "outbound", _("Outbound")
        IDENTITY = "identity", _("Identity")

    slug = models.SlugField(max_length=60, unique=True)
    name = models.CharField(max_length=120)
    name_ar = models.CharField(max_length=120, blank=True)
    category = models.CharField(max_length=12, choices=Category.choices)

    #: What stops working when this is down, in operational terms. Written for
    #: an operator at 3am, not for a developer.
    dependency = models.CharField(max_length=255)
    dependency_ar = models.CharField(max_length=255, blank=True)

    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.NOT_CONFIGURED
    )
    auth_kind = models.CharField(
        max_length=16,
        choices=[
            ("api_key", "API key"),
            ("oauth_app", "OAuth app"),
            ("service_account", "Service account"),
            ("oidc", "OIDC"),
            ("none", "None"),
        ],
        default="none",
    )

    rate_limit_used = models.PositiveIntegerField(default=0)
    rate_limit_total = models.PositiveIntegerField(null=True, blank=True)
    rate_limit_window = models.CharField(max_length=20, blank=True)
    rate_limit_resets_at = models.DateTimeField(null=True, blank=True)

    retries_24h = models.PositiveIntegerField(default=0)
    last_success_at = models.DateTimeField(null=True, blank=True)
    last_error_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True)
    last_error_ar = models.TextField(blank=True)

    milestone = models.CharField(max_length=2, choices=Milestone.choices, default=Milestone.M1)
    per_tenant = models.BooleanField(default=False)
    #: Which adapter implementation is in force. While the real providers are
    #: unbuilt this says so, which is what stops a green dashboard implying a
    #: live integration.
    adapter_path = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["category", "name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.status})"

    @property
    def has_quota(self) -> bool:
        return self.rate_limit_total is not None
