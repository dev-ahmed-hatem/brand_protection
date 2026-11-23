"""Evidence objects and their integrity chain.

FR-CAP-03 requires every object to be hash-verified on read and on inclusion
in a report. That makes three things design constraints rather than features:

* The bytes are immutable once written. Evidence is the product, and a
  product that can be edited after the fact is not evidence.
* Each object hashes together with its predecessor in a per-case chain, so
  removing one object from a case is detectable (not merely altering one).
* The payload is stored inert. FR-CAP-06 is explicit that captured content is
  never rendered as executable content, so a DOM capture is bytes on disk and
  escaped text on a screen — never markup the browser is asked to parse.

Files live under ``<tenant_id>/<yyyy>/<mm>/<evidence_id>`` and are encrypted
with the tenant's data encryption key (FR-TEN-04), which is what makes
destroying that key a genuine erasure.
"""

from __future__ import annotations

from django.db import models
from django.utils import timezone

from apps.common.enums import EvidenceKind
from apps.common.models import TenantScopedModel


class EvidenceObject(TenantScopedModel):
    """One captured artefact. Immutable once written."""

    case = models.ForeignKey(
        "cases.Case", on_delete=models.CASCADE, related_name="evidence_objects"
    )
    finding = models.ForeignKey(
        "detection.Finding",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="evidence_objects",
    )

    kind = models.CharField(max_length=24, choices=EvidenceKind.choices, db_index=True)
    captured_at = models.DateTimeField(default=timezone.now, db_index=True)

    #: Path relative to the evidence root, inside the tenant prefix.
    storage_path = models.CharField(max_length=500, blank=True)
    byte_size = models.PositiveBigIntegerField(default=0)
    content_type = models.CharField(max_length=80, blank=True)

    #: Hash of the *plaintext* bytes, computed before encryption. Verifying
    #: after a decrypt therefore proves the content, not merely the ciphertext.
    sha256 = models.CharField(max_length=64, db_index=True)
    #: Previous object's hash in this case's chain; empty for the first.
    prev_sha256 = models.CharField(max_length=64, blank=True)
    #: Hash of (prev_sha256, sha256) — the chain link itself.
    chain_hash = models.CharField(max_length=64, blank=True)
    chain_index = models.PositiveIntegerField(default=1)

    tenant_key = models.ForeignKey(
        "tenancy.TenantKey",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="evidence_objects",
    )
    #: Which capture agent produced it. Needed to interpret an artefact years
    #: later, and to tell mock-generated demo evidence from a real capture.
    capture_agent_version = models.CharField(max_length=80, blank=True)

    #: Small textual artefacts (headers, RDAP, DNS answers) are kept inline,
    #: encrypted, rather than as one-kilobyte files. Screenshots and HARs go
    #: to the filesystem.
    inline_payload = models.TextField(blank=True)

    note = models.CharField(max_length=255, blank=True)
    note_ar = models.CharField(max_length=255, blank=True)

    #: Result of the most recent verification, cached so a case screen does
    #: not re-hash every object on every render. The authoritative check is
    #: always a fresh one, which report generation performs.
    last_verified_at = models.DateTimeField(null=True, blank=True)
    last_verify_ok = models.BooleanField(default=True)

    #: FR-CAP-07 — older evidence is tiered to the offsite store with a local
    #: stub. Set when the bytes are no longer local.
    tiered_at = models.DateTimeField(null=True, blank=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ["chain_index"]
        indexes = [
            models.Index(fields=["case", "chain_index"]),
            models.Index(fields=["tenant", "-captured_at"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["case", "chain_index"], name="uniq_case_evidence_position"
            )
        ]

    def __str__(self) -> str:
        return f"{self.kind} #{self.chain_index} ({self.sha256[:12]})"

    def save(self, *args: object, **kwargs: object) -> None:
        """Permit metadata updates, refuse content changes.

        Verification results and tiering state legitimately change after the
        fact. The hashes, the path and the bytes do not — so an attempt to
        rewrite those is refused here rather than being caught much later by
        an integrity sweep that can no longer say what the content used to be.
        """
        if not self._state.adding:
            mutable = {
                "last_verified_at",
                "last_verify_ok",
                "tiered_at",
                "note",
                "note_ar",
                "updated_at",
            }
            fields = kwargs.get("update_fields")
            if fields is None or not set(fields).issubset(mutable):
                raise PermissionError(
                    "Evidence content is immutable once written (FR-CAP-03). "
                    f"Only {sorted(mutable)} may be updated."
                )
        super().save(*args, **kwargs)  # type: ignore[arg-type]

    def delete(self, *args: object, **kwargs: object) -> None:
        raise PermissionError(
            "Evidence objects are never deleted individually; retention is "
            "applied per tenant and recorded (FR-FDB-07)."
        )


class EvidenceChain(models.Model):
    """Head of one case's evidence chain.

    The same reasoning as the audit chain: a chain alone cannot detect that
    objects were removed from the *end*, so the head index and hash are
    persisted separately and compared during verification.
    """

    case = models.OneToOneField(
        "cases.Case", on_delete=models.CASCADE, related_name="evidence_chain"
    )
    head_index = models.PositiveIntegerField(default=0)
    head_hash = models.CharField(max_length=64, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"evidence chain for case {self.case_id} at {self.head_index}"
