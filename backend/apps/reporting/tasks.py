"""Reporting and export tasks."""

from __future__ import annotations

from celery import shared_task

from apps.common.context import system_context, tenant_context


@shared_task(name="reporting.run_export")
def run_export(job_id: str) -> dict[str, object]:
    from .models import ExportJob
    from .services import perform_export

    job = ExportJob.unsafe.filter(pk=job_id).first()
    if job is None:
        return {"ok": False, "reason": "export job not found"}

    with system_context("export"), tenant_context(str(job.tenant_id)):
        done = perform_export(job_id)
        return {"ok": done.status == "ready", "rows": done.rows, "status": done.status}


@shared_task(name="reporting.expire_exports")
def expire_exports() -> dict[str, int]:
    from .services import expire_stale_exports

    with system_context("export expiry sweep"):
        return {"expired": expire_stale_exports()}
