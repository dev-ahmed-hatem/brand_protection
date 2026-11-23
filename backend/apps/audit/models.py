"""The audit trail — "the evidentiary backbone" (SOW §14).

Three properties have to hold at once, and each one constrains the design:

FR-AUD-02, append-only at the database level. In production, a trigger rejects
UPDATE and DELETE and the privileges are revoked from the application role;
the Python guards in :class:`AppendOnlyModel` are the portable equivalent and
the better error message. The specification is explicit that application
convention is not sufficient, so the trigger is not optional — see the
``enforce_append_only`` operations in this app's migrations.

FR-AUD-04, a per-tenant hash chain. Each record hashes its own content
together with its predecessor's hash, so removing or editing a row anywhere in
the chain breaks verification for every row after it. Deleting the *last* row
is the one modification a chain cannot detect by itself, which is why
:class:`AuditChain` separately persists the head index and hash: a truncated
chain shows up as a head that no longer matches the rows.

FR-AUD-05, automated actions distinguishable from human ones. ``decision``
carries ``acted_on_timeout`` where a hold timer fired, and it is a separate
column rather than a string inside ``action``, so the distinction survives
filtering and cannot be lost to a formatting change.
"""

from __future__ import annotations

from django.db import models
from django.utils import timezone

from apps.common.enums import ActorKind, AuditCategory, AuditDecision, Role
from apps.common.models import AppendOnlyModel, UUIDModel


class AuditChain(models.Model):
    """The head of one hash chain.

    One row per tenant, plus one row with a null tenant for operator-level
    events that belong to no tenant (a platform setting change, a failed
    sign-in). Updated in step with each append under a row lock, so two
    concurrent writers cannot both claim the same chain index.

    This table is *not* append-only: it is the moving head, and the history it
    summarises lives in :class:`AuditEvent`.
    """

    tenant = models.OneToOneField(
        "tenancy.Tenant",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="audit_chain",
    )
    #: Discriminator that lets the null-tenant chain take part in a unique
    #: constraint; PostgreSQL and SQLite both treat NULLs as distinct in a
    #: unique index, so a bare OneToOne would permit several global chains.
    scope_key = models.CharField(max_length=64, unique=True)
    head_index = models.PositiveBigIntegerField(default=0)
    head_hash = models.CharField(max_length=64, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    GLOBAL_SCOPE = "__operator__"

    class Meta:
        verbose_name = "audit chain"

    def __str__(self) -> str:
        return f"chain({self.scope_key}) at {self.head_index}"


class AuditEvent(UUIDModel, AppendOnlyModel):
    """One recorded action. Never updated, never deleted."""

    # ── Actor (FR-AUD-03) ─────────────────────────────────────────────────
    actor_type = models.CharField(max_length=10, choices=ActorKind.choices)
    actor_id = models.CharField(max_length=64, blank=True)
    #: Denormalised on purpose. An audit row must remain readable after the
    #: user it refers to is renamed or deleted, so the label is captured as it
    #: was at the time rather than joined at read time.
    actor_label = models.CharField(max_length=200)
    actor_label_ar = models.CharField(max_length=200, blank=True)
    actor_role = models.CharField(max_length=20, choices=Role.choices, blank=True)

    # ── Subject ───────────────────────────────────────────────────────────
    tenant = models.ForeignKey(
        "tenancy.Tenant",
        on_delete=models.DO_NOTHING,
        null=True,
        blank=True,
        db_constraint=False,
        related_name="audit_events",
    )
    category = models.CharField(max_length=16, choices=AuditCategory.choices, db_index=True)
    action = models.CharField(max_length=80, db_index=True)
    action_ar = models.CharField(max_length=120, blank=True)
    object_type = models.CharField(max_length=40)
    object_id = models.CharField(max_length=64, db_index=True)

    # ── Change ────────────────────────────────────────────────────────────
    #: Rendered exactly as recorded; the audit log never re-formats a stored
    #: value, which is why these are text rather than typed columns.
    before = models.TextField(blank=True)
    after = models.TextField(blank=True)
    detail = models.JSONField(null=True, blank=True)

    #: FR-AUD-05. Null where the distinction does not apply.
    decision = models.CharField(max_length=20, choices=AuditDecision.choices, blank=True)

    # ── Provenance ────────────────────────────────────────────────────────
    correlation_id = models.CharField(max_length=64, db_index=True)
    source_ip = models.GenericIPAddressField(null=True, blank=True)
    occurred_at = models.DateTimeField(default=timezone.now, db_index=True)

    # ── Chain (FR-AUD-04) ─────────────────────────────────────────────────
    chain_scope = models.CharField(max_length=64, db_index=True)
    chain_index = models.PositiveBigIntegerField()
    prev_hash = models.CharField(max_length=64, blank=True)
    sha256 = models.CharField(max_length=64)

    class Meta:
        ordering = ["-occurred_at", "-chain_index"]
        indexes = [
            models.Index(fields=["tenant", "-occurred_at"]),
            models.Index(fields=["category", "-occurred_at"]),
            models.Index(fields=["chain_scope", "chain_index"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["chain_scope", "chain_index"], name="uniq_audit_chain_position"
            )
        ]

    def __str__(self) -> str:
        return f"{self.occurred_at:%Y-%m-%d %H:%M} {self.action} by {self.actor_label}"

    def canonical_payload(self) -> str:
        """The exact string that was hashed.

        Field order is fixed and every value is included verbatim. Changing
        this function invalidates every chain ever written, so it is versioned
        by the ``v1`` prefix rather than edited in place.
        """
        parts = [
            "v1",
            self.actor_type,
            self.actor_id or "",
            self.actor_label,
            self.actor_role or "",
            str(self.tenant_id or ""),
            self.category,
            self.action,
            self.object_type,
            self.object_id,
            self.before,
            self.after,
            self.decision or "",
            self.correlation_id,
            str(self.source_ip or ""),
            self.occurred_at.isoformat(),
            str(self.chain_index),
        ]
        # Unit separator: cannot occur in any of the above, so no combination
        # of field values can imitate a different set of fields.
        return "\x1f".join(parts)


class IntegrityRun(UUIDModel):
    """FR-AUD-06 — a recorded integrity verification sweep.

    Holds the counts a compliance reviewer asks for and a signature over the
    result, so the report can be shown to have come from this platform at that
    time rather than being a screenshot of a number.
    """

    ran_at = models.DateTimeField(default=timezone.now, db_index=True)
    next_due_at = models.DateTimeField(null=True, blank=True)
    evidence_objects = models.PositiveBigIntegerField(default=0)
    audit_records = models.PositiveBigIntegerField(default=0)
    chains = models.PositiveIntegerField(default=0)
    mismatches = models.PositiveIntegerField(default=0)
    #: Per-chain and per-object findings, so a non-zero mismatch count is
    #: actionable rather than merely alarming.
    findings = models.JSONField(default=list, blank=True)
    signed_report_sha = models.CharField(max_length=64, blank=True)
    duration_seconds = models.FloatField(default=0.0)

    class Meta:
        ordering = ["-ran_at"]

    @property
    def passed(self) -> bool:
        return self.mismatches == 0

    def __str__(self) -> str:
        verdict = "clean" if self.passed else f"{self.mismatches} mismatch(es)"
        return f"integrity {self.ran_at:%Y-%m-%d} — {verdict}"
