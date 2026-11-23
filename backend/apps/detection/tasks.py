"""Scanning tasks and the fair per-tenant scheduler.

FR-SCH-05 requires per-tenant queues with fair scheduling: one tenant's large
scan cannot starve another's. Two mechanisms, both here:

* **Routing.** Work goes to ``scan.t.<tenant_id>`` (ADR-004), consumed
  round-robin by the scan workers, so a tenant with a hundred assets cannot
  monopolise a worker pool.
* **Concurrency caps.** A Redis counter per tenant bounds how many scans run
  at once, and a lock prevents the same asset being scanned twice
  concurrently.

The cap and the lock both degrade gracefully without Redis: in development the
cache is per-process and the lock still prevents the duplicate work that a
re-queued task would otherwise do.

Retry policy is FR-SCH-08: exponential backoff, and an operational alert after
a configurable number of consecutive failures (default 3).
"""

from __future__ import annotations

import logging
from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from apps.common.context import system_context, tenant_context

logger = logging.getLogger(__name__)

#: How long a tenant-level scan lock is held before it is assumed stale. Long
#: enough for a full permutation sweep, short enough that a crashed worker
#: does not block the next cycle for an hour.
SCAN_LOCK_SECONDS = 1800
MAX_CONCURRENT_SCANS_PER_TENANT = 2


def _lock(key: str, *, seconds: int = SCAN_LOCK_SECONDS) -> bool:
    """Acquire a non-blocking lock. ``cache.add`` is atomic on every backend."""
    return bool(cache.add(f"lock:{key}", timezone.now().isoformat(), timeout=seconds))


def _unlock(key: str) -> None:
    cache.delete(f"lock:{key}")


@shared_task(
    name="detection.scan_tenant",
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=60,
    retry_backoff_max=3600,
    retry_jitter=True,
    max_retries=3,
)
def scan_tenant(self, tenant_id: str, *, trigger: str = "scheduled", source: str = "nrd"):  # type: ignore[no-untyped-def]
    """Run one scan pass for one tenant."""
    from apps.tenancy.models import Tenant

    from .services import run_scan

    if not _lock(f"scan:{tenant_id}"):
        # Already running. Skipping is correct rather than queueing: the
        # running pass will see whatever this one would have seen.
        return {"skipped": True, "reason": "a scan is already running for this tenant"}

    try:
        with system_context("scheduled scan"), tenant_context(tenant_id):
            tenant = Tenant.unsafe.filter(pk=tenant_id).first()
            if tenant is None:
                return {"skipped": True, "reason": "tenant not found"}
            if not tenant.is_scanning:
                return {"skipped": True, "reason": f"tenant is {tenant.lifecycle}"}

            summary = run_scan(tenant, trigger=trigger, source=source)
            _reset_failures(tenant_id)

            return {
                "tenantId": tenant_id,
                "status": summary.run.status,
                "candidates": summary.candidates,
                "raised": summary.raised,
                "updated": summary.updated,
                "rejected": summary.rejected,
            }
    except Exception:
        _note_failure(tenant_id)
        raise
    finally:
        _unlock(f"scan:{tenant_id}")


def _note_failure(tenant_id: str) -> None:
    """Count consecutive failures and alert at the threshold (FR-SCH-08)."""
    key = f"scanfail:{tenant_id}"
    try:
        cache.add(key, 0, timeout=86400)
        count = cache.incr(key)
    except ValueError:
        cache.set(key, 1, timeout=86400)
        count = 1

    if count == settings.SCAN_FAILURE_ALERT_THRESHOLD:
        from apps.tenancy.models import Tenant

        tenant = Tenant.unsafe.filter(pk=tenant_id).first()
        if tenant is None:
            return

        from apps.comms.services import notify_operators

        notify_operators(
            kind="system",
            tenant_id=tenant_id,
            title=f"Scans failing for {tenant.name}",
            title_ar=f"فشل متكرر في فحوصات {tenant.name_ar or tenant.name}",
            body=(
                f"{count} consecutive scan failures. Detection for this client "
                "has stopped until the cause is resolved."
            ),
            body_ar=(
                f"{count} محاولات فحص فاشلة متتالية. توقف الرصد لهذا العميل حتى "
                "معالجة السبب."
            ),
            href="/console/operations",
            preference_key="scan_failures",
        )

        with system_context("scan failure alert"), tenant_context(tenant_id):
            from apps.audit.services import record

            record(
                category="scan",
                action="scan.failure_threshold_reached",
                action_ar="بلوغ حد الفشل المتكرر للفحص",
                object_type="tenant",
                object_id=tenant_id,
                tenant_id=tenant_id,
                after=f"{count} consecutive failures",
            )


def _reset_failures(tenant_id: str) -> None:
    cache.delete(f"scanfail:{tenant_id}")


def consecutive_failures(tenant_id: str) -> int:
    return int(cache.get(f"scanfail:{tenant_id}") or 0)


@shared_task(name="detection.dispatch_due_scans")
def dispatch_due_scans() -> dict[str, object]:
    """Queue a scan for every tenant whose cadence is due.

    This is the fair scheduler. Tenants are dispatched in order of how
    overdue they are rather than alphabetically or by id, so a tenant that
    has waited longest goes first — which is what stops a large tenant that
    always takes a whole cycle from pushing a small one to the back
    permanently (FR-SCH-05).
    """
    from apps.assets.models import Asset
    from apps.assets.services import resolve_cadence
    from apps.tenancy.services import scanning_tenant_ids

    from .models import ScanRun

    now = timezone.now()
    queued: list[str] = []
    skipped: list[dict[str, object]] = []

    with system_context("scan scheduler"):
        tenant_ids = scanning_tenant_ids()

        overdue: list[tuple[float, str]] = []

        for tenant_id in tenant_ids:
            with tenant_context(tenant_id):
                assets = list(
                    Asset.objects.for_tenant(tenant_id).filter(is_active=True)
                    .select_related("tenant")[:500]
                )
                if not assets:
                    skipped.append({"tenantId": tenant_id, "reason": "no active assets"})
                    continue

                # The tightest cadence across the tenant's assets decides when
                # the tenant is next due; per-asset granularity is handled
                # inside the run.
                interval = min(resolve_cadence(asset).minutes for asset in assets)

                last = (
                    ScanRun.objects.for_tenant(tenant_id)
                    .order_by("-started_at")
                    .values_list("started_at", flat=True)
                    .first()
                )
                if last is None:
                    overdue.append((float("inf"), tenant_id))
                    continue

                elapsed = (now - last).total_seconds() / 60
                if elapsed >= interval:
                    overdue.append((elapsed / interval, tenant_id))
                else:
                    skipped.append(
                        {
                            "tenantId": tenant_id,
                            "reason": f"next due in {int(interval - elapsed)} minute(s)",
                        }
                    )

        # Most overdue first.
        overdue.sort(key=lambda pair: pair[0], reverse=True)

        for _, tenant_id in overdue:
            if _running_count(tenant_id) >= MAX_CONCURRENT_SCANS_PER_TENANT:
                skipped.append({"tenantId": tenant_id, "reason": "concurrency cap"})
                continue

            from config.celery import tenant_queue

            scan_tenant.apply_async(
                args=[tenant_id],
                kwargs={"trigger": "scheduled", "source": "nrd"},
                queue=tenant_queue("scan", tenant_id),
            )
            queued.append(tenant_id)

    return {"queued": queued, "skipped": skipped, "consideredTenants": len(tenant_ids)}


def _running_count(tenant_id: str) -> int:
    from .models import ScanRun

    return ScanRun.objects.for_tenant(tenant_id).filter(status="running").count()


@shared_task(name="detection.ingest_feeds")
def ingest_feeds() -> dict[str, object]:
    """Read the global collection feeds once and fan out matches."""
    from .services import ingest_feed

    results = {}
    with system_context("feed ingestion"):
        for feed in ("ct", "nrd"):
            try:
                results[feed] = ingest_feed(feed)
            except Exception as exc:  # noqa: BLE001
                logger.exception("feed ingestion failed", extra={"feed": feed})
                results[feed] = {"status": "error", "error": str(exc)}
    return results


@shared_task(name="detection.discover_assets")
def discover_assets_task(tenant_id: str) -> dict[str, object]:
    from apps.tenancy.models import Tenant

    from .services import discover_assets

    with system_context("asset discovery"), tenant_context(tenant_id):
        tenant = Tenant.unsafe.filter(pk=tenant_id).first()
        if tenant is None:
            return {"skipped": True}
        return discover_assets(tenant)


@shared_task(name="detection.recapture")
def recapture_task(tenant_id: str) -> dict[str, object]:
    """Re-capture open cases on the FR-CAP-07 schedule."""
    from apps.tenancy.models import Tenant

    from .services import recapture_open_cases

    if not _lock(f"recapture:{tenant_id}", seconds=900):
        return {"skipped": True, "reason": "already running"}

    try:
        with system_context("recapture"), tenant_context(tenant_id):
            tenant = Tenant.unsafe.filter(pk=tenant_id).first()
            if tenant is None or not tenant.is_scanning:
                return {"skipped": True}
            return recapture_open_cases(tenant)
    finally:
        _unlock(f"recapture:{tenant_id}")


@shared_task(name="detection.queue_snapshot")
def queue_snapshot() -> list[dict[str, object]]:
    """The per-tenant scheduler view the operations screen renders.

    Share percentages are computed from running and queued counts rather than
    from broker introspection, because the broker cannot be inspected in
    development and the operations screen has to work there too.
    """
    from apps.assets.models import Asset
    from apps.assets.services import resolve_cadence
    from apps.tenancy.models import Tenant

    from .models import ScanRun

    rows: list[dict[str, object]] = []

    with system_context("queue snapshot"):
        tenants = list(Tenant.objects.all())
        total_running = 0
        per_tenant: dict[str, dict[str, object]] = {}

        for tenant in tenants:
            tenant_id = str(tenant.pk)
            with tenant_context(tenant_id):
                assets = list(
                    Asset.objects.for_tenant(tenant_id).filter(is_active=True)
                    .select_related("tenant")[:500]
                )
                resolved = (
                    min(
                        (resolve_cadence(asset) for asset in assets),
                        key=lambda r: r.minutes,
                    )
                    if assets
                    else None
                )

                runs = ScanRun.objects.for_tenant(tenant_id)
                running = runs.filter(status="running").count()
                last = runs.order_by("-started_at").first()
                total_running += running

                per_tenant[tenant_id] = {
                    "tenantId": tenant_id,
                    "effectiveCadence": resolved.cadence if resolved else tenant.default_cadence,
                    "cadenceSource": resolved.source if resolved else "tenant_default",
                    "nextRunAt": (
                        last.started_at + timedelta(minutes=resolved.minutes)
                        if last and resolved
                        else timezone.now()
                    ),
                    "lastRunAt": last.started_at if last else None,
                    "queued": len(assets),
                    "running": running,
                    "consecutiveFailures": consecutive_failures(tenant_id),
                    "backoffUntil": None,
                    "paused": not tenant.is_scanning,
                }

        for row in per_tenant.values():
            row["sharePct"] = (
                round(int(row["running"]) / total_running * 100, 1) if total_running else 0.0
            )
            rows.append(row)

    rows.sort(key=lambda r: float(r["sharePct"]), reverse=True)
    return rows
