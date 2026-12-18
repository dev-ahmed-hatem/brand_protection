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
from collections.abc import Iterator
from contextlib import contextmanager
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
#: Shorter than a scan lock: a re-capture pass is bounded by its own
#: ``max_cases`` rather than by the permutation space.
RECAPTURE_LOCK_SECONDS = 900
MAX_CONCURRENT_SCANS_PER_TENANT = 2


def _lock(key: str, *, seconds: int = SCAN_LOCK_SECONDS) -> bool:
    """Acquire a non-blocking lock. ``cache.add`` is atomic on every backend."""
    return bool(cache.add(f"lock:{key}", timezone.now().isoformat(), timeout=seconds))


def _unlock(key: str) -> None:
    cache.delete(f"lock:{key}")


@contextmanager
def exclusive(key: str, *, seconds: int = SCAN_LOCK_SECONDS) -> Iterator[bool]:
    """Hold ``key`` for the duration of the block, or yield ``False`` at once.

    One lock namespace for the scheduler and for the operator pressing "run
    now", which is the point of it being public rather than private: the two
    paths *have* to collide. Two concurrent passes over one tenant do not
    produce duplicate cases — ``open_or_update_case`` is idempotent on
    identity — they produce a doubled ``detections`` count on every case both
    passes see, and that is a number a client reads in a report.

    The lock is released only by the holder, so a caller that was refused it
    cannot end its own block by freeing somebody else's.
    """
    held = _lock(key, seconds=seconds)
    try:
        yield held
    finally:
        if held:
            _unlock(key)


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

    with exclusive(f"scan:{tenant_id}") as held:
        if not held:
            # Already running. Skipping is correct rather than queueing: the
            # running pass will see whatever this one would have seen.
            return {
                "skipped": True,
                "reason": "a scan is already running for this tenant",
            }

        try:
            with system_context("scheduled scan"), tenant_context(tenant_id):
                # `objects`, not `unsafe`: Tenant is the root of the
                # isolation hierarchy rather than a row inside it, so it
                # has one ordinary manager. `Tenant.unsafe` never existed,
                # and every task in this module reached for it — which is
                # why the whole scheduled scan path raised AttributeError
                # the first time anything called it. The same mistake was
                # already found once in apps/comms/api.py.
                tenant = Tenant.objects.filter(pk=tenant_id).first()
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

        tenant = Tenant.objects.filter(pk=tenant_id).first()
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


@shared_task(
    name="detection.social_scan_tenant",
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=60,
    retry_backoff_max=3600,
    retry_jitter=True,
    max_retries=3,
)
def social_scan_tenant(self, tenant_id: str, *, trigger: str = "scheduled"):  # type: ignore[no-untyped-def]
    """Run one social, app-store and marketplace pass for one tenant.

    Takes its own lock rather than sharing the domain scan's. The two passes
    touch entirely different external services — registries on one side, social
    APIs on the other — so there is no reason a domain sweep should block a
    social one, and a shared lock would mean a fifty-minute domain scan
    suppressed every social pass for the duration.
    """
    from apps.tenancy.models import Tenant

    from .social import run_social_scan

    with exclusive(f"social:{tenant_id}") as held:
        if not held:
            return {
                "skipped": True,
                "reason": "a social scan is already running for this tenant",
            }

        try:
            with system_context("scheduled social scan"), tenant_context(tenant_id):
                tenant = Tenant.objects.filter(pk=tenant_id).first()
                if tenant is None:
                    return {"skipped": True, "reason": "tenant not found"}
                if not tenant.is_scanning:
                    return {"skipped": True, "reason": f"tenant is {tenant.lifecycle}"}

                summary = run_social_scan(tenant, trigger=trigger)
                _reset_failures(tenant_id)

                return {
                    "tenantId": tenant_id,
                    "status": summary.run.status,
                    "candidates": summary.candidates,
                    "raised": summary.raised,
                    "updated": summary.updated,
                    "rejected": summary.rejected,
                    "sources": summary.notes,
                }
        except Exception:
            _note_failure(tenant_id)
            raise


@shared_task(name="detection.dispatch_social_scans")
def dispatch_social_scans() -> dict[str, object]:
    """Queue a social pass for every tenant that has something to look for.

    Deliberately simpler than :func:`dispatch_due_scans`, and the reason is the
    cost model rather than laziness. Domain scanning is dispatched by fairness
    because every tenant competes for the same RDAP budget against the same
    registries, and the tenant that has waited longest must go first. Social
    sources are quota-limited per *day* rather than per minute, and the result
    is cached for a day anyway, so a tenant scanned at six hours past due is
    indistinguishable from one scanned on time. A fair-ordering pass here would
    be machinery serving no decision.

    Tenants with no handle-like or brand-term asset are skipped with a reason,
    rather than producing a run that swept nothing and reported success.
    """
    from apps.assets.models import Asset
    from apps.tenancy.services import scanning_tenant_ids

    from .social import SCANNED_TYPES

    queued: list[str] = []
    skipped: list[dict[str, object]] = []

    with system_context("social scan scheduler"):
        tenant_ids = scanning_tenant_ids()

        for tenant_id in tenant_ids:
            with tenant_context(tenant_id):
                has_assets = (
                    Asset.objects.for_tenant(tenant_id)
                    .filter(is_active=True, asset_type__in=SCANNED_TYPES)
                    .exists()
                )
            if not has_assets:
                skipped.append(
                    {
                        "tenantId": tenant_id,
                        "reason": "no brand term, handle, executive or app identifier",
                    }
                )
                continue

            from config.celery import tenant_queue

            social_scan_tenant.apply_async(
                args=[tenant_id],
                kwargs={"trigger": "scheduled"},
                queue=tenant_queue("scan", tenant_id),
            )
            queued.append(tenant_id)

    return {"queued": queued, "skipped": skipped, "consideredTenants": len(tenant_ids)}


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
        tenant = Tenant.objects.filter(pk=tenant_id).first()
        if tenant is None:
            return {"skipped": True}
        return discover_assets(tenant)


@shared_task(name="detection.recapture")
def recapture_task(tenant_id: str) -> dict[str, object]:
    """Re-capture open cases on the FR-CAP-07 schedule."""
    from apps.tenancy.models import Tenant

    from .services import recapture_open_cases

    with exclusive(f"recapture:{tenant_id}", seconds=RECAPTURE_LOCK_SECONDS) as held:
        if not held:
            return {"skipped": True, "reason": "already running"}

        with system_context("recapture"), tenant_context(tenant_id):
            tenant = Tenant.objects.filter(pk=tenant_id).first()
            if tenant is None or not tenant.is_scanning:
                return {"skipped": True}
            return recapture_open_cases(tenant)


@shared_task(name="detection.dispatch_recaptures")
def dispatch_recaptures() -> dict[str, object]:
    """Fan the FR-CAP-07 re-capture schedule out across scanning tenants.

    ``recapture_task`` takes a tenant id, so a scheduler has nothing to call:
    the per-tenant form cannot be a cron entry. This is the half that can be,
    and it exists for the same reason ``dispatch_due_scans`` does.

    Idempotent against itself — ``recapture_task`` holds a per-tenant lock and
    reports ``skipped`` rather than running a second pass beside the first.
    """
    from apps.tenancy.services import scanning_tenant_ids
    from config.celery import tenant_queue

    dispatched: list[str] = []
    with system_context("recapture scheduler"):
        for tenant_id in scanning_tenant_ids():
            recapture_task.apply_async(
                args=[tenant_id], queue=tenant_queue("scan", tenant_id)
            )
            dispatched.append(tenant_id)

    return {"dispatched": dispatched}


@shared_task(name="detection.dispatch_discovery")
def dispatch_discovery() -> dict[str, object]:
    """Fan passive asset discovery out across scanning tenants (FR-EASM-01).

    Same shape and same reason as :func:`dispatch_recaptures`. Discovery is
    passive — certificate transparency and DNS only (D-16) — so the cost of
    running it on a tenant with nothing new is a cache hit.
    """
    from apps.tenancy.services import scanning_tenant_ids
    from config.celery import tenant_queue

    dispatched: list[str] = []
    with system_context("discovery scheduler"):
        for tenant_id in scanning_tenant_ids():
            discover_assets_task.apply_async(
                args=[tenant_id], queue=tenant_queue("scan", tenant_id)
            )
            dispatched.append(tenant_id)

    return {"dispatched": dispatched}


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
