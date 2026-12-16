"""Report templates, versions, instances and data exports.

The versioning here exists to satisfy one acceptance criterion precisely
(AC-M1-07): a second generation of the same report produces a new version, and
the first remains retrievable and unaltered. So:

* ``ReportTemplate`` is the editable thing an operator_admin works with.
* ``ReportTemplateVersion`` is an immutable snapshot of its HTML and section
  list. A rendered report points at the version, not the template, which is
  what keeps last quarter's report rendering the way it did last quarter after
  someone reworks the template.
* ``ReportInstance`` is one named report for one period, and re-generating it
  supersedes rather than replaces: ``version_number`` increments and
  ``superseded_by`` chains the old one forward.

``content_hash`` is over the rendered output, so a stored report can be shown
to be the one that was issued.
"""

from __future__ import annotations

from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.common.enums import Locale, ReportMode
from apps.common.models import TenantScopedModel, TimestampedModel, UUIDModel


class ReportTemplate(UUIDModel, TimestampedModel):
    """FR-ADM-04 / FR-REP-04 — edited in-app, no developer involved."""

    class Status(models.TextChoices):
        DRAFT = "draft", _("Draft")
        PUBLISHED = "published", _("Published")

    name = models.CharField(max_length=160)
    name_ar = models.CharField(max_length=160, blank=True)
    mode = models.CharField(
        max_length=20,
        choices=[*ReportMode.choices, ("both", _("Both modes"))],
        default="both",
    )
    languages = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    #: Tenants this template is assigned to; empty means unassigned.
    assigned_tenants = models.ManyToManyField(
        "tenancy.Tenant", blank=True, related_name="report_templates"
    )
    updated_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["-status", "name"]

    def __str__(self) -> str:
        return self.name

    @property
    def current_version(self) -> ReportTemplateVersion | None:
        return self.versions.order_by("-version").first()


class ReportTemplateVersion(UUIDModel):
    """An immutable snapshot of a template.

    HTML plus Jinja2 (D-10), rendered to PDF by Chromium. The section list is
    stored alongside because some sections are locked — a report that lets an
    operator remove the evidence manifest is not one a client can rely on.
    """

    template = models.ForeignKey(
        ReportTemplate, on_delete=models.CASCADE, related_name="versions"
    )
    version = models.PositiveIntegerField(default=1)
    #: Displayed as e.g. "2.1"; the integer above is what orders them.
    label = models.CharField(max_length=20, blank=True)

    html_en = models.TextField(blank=True)
    html_ar = models.TextField(blank=True)
    #: [{id, label, labelAr, included, locked}]
    sections = models.JSONField(default=list, blank=True)

    created_at = models.DateTimeField(default=timezone.now)
    created_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-version"]
        constraints = [
            models.UniqueConstraint(
                fields=["template", "version"], name="uniq_template_version"
            )
        ]

    def __str__(self) -> str:
        return f"{self.template.name} v{self.label or self.version}"

    def save(self, *args: object, **kwargs: object) -> None:
        if not self._state.adding:
            raise PermissionError(
                "A template version is immutable; edit the template and "
                "publish a new version instead (AC-M1-07)."
            )
        super().save(*args, **kwargs)  # type: ignore[arg-type]


class ReportInstance(TenantScopedModel):
    """One generated report."""

    class Status(models.TextChoices):
        GENERATING = "generating", _("Generating")
        ISSUED = "issued", _("Issued")
        SUPERSEDED = "superseded", _("Superseded")
        FAILED = "failed", _("Failed")

    name = models.CharField(max_length=200)
    period_start = models.DateField()
    period_end = models.DateField()
    mode = models.CharField(max_length=20, choices=ReportMode.choices)
    language = models.CharField(max_length=2, choices=Locale.choices, default=Locale.EN)

    template_version = models.ForeignKey(
        ReportTemplateVersion,
        on_delete=models.PROTECT,
        related_name="instances",
        null=True,
        blank=True,
    )
    version_number = models.PositiveIntegerField(default=1)
    superseded_by = models.ForeignKey(
        "self", on_delete=models.SET_NULL, null=True, blank=True, related_name="supersedes"
    )

    status = models.CharField(max_length=12, choices=Status.choices, default=Status.GENERATING)
    progress = models.PositiveSmallIntegerField(default=0)

    generated_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    generated_at = models.DateTimeField(default=timezone.now, db_index=True)
    issued_at = models.DateTimeField(null=True, blank=True)

    #: Hash over the rendered PDF bytes.
    content_hash = models.CharField(max_length=64, blank=True)
    pages = models.PositiveIntegerField(default=0)
    #: Case ids the report covers, frozen at generation, so a reissue can be
    #: compared against the original rather than re-queried into a different
    #: answer.
    covered_case_ids = models.JSONField(default=list, blank=True)
    #: Verification result for every evidence object cited (FR-CAP-03).
    evidence_verified = models.BooleanField(default=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ["-generated_at"]
        indexes = [models.Index(fields=["tenant", "-generated_at"])]

    def __str__(self) -> str:
        return f"{self.name} v{self.version_number}"

    @property
    def formats(self) -> list[str]:
        return sorted({a.fmt for a in self.artifacts.all()})


class ReportArtifact(TenantScopedModel):
    """One output file of one report instance."""

    class Format(models.TextChoices):
        PDF = "pdf", "PDF"
        CSV = "csv", "CSV"
        XLSX = "xlsx", "XLSX"

    instance = models.ForeignKey(
        ReportInstance, on_delete=models.CASCADE, related_name="artifacts"
    )
    fmt = models.CharField(max_length=6, choices=Format.choices)
    #: What the stored bytes actually are, which is not always what ``fmt``
    #: says. PDF rendering degrades to storing the HTML under the ``pdf``
    #: format when no browser is available
    #: (:func:`apps.reporting.services._render_pdf`), and that fallback is only
    #: honest if the type travels with the bytes — served as ``application/pdf``
    #: a reader is handed markup labelled as a document. Blank on rows written
    #: before this field existed; readers fall back to the format's usual type.
    content_type = models.CharField(max_length=100, blank=True)
    storage_path = models.CharField(max_length=500, blank=True)
    byte_size = models.PositiveBigIntegerField(default=0)
    sha256 = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta(TenantScopedModel.Meta):
        ordering = ["fmt"]
        constraints = [
            models.UniqueConstraint(fields=["instance", "fmt"], name="uniq_instance_format")
        ]

    def __str__(self) -> str:
        return f"{self.instance.name}.{self.fmt}"


class ExportJob(TenantScopedModel):
    """FR-FDB-03/04 — an asynchronous findings export with a expiring link."""

    class Status(models.TextChoices):
        QUEUED = "queued", _("Queued")
        RUNNING = "running", _("Running")
        READY = "ready", _("Ready")
        EXPIRED = "expired", _("Expired")
        FAILED = "failed", _("Failed")

    class Kind(models.TextChoices):
        DETAILED = "detailed", _("Detailed")
        SUMMARY = "summary", _("Summary")

    class Format(models.TextChoices):
        CSV = "csv", "CSV"
        XLSX = "xlsx", "XLSX"
        JSON = "json", "JSON"

    kind = models.CharField(max_length=12, choices=Kind.choices)
    fmt = models.CharField(max_length=6, choices=Format.choices)
    #: The filter that produced it, so an export can be reproduced and so a
    #: data-access audit record can say what was taken, not merely that
    #: something was.
    filters = models.JSONField(default=dict, blank=True)

    requested_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, related_name="export_jobs"
    )
    requested_at = models.DateTimeField(default=timezone.now, db_index=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.QUEUED)
    progress = models.PositiveSmallIntegerField(default=0)

    rows = models.PositiveIntegerField(null=True, blank=True)
    storage_path = models.CharField(max_length=500, blank=True)
    sha256 = models.CharField(max_length=64, blank=True)
    #: Download links are time-limited (FR-FDB-04).
    expires_at = models.DateTimeField(null=True, blank=True)
    error = models.TextField(blank=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ["-requested_at"]
        indexes = [models.Index(fields=["tenant", "-requested_at"])]

    def __str__(self) -> str:
        return f"export {self.kind}.{self.fmt} ({self.status})"

    @property
    def downloadable(self) -> bool:
        return self.status == self.Status.READY and (
            self.expires_at is None or self.expires_at > timezone.now()
        )
