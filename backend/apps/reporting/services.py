"""Report generation, versioning and data export.

The versioning rule is AC-M1-07: a second generation of the same report
produces a new version, and the first remains retrievable and unaltered. So
:func:`generate` never updates an issued instance — it creates a new one and
marks the old one ``superseded``, chaining them with ``superseded_by``.

Rendering is HTML → PDF through the capture adapter's browser (ADR-005, where
Playwright serves double duty as the renderer, which is what makes Arabic RTL
reports practical). A capture adapter that cannot render — the mock, or a
deployment with no browser installed — falls back to storing the HTML under
the pdf format with its own content type, so a demo still exercises
versioning, hashing, evidence verification and distribution end to end.
"""

from __future__ import annotations

import csv
import io
import json
import logging
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.common import crypto
from apps.common.context import current_principal
from apps.common.enums import OPEN_STATES, SEVERITY_ORDER, CaseState, ReportMode
from apps.common.errors import Conflict, NotFound, ValidationFailed

from .brand import lockup
from .models import (
    ExportJob,
    ReportArtifact,
    ReportInstance,
    ReportTemplate,
    ReportTemplateVersion,
)

logger = logging.getLogger(__name__)

#: Sections a template may contain. `locked` sections cannot be removed: a
#: report that lets an operator drop the evidence manifest or the methodology
#: note is not one a client can rely on, and FR-REP requires both.
DEFAULT_SECTIONS: list[dict[str, Any]] = [
    {"id": "cover", "label": "Cover", "labelAr": "الغلاف", "included": True, "locked": True},
    {"id": "summary", "label": "Executive summary", "labelAr": "الملخص التنفيذي",
     "included": True, "locked": False},
    {"id": "metrics", "label": "Key metrics", "labelAr": "المؤشرات الرئيسية",
     "included": True, "locked": False},
    {"id": "severity_mix", "label": "Severity distribution", "labelAr": "توزيع الخطورة",
     "included": True, "locked": False},
    {"id": "findings", "label": "Findings detail", "labelAr": "تفاصيل النتائج",
     "included": True, "locked": False},
    {"id": "takedowns", "label": "Takedown activity", "labelAr": "نشاط الإزالة",
     "included": True, "locked": False},
    {"id": "evidence", "label": "Evidence manifest", "labelAr": "بيان الأدلة",
     "included": True, "locked": True},
    {"id": "methodology", "label": "Methodology and limitations",
     "labelAr": "المنهجية والقيود", "included": True, "locked": True},
]


# ── Templates (FR-ADM-04, FR-REP-04) ──────────────────────────────────────


def create_template(
    *, name: str, name_ar: str = "", mode: str = "both",
    languages: list[str] | None = None,
) -> ReportTemplate:
    from apps.accounts.permissions import require

    require("report_template.edit")

    principal = current_principal()
    template = ReportTemplate.objects.create(
        name=name,
        name_ar=name_ar,
        mode=mode,
        languages=languages or ["en", "ar"],
        updated_by_id=principal.actor_id if principal.actor_type == "user" else None,
    )
    publish_version(template, sections=DEFAULT_SECTIONS, label="1.0")

    from apps.audit.services import record

    record(
        category="config",
        action="report_template.created",
        action_ar="إنشاء قالب تقرير",
        object_type="report_template",
        object_id=str(template.pk),
        after=name,
    )
    return template


def publish_version(
    template: ReportTemplate,
    *,
    sections: list[dict[str, Any]] | None = None,
    html_en: str = "",
    html_ar: str = "",
    label: str = "",
    notes: str = "",
) -> ReportTemplateVersion:
    """Publish a new immutable version of a template.

    Locked sections are forced back on before the version is written, so a
    template cannot be published with the evidence manifest removed — the
    check is here rather than in the UI because a management command or an API
    client would otherwise bypass it.
    """
    from apps.accounts.permissions import require

    require("report_template.edit")

    current = template.current_version
    next_number = (current.version + 1) if current else 1

    resolved = sections if sections is not None else (
        current.sections if current else DEFAULT_SECTIONS
    )
    locked_ids = {s["id"] for s in DEFAULT_SECTIONS if s.get("locked")}
    resolved = [
        {**section, "included": True} if section.get("id") in locked_ids else section
        for section in resolved
    ]

    principal = current_principal()
    version = ReportTemplateVersion.objects.create(
        template=template,
        version=next_number,
        label=label or f"{next_number}.0",
        html_en=html_en or (current.html_en if current else ""),
        html_ar=html_ar or (current.html_ar if current else ""),
        sections=resolved,
        created_by_id=principal.actor_id if principal.actor_type == "user" else None,
        notes=notes,
    )

    template.status = ReportTemplate.Status.PUBLISHED
    template.updated_by_id = principal.actor_id if principal.actor_type == "user" else None
    template.save(update_fields=["status", "updated_by", "updated_at"])

    from apps.audit.services import record

    record(
        category="config",
        action="report_template.version_published",
        action_ar="نشر إصدار قالب",
        object_type="report_template_version",
        object_id=str(version.pk),
        before=f"v{current.label}" if current else "",
        after=f"v{version.label}",
    )
    return version


def list_templates() -> list[ReportTemplate]:
    """Published first, then by name — the order the frontend declares."""
    rows = list(ReportTemplate.objects.prefetch_related("versions", "assigned_tenants"))
    rows.sort(key=lambda t: (t.status != ReportTemplate.Status.PUBLISHED, t.name.lower()))
    return rows


def assign_template(template: ReportTemplate, tenant_ids: list[str]) -> ReportTemplate:
    """Set the tenants whose reports render against this template.

    Replaces rather than adds, which is what makes *un*-assigning possible
    from the same control that assigns.

    A draft is refused. ``template_for`` only ever picks a published
    template, so assigning a draft would record an intention the generator
    cannot act on — the screen says a draft is not assignable, and this is
    what makes that true of a management command or an API client as well.
    """
    from apps.accounts.permissions import require

    require("report_template.edit")

    if template.status != ReportTemplate.Status.PUBLISHED:
        raise Conflict(
            "A draft template cannot be assigned. Publish a version of it "
            "first; reports can only be rendered from a published version.",
            message_ar="لا يمكن إسناد قالب مسوّدة. انشر إصدارًا منه أولًا؛ "
            "لا تُنشأ التقارير إلا من إصدار منشور.",
        )

    template.assigned_tenants.set(tenant_ids)

    from apps.audit.services import record

    record(
        category="config",
        action="report_template.assigned",
        action_ar="إسناد قالب تقرير",
        object_type="report_template",
        object_id=str(template.pk),
        after=f"{len(tenant_ids)} tenant(s)",
    )
    return template


def template_for(tenant) -> ReportTemplateVersion | None:
    """The version a tenant's reports render against.

    An explicitly assigned template wins; otherwise the first published one,
    so a tenant onboarded before anyone assigned a template still gets a
    report rather than an error.
    """
    assigned = (
        ReportTemplate.objects.filter(
            assigned_tenants=tenant, status=ReportTemplate.Status.PUBLISHED
        )
        .order_by("name")
        .first()
    )
    template = assigned or ReportTemplate.objects.filter(
        status=ReportTemplate.Status.PUBLISHED
    ).order_by("name").first()
    return template.current_version if template else None


# ── Generation (FR-REP, AC-M1-06, AC-M1-07) ───────────────────────────────


@dataclass(slots=True)
class ReportData:
    tenant: Any
    period_start: date
    period_end: date
    cases: list[Any]
    counts: dict[str, int]
    severity_mix: list[dict[str, Any]]
    takedown_pipeline: list[dict[str, Any]]
    median_removal_days: int
    evidence_verified: bool
    evidence_findings: list[dict[str, Any]]
    summary: dict[str, Any] | None = None


def collect(tenant, *, period_start: date, period_end: date) -> ReportData:
    """Gather everything a report needs, and verify the evidence it cites.

    Verification happens at collection, not at render: FR-CAP-03 requires
    every evidence object to be verified on inclusion in a report, and a
    report that cites evidence which no longer verifies must say so rather
    than being issued quietly.
    """
    from apps.cases.services import (
        CaseFilters,
        case_counts,
        list_cases,
        median_time_to_removal,
        severity_mix,
    )
    from apps.evidence.services import verify_for_report
    from apps.takedown.services import pipeline

    cases = list(
        list_cases(CaseFilters(tenant_id=str(tenant.pk))).filter(
            last_seen__date__gte=period_start, last_seen__date__lte=period_end
        )
    )

    verified, findings = verify_for_report([str(c.pk) for c in cases])

    return ReportData(
        tenant=tenant,
        period_start=period_start,
        period_end=period_end,
        cases=cases,
        counts=case_counts(str(tenant.pk)),
        severity_mix=severity_mix(str(tenant.pk)),
        takedown_pipeline=pipeline(str(tenant.pk)),
        median_removal_days=median_time_to_removal(str(tenant.pk)),
        evidence_verified=verified,
        evidence_findings=findings,
    )


@transaction.atomic
def generate(
    tenant,
    *,
    name: str,
    period_start: date,
    period_end: date,
    mode: str = ReportMode.DETAILED,
    language: str = "en",
    use_agent: bool = True,
    formats: list[str] | None = None,
) -> ReportInstance:
    """Generate a report, superseding any previous instance of the same name."""
    from apps.accounts.permissions import require

    require("report.generate")

    if period_end < period_start:
        raise ValidationFailed(
            "The period end cannot be before its start.", field="periodEnd"
        )
    if mode not in ReportMode.values:
        raise ValidationFailed(f"Unknown report mode {mode}", field="mode")

    previous = (
        ReportInstance.objects.for_tenant(str(tenant.pk))
        .filter(name=name, status=ReportInstance.Status.ISSUED)
        .order_by("-version_number")
        .first()
    )

    principal = current_principal()
    data = collect(tenant, period_start=period_start, period_end=period_end)

    if use_agent:
        data.summary = _agent_summary(tenant, data)

    version = template_for(tenant)

    instance = ReportInstance.objects.create(
        tenant=tenant,
        name=name,
        period_start=period_start,
        period_end=period_end,
        mode=mode,
        language=language,
        template_version=version,
        version_number=(previous.version_number + 1) if previous else 1,
        status=ReportInstance.Status.GENERATING,
        progress=0,
        generated_by_id=principal.actor_id if principal.actor_type == "user" else None,
        covered_case_ids=[str(c.pk) for c in data.cases],
        evidence_verified=data.evidence_verified,
    )

    html = render_html(instance, data, version)
    artifacts = _write_artifacts(instance, data, html, formats or ["pdf", "csv", "xlsx"])

    instance.content_hash = crypto.sha256_hex(html)
    instance.pages = max(1, html.count("page-break") + 1)
    instance.status = ReportInstance.Status.ISSUED
    instance.issued_at = timezone.now()
    instance.progress = 100
    instance.save(
        update_fields=[
            "content_hash", "pages", "status", "issued_at", "progress", "updated_at",
        ]
    )

    if previous is not None:
        # AC-M1-07 — the earlier version stays retrievable and unaltered.
        previous.status = ReportInstance.Status.SUPERSEDED
        previous.superseded_by = instance
        previous.save(update_fields=["status", "superseded_by", "updated_at"])

    from apps.audit.services import record

    record(
        category="report",
        action="report.generated",
        action_ar="إصدار تقرير",
        object_type="report_instance",
        object_id=str(instance.pk),
        tenant_id=str(tenant.pk),
        before=f"v{previous.version_number}" if previous else "",
        after=f"v{instance.version_number} ({len(artifacts)} artefact(s))",
        detail={
            "mode": mode,
            "language": language,
            "cases": len(data.cases),
            "contentHash": instance.content_hash,
            "evidenceVerified": data.evidence_verified,
        },
    )
    return instance


def _agent_summary(tenant, data: ReportData) -> dict[str, Any] | None:
    """Ask the reporting agent for a summary, tolerating its absence."""
    from adapters.base import AdapterUnavailable
    from apps.agents.services import run_reporting_summary

    if not data.cases:
        return None
    try:
        result = run_reporting_summary(
            tenant=tenant,
            cases=data.cases,
            period_start=data.period_start,
            period_end=data.period_end,
        )
    except AdapterUnavailable:
        return None
    return result.output if result and result.valid else None


def render_html(
    instance: ReportInstance, data: ReportData, version: ReportTemplateVersion | None
) -> str:
    """Render the report to HTML.

    Written with CSS logical properties and ``dir`` set from the language, not
    with left/right margins — that is what makes the Arabic edition correct
    rather than mirrored by hand (FR-I18N, FR-REP-08). Numerals stay Latin
    (``PlatformSettings.locale.numerals``), because a figure in a compliance
    report has to be comparable across both editions.
    """
    arabic = instance.language == "ar"
    sections = {s["id"]: s for s in (version.sections if version else DEFAULT_SECTIONS)}

    def included(section_id: str) -> bool:
        section = sections.get(section_id)
        return bool(section and section.get("included", True))

    tenant_name = data.tenant.name_ar if arabic and data.tenant.name_ar else data.tenant.name
    parts: list[str] = [
        "<!DOCTYPE html>",
        f'<html lang="{instance.language}" dir="{"rtl" if arabic else "ltr"}">',
        "<head>",
        '<meta charset="utf-8" />',
        f"<title>{_esc(instance.name)} — {_esc(tenant_name)}</title>",
        "<style>",
        _STYLES,
        "</style>",
        "</head>",
        "<body>",
    ]

    if included("cover"):
        parts.append(
            f"""<section class="cover">
  {lockup(arabic=arabic)}
  <p class="eyebrow">{"تقرير حماية العلامة التجارية" if arabic else "Brand Protection Report"}</p>
  <h1>{_esc(instance.name)}</h1>
  <p class="tenant">{_esc(tenant_name)}</p>
  <dl class="meta">
    <dt>{"الفترة" if arabic else "Period"}</dt>
    <dd>{data.period_start} – {data.period_end}</dd>
    <dt>{"النمط" if arabic else "Mode"}</dt>
    <dd>{instance.get_mode_display()}</dd>
    <dt>{"الإصدار" if arabic else "Version"}</dt>
    <dd>{instance.version_number}</dd>
    <dt>{"تاريخ الإصدار" if arabic else "Issued"}</dt>
    <dd>{timezone.now():%Y-%m-%d}</dd>
  </dl>
</section>"""
        )

    if included("summary"):
        summary_text = ""
        if data.summary:
            summary_text = (
                data.summary.get("executiveSummaryAr")
                if arabic
                else data.summary.get("executiveSummary")
            ) or ""
        if not summary_text:
            summary_text = _fallback_summary(data, arabic=arabic)

        parts.append(
            f"""<section class="page-break">
  <h2>{"الملخص التنفيذي" if arabic else "Executive summary"}</h2>
  <p>{_esc(summary_text)}</p>
  {_confirmed_split(data, arabic) if data.summary else ""}
</section>"""
        )

    if included("metrics"):
        parts.append(_metrics_section(data, arabic))

    if included("severity_mix"):
        parts.append(_severity_section(data, arabic))

    if included("takedowns"):
        parts.append(_takedown_section(data, arabic))

    if included("findings") and instance.mode == ReportMode.DETAILED:
        parts.append(_findings_section(data, arabic))

    if included("evidence"):
        parts.append(_evidence_section(data, arabic))

    if included("methodology"):
        parts.append(_methodology_section(data, arabic))

    parts.append("</body></html>")
    return "\n".join(parts)


_STYLES = """
/* Logical properties throughout, so the Arabic edition is correct rather
   than mirrored by hand. */
:root { --ink: #1a1d21; --muted: #5b6470; --rule: #d8dce2; --mark: #b03a3a;
        --accent: #065f6b; }
* { box-sizing: border-box; }
body { font-family: system-ui, "Segoe UI", "Noto Naskh Arabic", serif;
       color: var(--ink); margin: 0; padding: 0; line-height: 1.55; }
section { padding-block: 28px; padding-inline: 36px;
          border-block-end: 1px solid var(--rule); }
.page-break { break-before: page; }
.cover { min-height: 260px; }
.eyebrow { font-size: 11px; color: var(--muted); margin: 0 0 6px; }
/* Casing and tracking are Latin-only. Arabic has no case, and letter-spacing
   pulls apart letterforms that are supposed to join — the same reason
   `.label` resets both in the console stylesheet. */
html[dir="ltr"] .eyebrow { text-transform: uppercase; letter-spacing: .08em; }

/* The operator's lockup. Outlined paths, so it owes nothing to the fonts on
   the rendering host; `flex` puts the mark on the correct side in both
   directions without a second rule. */
.brand { display: flex; align-items: center; gap: 8px; margin: 0 0 20px;
         color: var(--ink); }
.brand-mark { inline-size: 21px; block-size: 21px; color: var(--accent); }
.brand-word { block-size: 18px; inline-size: auto; }
.brand-word-text { font-size: 18px; font-weight: 600; letter-spacing: -.02em; }
h1 { font-size: 30px; margin: 0 0 4px; }
h2 { font-size: 19px; margin: 0 0 12px; }
h3 { font-size: 15px; margin: 18px 0 6px; }
.tenant { font-size: 17px; color: var(--muted); margin: 0 0 20px; }
dl.meta { display: grid; grid-template-columns: auto 1fr; gap: 4px 16px;
          font-size: 13px; margin: 0; }
dl.meta dt { color: var(--muted); }
table { width: 100%; border-collapse: collapse; font-size: 12px; }
th, td { text-align: start; padding: 6px 8px;
         border-block-end: 1px solid var(--rule); vertical-align: top; }
th { color: var(--muted); font-weight: 600; font-size: 11px;
     text-transform: uppercase; letter-spacing: .04em; }
.tiles { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; }
.tile { border: 1px solid var(--rule); border-radius: 6px; padding: 12px; }
.tile b { display: block; font-size: 24px; }
.tile span { color: var(--muted); font-size: 11px; }
.bar { height: 8px; background: var(--rule); border-radius: 4px; overflow: hidden; }
.bar i { display: block; height: 100%; background: var(--mark); }
.hash { font-family: ui-monospace, "Cascadia Mono", monospace; font-size: 10px;
        color: var(--muted); word-break: break-all; }
.note { background: #faf7f2; border-inline-start: 3px solid var(--mark);
        padding: 10px 12px; font-size: 12px; }
/* Latin numerals in both editions: a figure in a compliance report has to be
   comparable across the two. */
td, th, .tile b { font-variant-numeric: tabular-nums;
                  -moz-font-feature-settings: "tnum"; }
"""


def _esc(value: Any) -> str:
    from html import escape

    return escape(str(value), quote=True)


def _fallback_summary(data: ReportData, *, arabic: bool) -> str:
    """A factual summary with no model involved.

    Used when the agent is unavailable (FR-AI-10) — a report must still be
    generatable. Deliberately all counts and no interpretation: an
    unsupported claim is worse than a dull paragraph.
    """
    counts = data.counts
    if arabic:
        return (
            f"خلال الفترة من {data.period_start} إلى {data.period_end}، تم رصد "
            f"{counts['total']} حالة، منها {counts['open']} ما زالت مفتوحة "
            f"و{counts['critical']} بخطورة بالغة. تمت إزالة {counts['removed']} "
            f"حالة، وأُغلقت {counts['falsePositives']} كنتائج خاطئة."
        )
    return (
        f"Between {data.period_start} and {data.period_end}, {counts['total']} "
        f"case(s) were observed, of which {counts['open']} remain open and "
        f"{counts['critical']} are classified critical. {counts['removed']} "
        f"case(s) have been removed and {counts['falsePositives']} were closed "
        f"as false positives."
    )


def _confirmed_split(data: ReportData, arabic: bool) -> str:
    """FR-AI-05 — confirmed facts rendered separately from unconfirmed items."""
    summary = data.summary or {}
    confirmed = summary.get("confirmedFindings") or []
    unconfirmed = summary.get("unconfirmedItems") or []
    if not (confirmed or unconfirmed):
        return ""

    def rows(items: list[dict[str, Any]]) -> str:
        return "".join(
            f"<li>{_esc(item.get('statementAr') if arabic else item.get('statement'))}</li>"
            for item in items
        )

    return f"""<h3>{"نتائج مؤكدة" if arabic else "Confirmed"}</h3>
<ul>{rows(confirmed) or "<li>—</li>"}</ul>
<h3>{"عناصر غير مؤكدة" if arabic else "Unconfirmed"}</h3>
<ul>{rows(unconfirmed) or "<li>—</li>"}</ul>"""


def _metrics_section(data: ReportData, arabic: bool) -> str:
    c = data.counts
    tiles = [
        ("إجمالي الحالات" if arabic else "Total cases", c["total"]),
        ("حالات مفتوحة" if arabic else "Open", c["open"]),
        ("خطورة بالغة" if arabic else "Critical", c["critical"]),
        ("تم إزالتها" if arabic else "Removed", c["removed"]),
        ("بانتظار الاعتماد" if arabic else "Pending approval", c["pendingApproval"]),
        ("نتائج خاطئة" if arabic else "False positives", c["falsePositives"]),
        (
            "وسيط زمن الإزالة (يوم)" if arabic else "Median days to removal",
            data.median_removal_days,
        ),
        ("أُزيلت هذا الشهر" if arabic else "Removed this month", c["removedThisMonth"]),
    ]
    cells = "".join(
        f'<div class="tile"><b>{value}</b><span>{_esc(label)}</span></div>'
        for label, value in tiles
    )
    return f"""<section class="page-break">
  <h2>{"المؤشرات الرئيسية" if arabic else "Key metrics"}</h2>
  <div class="tiles">{cells}</div>
</section>"""


def _severity_section(data: ReportData, arabic: bool) -> str:
    total = sum(row["count"] for row in data.severity_mix) or 1
    labels = {
        "critical": "بالغة" if arabic else "Critical",
        "high": "عالية" if arabic else "High",
        "medium": "متوسطة" if arabic else "Medium",
        "low": "منخفضة" if arabic else "Low",
        "informational": "للعلم" if arabic else "Informational",
    }
    def row_html(row: dict[str, Any]) -> str:
        pct = f'{row["count"] / total * 100:.1f}%'
        bar = f'<div class="bar"><i style="inline-size:{pct}"></i></div>'
        label = _esc(labels.get(row["severity"], row["severity"]))
        return (
            f"<tr><td>{label}</td>"
            f'<td style="width:55%">{bar}</td>'
            f'<td style="text-align:end">{row["count"]}</td></tr>'
        )

    rows = "".join(row_html(row) for row in data.severity_mix)
    return f"""<section>
  <h2>{"توزيع الخطورة (الحالات المفتوحة)" if arabic else "Severity distribution (open cases)"}</h2>
  <table><tbody>{rows}</tbody></table>
</section>"""


def _takedown_section(data: ReportData, arabic: bool) -> str:
    rows = "".join(
        f'<tr><td>{_esc(row["state"].replace("_", " ").title())}</td>'
        f'<td style="text-align:end">{row["count"]}</td></tr>'
        for row in data.takedown_pipeline
    )
    return f"""<section>
  <h2>{"نشاط طلبات الإزالة" if arabic else "Takedown activity"}</h2>
  <table>
    <thead><tr><th>{"المرحلة" if arabic else "Stage"}</th>
    <th style="text-align:end">{"العدد" if arabic else "Count"}</th></tr></thead>
    <tbody>{rows}</tbody>
  </table>
</section>"""


def _findings_section(data: ReportData, arabic: bool) -> str:
    def case_html(case: Any) -> str:
        # The punycode form is shown beneath the display form, not instead of
        # it: a reader needs to see the Unicode a victim would see *and* the
        # ASCII that was actually registered (FR-DOM-02).
        puny = (
            f'<br><span class="hash">{_esc(case.punycode)}</span>'
            if case.punycode
            else ""
        )
        return (
            f"<tr><td>{_esc(case.ref)}</td>"
            f"<td>{_esc(case.identifier)}{puny}</td>"
            f"<td>{_esc(case.get_severity_display())}</td>"
            f"<td>{_esc(case.get_abuse_type_display())}</td>"
            f"<td>{_esc(case.get_state_display())}</td>"
            f"<td>{case.first_detected:%Y-%m-%d}</td>"
            f'<td style="text-align:end">{case.detections}</td></tr>'
        )

    rows = "".join(case_html(case) for case in data.cases[:400])
    headers = (
        ["المرجع", "المعرّف", "الخطورة", "نوع الإساءة", "الحالة", "أول رصد", "مرات الرصد"]
        if arabic
        else ["Reference", "Identifier", "Severity", "Abuse type", "State",
              "First seen", "Detections"]
    )
    head = "".join(f"<th>{_esc(h)}</th>" for h in headers)
    overflow = (
        f'<p class="note">{"عدد الحالات يتجاوز المعروض" if arabic else "Showing the first 400 of"} '
        f"{len(data.cases)}.</p>"
        if len(data.cases) > 400
        else ""
    )
    return f"""<section class="page-break">
  <h2>{"تفاصيل النتائج" if arabic else "Findings detail"}</h2>
  <table><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table>
  {overflow}
</section>"""


def _evidence_section(data: ReportData, arabic: bool) -> str:
    """The evidence manifest, with the verification result stated.

    If verification failed, the report says so in the manifest rather than
    omitting the detail — a report that cites unverifiable evidence and does
    not mention it is the one failure mode this section exists to prevent.
    """
    lines: list[str] = []
    for case in data.cases[:120]:
        for obj in case.evidence_objects.order_by("chain_index")[:6]:
            lines.append(
                f"""<tr>
  <td>{_esc(case.ref)}</td>
  <td>{_esc(obj.get_kind_display())}</td>
  <td>{obj.captured_at:%Y-%m-%d %H:%M}</td>
  <td class="hash">{_esc(obj.sha256)}</td>
  <td>{"✓" if obj.last_verify_ok else "✗"}</td>
</tr>"""
            )

    verdict = (
        ("تم التحقق من جميع الأدلة المذكورة." if arabic
         else "Every evidence object cited was hash-verified at generation.")
        if data.evidence_verified
        else (
            f"{'تحذير: فشل التحقق من' if arabic else 'Warning: verification failed for'} "
            f"{len(data.evidence_findings)} "
            f"{'عنصراً.' if arabic else 'object(s). Details are in the integrity log.'}"
        )
    )

    headers = (
        ["المرجع", "النوع", "وقت الالتقاط", "البصمة", "تحقق"]
        if arabic
        else ["Case", "Kind", "Captured", "SHA-256", "Verified"]
    )
    head = "".join(f"<th>{_esc(h)}</th>" for h in headers)

    return f"""<section class="page-break">
  <h2>{"بيان الأدلة" if arabic else "Evidence manifest"}</h2>
  <p class="note">{_esc(verdict)}</p>
  <table><thead><tr>{head}</tr></thead>
  <tbody>{"".join(lines) or '<tr><td colspan="5">—</td></tr>'}</tbody></table>
</section>"""


def _methodology_section(data: ReportData, arabic: bool) -> str:
    """Methodology and limitations. A locked section, and this is why.

    RISK-10 records that takedown effectiveness depends on factors outside our
    control, and the SOW is explicit that the platform detects and reports
    rather than guaranteeing removal. A report without this note implies a
    guarantee nobody made.
    """
    if arabic:
        body = (
            "<p>تُرصد النطاقات المشابهة عبر سجلات شفافية الشهادات وملفات النطاقات "
            "المسجَّلة حديثاً، ثم تُثرى ببيانات التسجيل وأسماء النطاقات وتُلتقط صفحاتها. "
            "يُحتسب مستوى الخطورة بمحرك قواعد موزونة، وكل درجة مصحوبة بالعوامل التي "
            "أسهمت فيها.</p>"
            "<p><b>القيود:</b> لا تضمن المنصة إزالة المحتوى؛ القرار النهائي لجهات "
            "خارجية. ويعتمد الرصد على ما تنشره المصادر العامة، فقد لا تظهر بعض "
            "النطاقات قبل استخدامها.</p>"
        )
    else:
        body = (
            "<p>Look-alike domains are detected from Certificate Transparency "
            "logs and newly-registered-domain zone files, then enriched with "
            "registration and DNS data and captured. Severity is computed by a "
            "weighted rule engine, and every score carries the list of factors "
            "that produced it.</p>"
            "<p><b>Limitations.</b> The platform detects, evidences and requests "
            "removal; it does not guarantee removal, which is decided by third "
            "parties. Detection depends on what public sources publish, so a "
            "domain may not be visible before it is used.</p>"
        )

    if not data.evidence_verified:
        body += (
            '<p class="note">'
            + (
                "فشل التحقق من بعض الأدلة عند الإصدار؛ راجع بيان الأدلة."
                if arabic
                else "Some evidence failed verification at generation; see the "
                "evidence manifest."
            )
            + "</p>"
        )

    return f"""<section>
  <h2>{"المنهجية والقيود" if arabic else "Methodology and limitations"}</h2>
  {body}
</section>"""


# ── Artefacts ─────────────────────────────────────────────────────────────


def _render_pdf(html: str) -> tuple[bytes, str]:
    """PDF bytes and their content type, or the HTML and its own.

    Degrading rather than failing is deliberate: a report is useful without
    being a PDF, and a generation job that died because no browser was
    installed would lose the CSV and XLSX alongside it. The content type is
    the honest signal — a reader, a download header and a test can all tell
    which of the two they were given.
    """
    from adapters.base import AdapterUnavailable, capture_provider

    try:
        return capture_provider().render_pdf(html), "application/pdf"
    except (AdapterUnavailable, NotImplementedError) as exc:
        logger.info("pdf rendering unavailable, storing html instead: %s", exc)
        return html.encode(), "text/html"


def _write_artifacts(
    instance: ReportInstance, data: ReportData, html: str, formats: list[str]
) -> list[ReportArtifact]:
    """Store one artefact per requested format.

    The PDF is rendered by Chromium through the capture adapter (ADR-005). A
    capture adapter that cannot render — the mock, or a deployment with no
    browser — falls back to storing the HTML under the pdf format, with a
    content type that says what it actually is. That fallback keeps the hash,
    the size, the download path and the version chain real, so a demo on the
    mock still exercises everything except the conversion itself.
    """
    from apps.evidence.services import absolute_path, tenant_prefix

    written: list[ReportArtifact] = []
    prefix = tenant_prefix(str(instance.tenant_id)) / "reports" / str(instance.pk)

    renderers = {
        "pdf": _render_pdf(html),
        "csv": (_csv_bytes(data), "text/csv"),
        "xlsx": (_xlsx_bytes(data), "application/vnd.openxmlformats-officedocument."
                                   "spreadsheetml.sheet"),
    }

    for fmt in formats:
        if fmt not in renderers:
            continue
        payload, content_type = renderers[fmt]

        relative = prefix / f"{instance.name.replace('/', '-')}-v{instance.version_number}.{fmt}"
        target = absolute_path(str(relative))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(payload)

        written.append(
            ReportArtifact.objects.create(
                tenant_id=instance.tenant_id,
                instance=instance,
                fmt=fmt,
                content_type=content_type,
                storage_path=str(relative).replace("\\", "/"),
                byte_size=len(payload),
                sha256=crypto.sha256_hex(payload),
            )
        )

    return written


def _csv_rows(data: ReportData) -> list[list[Any]]:
    header = [
        "case_ref", "identifier", "punycode", "severity", "abuse_type", "state",
        "hosting_state", "source", "score", "first_detected", "last_seen",
        "detections", "registrar", "ip", "asn", "country", "assignee",
    ]
    rows: list[list[Any]] = [header]

    for case in data.cases:
        finding = case.latest_finding
        rows.append(
            [
                case.ref,
                case.identifier,
                case.punycode,
                case.severity,
                case.abuse_type,
                case.state,
                case.hosting_state,
                case.source,
                case.score,
                case.first_detected.isoformat(),
                case.last_seen.isoformat(),
                case.detections,
                finding.registrar if finding else "",
                finding.ip if finding else "",
                finding.asn if finding else "",
                finding.country if finding else "",
                case.assignee.name if case.assignee else "",
            ]
        )
    return rows


def _csv_bytes(data: ReportData) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerows(_csv_rows(data))
    # UTF-8 with BOM: Excel on Windows misreads plain UTF-8 CSV and the
    # Arabic columns arrive as mojibake, which is exactly the file a client
    # opens first.
    return b"\xef\xbb\xbf" + buffer.getvalue().encode()


def _xlsx_bytes(data: ReportData) -> bytes:
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Findings"

    rows = _csv_rows(data)
    for row in rows:
        sheet.append(row)

    for index, _ in enumerate(rows[0], start=1):
        widths = [len(str(row[index - 1])) for row in rows[:200] if len(row) >= index]
        sheet.column_dimensions[sheet.cell(row=1, column=index).column_letter].width = min(
            42, max(12, max(widths) + 2 if widths else 12)
        )
    sheet.freeze_panes = "A2"

    summary = workbook.create_sheet("Summary")
    summary.append(["Metric", "Value"])
    for key, value in data.counts.items():
        summary.append([key, value])
    summary.append(["medianDaysToRemoval", data.median_removal_days])
    summary.append(["evidenceVerified", data.evidence_verified])

    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def artifact_bytes(artifact: ReportArtifact) -> bytes:
    """Read an artefact back, verifying its hash."""
    from apps.evidence.services import absolute_path

    path = absolute_path(artifact.storage_path)
    if not path.exists():
        raise NotFound(f"Artefact {artifact.pk} is missing from storage")

    payload = path.read_bytes()
    if artifact.sha256 and crypto.sha256_hex(payload) != artifact.sha256:
        raise Conflict(
            f"Report artefact {artifact.pk} failed hash verification; it is not "
            "the file that was issued."
        )
    return payload


# ── Publication ───────────────────────────────────────────────────────────


def publication_of(instance: ReportInstance):  # type: ignore[no-untyped-def]
    """The last attempt to send this report, or None if it never went out.

    Publication leaves a ``Message`` row, so there is no second record of it
    to keep in step — "has this been sent, to how many, and did it arrive" is
    answered by the correspondence itself.

    Read from ``messages.all()`` rather than filtered in the database, so a
    caller that prefetched the relation (the list endpoints do) spends no
    query per report. The cost of that is one trap: a caller that has just
    *written* a message is holding a prefetch cache from before the write and
    must re-read the instance rather than ask this again.
    """
    sent = [m for m in instance.messages.all() if m.direction == "outbound"]
    return max(sent, key=lambda m: m.at) if sent else None


def publish(instance: ReportInstance, *, recipients: list[str] | None = None) -> ReportInstance:
    """Send a report to its distribution list (FR-COM, §3.3 report.publish).

    An issued report is immutable and is never re-sent. A second press is
    therefore refused rather than quietly delivering the same document twice
    — a client who receives a report again reasonably reads it as a
    correction, and a correction is a new version (AC-M1-07).

    A *failed* delivery is the exception and may be retried: nothing arrived,
    so nothing is being re-sent.
    """
    from apps.accounts.permissions import require
    from apps.comms.services import send_report

    require("report.publish")

    if instance.status != ReportInstance.Status.ISSUED:
        raise Conflict(
            f"Only an issued report can be published; this one is {instance.status}."
        )

    previous = publication_of(instance)
    if previous is not None and previous.delivery_status != "failed":
        raise Conflict(
            "This report has already been sent to its recipients. An issued "
            "report is never re-sent — generate a new version if something "
            "has to change.",
            message_ar="تم إرسال هذا التقرير إلى مستلميه بالفعل. لا يُعاد إرسال "
            "تقرير صادر — أنشئ إصدارًا جديدًا إذا تغيّر شيء.",
        )

    from apps.accounts.models import User, UserStatus

    to = recipients or [
        u.email
        for u in User.objects.filter(
            tenant_id=instance.tenant_id, status=UserStatus.ACTIVE
        )
    ]
    if not to:
        raise Conflict(
            "This client has no active portal users to send the report to.",
            message_ar="لا يوجد مستخدمون نشطون لإرسال التقرير إليهم.",
        )

    result = send_report(instance, recipients=to)

    from apps.audit.services import record

    # What the audit says is what the transport did, not what was intended.
    # A "sent to 4 recipients" row against a delivery that never left is
    # the kind of record that stops somebody chasing a report nobody got.
    record(
        category="report",
        action="report.published",
        action_ar="نشر تقرير",
        object_type="report_instance",
        object_id=str(instance.pk),
        tenant_id=str(instance.tenant_id),
        after=(
            f"sent to {len(to)} recipient(s)"
            if result.accepted
            else f"delivery to {len(to)} recipient(s) failed: {result.error}"
        ),
    )

    from apps.integrations.services import emit_event

    emit_event(
        "report.published",
        tenant_id=str(instance.tenant_id),
        object_id=str(instance.pk),
        payload={
            "name": instance.name,
            "version": instance.version_number,
            "contentHash": instance.content_hash,
        },
    )
    return instance


def list_reports(tenant_id: str | None = None) -> list[ReportInstance]:
    # `messages` is prefetched because `publication_of` reads the relation in
    # Python: one query for the lot rather than one per row.
    qs = ReportInstance.objects.select_related(
        "tenant", "generated_by", "template_version__template"
    ).prefetch_related("artifacts", "messages")
    if tenant_id:
        qs = qs.filter(tenant_id=tenant_id)
    return list(qs.order_by("-generated_at"))


def get_report(instance_id: str) -> ReportInstance:
    instance = (
        ReportInstance.objects.filter(pk=instance_id)
        .select_related("tenant", "generated_by", "template_version__template")
        .prefetch_related("artifacts", "messages")
        .first()
    )
    if instance is None:
        raise NotFound(f"No report {instance_id}")
    return instance


# ── Exports (FR-FDB-03/04) ────────────────────────────────────────────────


def request_export(
    tenant, *, kind: str, fmt: str, filters: dict[str, Any] | None = None
) -> ExportJob:
    """Queue an export. The link it produces is time-limited (FR-FDB-04)."""
    from apps.accounts.permissions import require

    require("findings.export")

    principal = current_principal()
    job = ExportJob.objects.create(
        tenant=tenant,
        kind=kind,
        fmt=fmt,
        filters=filters or {},
        requested_by_id=principal.actor_id if principal.actor_type == "user" else None,
    )

    from apps.audit.services import record

    # A data export is a data-access event, not a configuration one: the
    # audit question it answers is "what left the platform, and who took it".
    record(
        category="data_access",
        action="export.requested",
        action_ar="طلب تصدير بيانات",
        object_type="export_job",
        object_id=str(job.pk),
        tenant_id=str(tenant.pk),
        after=f"{kind}.{fmt}",
        detail={"filters": filters or {}},
    )

    from .tasks import run_export

    transaction.on_commit(lambda: run_export.delay(str(job.pk)))
    return job


def perform_export(job_id: str) -> ExportJob:
    """Build an export file and attach a time-limited download."""
    from apps.cases.services import CaseFilters, list_cases
    from apps.evidence.services import absolute_path, tenant_prefix

    job = ExportJob.unsafe.filter(pk=job_id).select_related("tenant").first()
    if job is None:
        raise NotFound(f"No export job {job_id}")

    job.status = ExportJob.Status.RUNNING
    job.progress = 10
    job.save(update_fields=["status", "progress", "updated_at"])

    try:
        stored = job.filters or {}
        cases = list(
            list_cases(
                CaseFilters(
                    tenant_id=str(job.tenant_id),
                    severities=stored.get("severities"),
                    states=stored.get("states"),
                    open_only=bool(stored.get("openOnly")),
                    q=stored.get("q"),
                )
            )
        )

        data = ReportData(
            tenant=job.tenant,
            period_start=timezone.localdate() - timedelta(days=365),
            period_end=timezone.localdate(),
            cases=cases,
            counts={},
            severity_mix=[],
            takedown_pipeline=[],
            median_removal_days=0,
            evidence_verified=True,
            evidence_findings=[],
        )

        if job.fmt == ExportJob.Format.CSV:
            payload = _csv_bytes(data)
        elif job.fmt == ExportJob.Format.XLSX:
            payload = _xlsx_bytes(data)
        else:
            payload = json.dumps(
                [dict(zip(_csv_rows(data)[0], row, strict=False))
                 for row in _csv_rows(data)[1:]],
                indent=2,
                ensure_ascii=False,
                default=str,
            ).encode()

        relative = (
            tenant_prefix(str(job.tenant_id)) / "exports" / f"{job.pk}.{job.fmt}"
        )
        target = absolute_path(str(relative))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(payload)

        job.storage_path = str(relative).replace("\\", "/")
        job.sha256 = crypto.sha256_hex(payload)
        job.rows = len(cases)
        job.status = ExportJob.Status.READY
        job.progress = 100
        job.expires_at = timezone.now() + timedelta(
            minutes=settings.EXPORT_LINK_TTL_MINUTES
        )
        job.save(
            update_fields=[
                "storage_path", "sha256", "rows", "status", "progress",
                "expires_at", "updated_at",
            ]
        )
    except Exception as exc:  # noqa: BLE001
        job.status = ExportJob.Status.FAILED
        job.error = str(exc)[:2000]
        job.save(update_fields=["status", "error", "updated_at"])
        raise

    return job


def list_exports(tenant_id: str | None = None) -> list[ExportJob]:
    qs = ExportJob.objects.select_related("requested_by", "tenant")
    if tenant_id:
        qs = qs.filter(tenant_id=tenant_id)
    return list(qs.order_by("-requested_at"))


def expire_stale_exports() -> int:
    """Mark expired downloads and remove their files (FR-FDB-04)."""
    from apps.evidence.services import absolute_path

    stale = ExportJob.unsafe.filter(
        status=ExportJob.Status.READY, expires_at__lte=timezone.now()
    )
    count = 0
    for job in stale:
        if job.storage_path:
            path = absolute_path(job.storage_path)
            path.unlink(missing_ok=True)
        job.status = ExportJob.Status.EXPIRED
        job.storage_path = ""
        job.save(update_fields=["status", "storage_path", "updated_at"])
        count += 1
    return count


def export_bytes(job: ExportJob) -> bytes:
    from apps.evidence.services import absolute_path

    if not job.downloadable:
        raise Conflict(
            "That download has expired. Request the export again.",
            message_ar="انتهت صلاحية التنزيل. أعد طلب التصدير.",
        )

    payload = absolute_path(job.storage_path).read_bytes()
    if job.sha256 and crypto.sha256_hex(payload) != job.sha256:
        raise Conflict("The export file failed hash verification")

    from apps.audit.services import record

    record(
        category="data_access",
        action="export.downloaded",
        action_ar="تنزيل تصدير",
        object_type="export_job",
        object_id=str(job.pk),
        tenant_id=str(job.tenant_id),
        after=f"{job.rows} row(s), {len(payload)} bytes",
    )
    return payload


def monthly_report_window(reference: date | None = None) -> tuple[date, date]:
    """The previous whole month, which is what a monthly report covers."""
    today = reference or timezone.localdate()
    first_of_this = today.replace(day=1)
    last_of_previous = first_of_this - timedelta(days=1)
    return last_of_previous.replace(day=1), last_of_previous


def open_case_states() -> list[str]:
    return [*OPEN_STATES]


def severity_order() -> list[str]:
    return [*SEVERITY_ORDER]


def resolved_states() -> list[str]:
    return [CaseState.RESOLVED_REMOVED, CaseState.RESOLVED_REJECTED]
