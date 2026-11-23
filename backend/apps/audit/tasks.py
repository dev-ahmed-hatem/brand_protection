"""Integrity verification tasks (FR-AUD-06)."""

from __future__ import annotations

from celery import shared_task

from apps.common.context import system_context


@shared_task(name="audit.run_integrity_check")
def run_integrity_check_task() -> dict[str, object]:
    from .services import run_integrity_check

    with system_context("integrity verification"):
        run = run_integrity_check()
        return {
            "id": str(run.pk),
            "auditRecords": run.audit_records,
            "evidenceObjects": run.evidence_objects,
            "chains": run.chains,
            "mismatches": run.mismatches,
            "passed": run.passed,
        }
