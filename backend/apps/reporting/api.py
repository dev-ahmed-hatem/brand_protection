"""Report, template and export endpoints."""

from __future__ import annotations

from datetime import date
from typing import Any
from urllib.parse import quote

from django.http import HttpRequest, HttpResponse

from apps.accounts.permissions import require
from apps.common.auth import operator_scope, portal_scope, session_auth
from apps.common.context import tenant_context
from apps.common.errors import NotFound
from apps.common.schemas import CamelRouter, CamelSchema, Ok
from apps.tenancy.services import get_tenant

from . import services
from .models import ExportJob, ReportInstance, ReportTemplate

reports_router = CamelRouter(auth=session_auth)

_CONTENT_TYPES = {
    "pdf": "application/pdf",
    "csv": "text/csv; charset=utf-8",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "json": "application/json",
}


def _disposition(filename: str) -> str:
    """``Content-Disposition`` for a filename that may not be ASCII.

    A report is named by the operator and half of them are Arabic. Put
    straight into ``filename="…"`` that name makes the header non-ASCII,
    and Django re-encodes the whole value as an RFC 2047 encoded word —
    which is correct for mail and wrong here, because no browser decodes
    one in this header. The file then saves as ``=?utf-8?q?…?=``.

    RFC 6266 is what browsers actually implement: an ASCII ``filename`` for
    anything that does not understand the rest, and ``filename*`` carrying
    the real name percent-encoded.
    """
    fallback = (
        filename.encode("ascii", "replace")
        .decode("ascii")
        .replace("?", "_")
        .replace('"', "")
        .replace("\\", "")
    )
    return f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(filename, safe='')}"


class GenerateIn(CamelSchema):
    tenant_id: str
    name: str
    period_start: date
    period_end: date
    mode: str = "detailed"
    language: str = "en"
    use_agent: bool = True
    formats: list[str] = ["pdf", "csv", "xlsx"]


class PublishIn(CamelSchema):
    recipients: list[str] | None = None


class TemplateIn(CamelSchema):
    name: str
    name_ar: str = ""
    mode: str = "both"
    languages: list[str] = ["en", "ar"]


class VersionIn(CamelSchema):
    sections: list[dict[str, Any]] | None = None
    html_en: str = ""
    html_ar: str = ""
    label: str = ""
    notes: str = ""


class AssignIn(CamelSchema):
    tenant_ids: list[str]


def report_out(instance: ReportInstance) -> dict[str, Any]:
    """Mirrors ReportInstance in frontend/src/lib/types.ts."""
    version = instance.template_version
    sent = services.publication_of(instance)
    return {
        "id": str(instance.pk),
        "name": instance.name,
        "tenantId": str(instance.tenant_id),
        "periodStart": instance.period_start,
        "periodEnd": instance.period_end,
        "mode": instance.mode,
        "version": instance.version_number,
        "template": version.template.name if version else "",
        "templateVersion": version.label if version else "",
        "generatedBy": instance.generated_by.name if instance.generated_by else "system",
        "generatedAt": instance.generated_at,
        "issuedAt": instance.issued_at,
        "sha256": instance.content_hash,
        "status": instance.status,
        "progress": instance.progress,
        "language": instance.language,
        "pages": instance.pages,
        "formats": instance.formats,
        "supersededBy": str(instance.superseded_by_id) if instance.superseded_by_id else None,
        "coveredCases": len(instance.covered_case_ids or []),
        # FR-CAP-03: a report that cites evidence which no longer verifies
        # must say so rather than being presented as clean.
        "evidenceVerified": instance.evidence_verified,
        # Publication, read off the correspondence it produced rather than
        # from a flag of its own. An issued report is never re-sent, so the
        # console needs to know whether this one already went out — and
        # whether it actually arrived, which is a different question.
        "publishedAt": sent.at if sent else None,
        "recipientCount": len(sent.to_addresses or []) if sent else 0,
        "ccCount": (len(sent.cc_addresses or []) + len(sent.bcc_addresses or [])) if sent else 0,
        "deliveryStatus": sent.delivery_status if sent else None,
        "deliveryError": (sent.delivery_error or None) if sent else None,
        # True when it went through the mock transport. Demo correspondence
        # is never presented as a real delivery to a client.
        "deliverySandbox": sent.sandbox if sent else None,
    }


def _load(instance_id: str) -> ReportInstance:
    return services.get_report(instance_id)


# ── Reports ───────────────────────────────────────────────────────────────


@reports_router.get("", response=list[dict])
def list_reports(request: HttpRequest, tenant: str | None = None):  # type: ignore[no-untyped-def]
    require("report.download")

    with operator_scope(request, tenant, reason="report list") as scoped:
        return [report_out(instance) for instance in services.list_reports(scoped)]


@reports_router.post("/generate", response=dict)
def generate(request: HttpRequest, payload: GenerateIn):  # type: ignore[no-untyped-def]
    """AC-M1-06/07 — generate, in both modes, versioning on re-generation."""
    require("report.generate")

    with operator_scope(request, payload.tenant_id, reason="report generation"):
        instance = services.generate(
            get_tenant(payload.tenant_id),
            name=payload.name,
            period_start=payload.period_start,
            period_end=payload.period_end,
            mode=payload.mode,
            language=payload.language,
            use_agent=payload.use_agent,
            formats=payload.formats,
        )
        return report_out(instance)


@reports_router.get("/{instance_id}", response=dict)
def get_report(request: HttpRequest, instance_id: str):  # type: ignore[no-untyped-def]
    require("report.download")

    with operator_scope(request, reason="report detail"):
        instance = _load(instance_id)

    with tenant_context(str(instance.tenant_id)):
        instance = _load(instance_id)
        return {
            **report_out(instance),
            "artifacts": [
                {
                    "id": str(artifact.pk),
                    "format": artifact.fmt,
                    "byteSize": artifact.byte_size,
                    "sha256": artifact.sha256,
                    "createdAt": artifact.created_at,
                }
                for artifact in instance.artifacts.all()
            ],
            "history": [
                report_out(previous)
                for previous in ReportInstance.objects.for_tenant(
                    str(instance.tenant_id)
                )
                .filter(name=instance.name)
                .exclude(pk=instance.pk)
                .select_related("generated_by", "template_version__template")
                .prefetch_related("artifacts", "messages")
                .order_by("-version_number")
            ],
        }


@reports_router.get("/{instance_id}/download/{fmt}")
def download(request: HttpRequest, instance_id: str, fmt: str) -> HttpResponse:
    """Serve a report artefact, verifying its hash first.

    A stored report that no longer matches the hash it was issued with is not
    served: it is no longer the document that was issued, and handing it over
    silently would undermine every other integrity guarantee in the platform.
    """
    require("report.download")

    with operator_scope(request, reason="report download"):
        instance = _load(instance_id)

    with tenant_context(str(instance.tenant_id)):
        instance = _load(instance_id)
        artifact = instance.artifacts.filter(fmt=fmt).first()
        if artifact is None:
            raise NotFound(f"This report has no {fmt} artefact")

        payload = services.artifact_bytes(artifact)

        from apps.audit.services import record

        record(
            category="data_access",
            action="report.downloaded",
            action_ar="تنزيل تقرير",
            object_type="report_instance",
            object_id=str(instance.pk),
            tenant_id=str(instance.tenant_id),
            after=f"{fmt}, {len(payload)} bytes",
        )

        filename = f"{instance.name}-v{instance.version_number}.{fmt}".replace(" ", "-")
        # What the bytes are, not what the format is called. A PDF rendered on a
        # host with no browser is HTML stored under the `pdf` name, and serving
        # it as application/pdf hands the reader markup labelled as a document.
        # Rows written before the column existed fall back to the old behaviour.
        response = HttpResponse(
            payload,
            content_type=(
                artifact.content_type
                or _CONTENT_TYPES.get(fmt, "application/octet-stream")
            ),
        )
        response["Content-Disposition"] = _disposition(filename)
        response["X-Content-Type-Options"] = "nosniff"
        return response


@reports_router.post("/{instance_id}/publish", response=dict)
def publish(request: HttpRequest, instance_id: str, payload: PublishIn):  # type: ignore[no-untyped-def]
    """Send a report to its distribution list (§3.3 report.publish)."""
    require("report.publish")

    with operator_scope(request, reason="report publication"):
        instance = _load(instance_id)

    with tenant_context(str(instance.tenant_id)):
        services.publish(_load(instance_id), recipients=payload.recipients)
        # Re-read rather than serialising the instance that was just
        # published. `publication_of` answers from the prefetched `messages`
        # relation, and the row publication writes lands after that cache was
        # filled — so the publish response would have come back saying the
        # report had never been sent.
        return report_out(_load(instance_id))


# ── Templates (FR-ADM-04) ─────────────────────────────────────────────────


@reports_router.get("/templates/list", response=list[dict])
def list_templates(request: HttpRequest):  # type: ignore[no-untyped-def]
    require("operations.view")

    return [
        {
            "id": str(template.pk),
            "name": template.name,
            "nameAr": template.name_ar,
            "version": (
                template.current_version.label if template.current_version else ""
            ),
            "assignedTo": [str(t.pk) for t in template.assigned_tenants.all()],
            "mode": template.mode,
            "languages": template.languages or [],
            "sections": (
                template.current_version.sections if template.current_version else []
            ),
            "updatedBy": template.updated_by.name if template.updated_by else None,
            "updatedAt": template.updated_at,
            "status": template.status,
            "versionCount": template.versions.count(),
        }
        for template in services.list_templates()
    ]


@reports_router.post("/templates", response=dict)
def create_template(request: HttpRequest, payload: TemplateIn):  # type: ignore[no-untyped-def]
    require("report_template.edit")
    template = services.create_template(
        name=payload.name,
        name_ar=payload.name_ar,
        mode=payload.mode,
        languages=payload.languages,
    )
    return {"id": str(template.pk), "name": template.name, "status": template.status}


@reports_router.post("/templates/{template_id}/versions", response=dict)
def publish_version(request: HttpRequest, template_id: str, payload: VersionIn):  # type: ignore[no-untyped-def]
    """Publish a new immutable version (AC-M1-07).

    Locked sections are forced back on before the version is written: a
    template published without its evidence manifest or methodology note is
    not one a client can rely on.
    """
    require("report_template.edit")

    template = ReportTemplate.objects.filter(pk=template_id).first()
    if template is None:
        raise NotFound(f"No report template {template_id}")

    version = services.publish_version(
        template,
        sections=payload.sections,
        html_en=payload.html_en,
        html_ar=payload.html_ar,
        label=payload.label,
        notes=payload.notes,
    )
    return {
        "id": str(version.pk),
        "version": version.version,
        "label": version.label,
        "sections": version.sections,
    }


@reports_router.post("/templates/{template_id}/assign", response=Ok)
def assign_template(request: HttpRequest, template_id: str, payload: AssignIn):  # type: ignore[no-untyped-def]
    require("report_template.edit")

    template = ReportTemplate.objects.filter(pk=template_id).first()
    if template is None:
        raise NotFound(f"No report template {template_id}")

    services.assign_template(template, payload.tenant_ids)
    return {"ok": True}


@reports_router.get("/templates/default-sections", response=list[dict])
def default_sections(request: HttpRequest):  # type: ignore[no-untyped-def]
    return services.DEFAULT_SECTIONS


# ── Exports (FR-FDB-03/04) ────────────────────────────────────────────────


@reports_router.get("/exports/list", response=list[dict])
def list_exports(request: HttpRequest, tenant: str | None = None):  # type: ignore[no-untyped-def]
    require("findings.export")

    with operator_scope(request, tenant, reason="export list") as scoped:
        return [
            {
                "id": str(job.pk),
                "tenantId": str(job.tenant_id),
                "kind": job.kind,
                "format": job.fmt,
                "requestedBy": job.requested_by.name if job.requested_by else "system",
                "requestedAt": job.requested_at,
                "rows": job.rows,
                "status": job.status,
                "progress": job.progress,
                "expiresAt": job.expires_at,
                "sha256": job.sha256 or None,
                "downloadable": job.downloadable,
                "error": job.error or None,
            }
            for job in services.list_exports(scoped)
        ]


@reports_router.get("/exports/{job_id}/download")
def download_export(request: HttpRequest, job_id: str) -> HttpResponse:
    """Serve an export, if its time-limited link has not expired."""
    require("findings.export")

    with operator_scope(request, reason="export download"):
        job = ExportJob.objects.filter(pk=job_id).first()
        if job is None:
            raise NotFound(f"No export job {job_id}")

    with tenant_context(str(job.tenant_id)):
        job = ExportJob.objects.filter(pk=job_id).first()
        payload = services.export_bytes(job)

        filename = f"findings-{job.kind}-{job.pk}.{job.fmt}"
        response = HttpResponse(
            payload, content_type=_CONTENT_TYPES.get(job.fmt, "application/octet-stream")
        )
        response["Content-Disposition"] = _disposition(filename)
        response["X-Content-Type-Options"] = "nosniff"
        return response


# ── Portal (FR-POR-05) ────────────────────────────────────────────────────


@reports_router.get("/portal/list", response=list[dict])
def portal_reports(request: HttpRequest):  # type: ignore[no-untyped-def]
    """A client's own reports.

    Superseded versions are included: AC-M1-07 requires the earlier version to
    remain retrievable, and a client who has an older report in their inbox
    must be able to find it here.
    """
    with portal_scope(request) as tenant_id:
        return [
            report_out(instance)
            for instance in services.list_reports(tenant_id)
            if instance.status
            in {ReportInstance.Status.ISSUED, ReportInstance.Status.SUPERSEDED}
        ]
