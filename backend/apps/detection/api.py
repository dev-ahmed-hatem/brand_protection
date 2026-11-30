"""Scan, candidate and operations endpoints (FR-SCH-07, FR-ADM)."""

from __future__ import annotations

from typing import Any

from django.http import HttpRequest

from apps.accounts.permissions import require
from apps.common.auth import current_user, operator_scope, session_auth
from apps.common.errors import Conflict, ValidationFailed
from apps.common.schemas import CamelRouter, CamelSchema
from apps.tenancy.services import get_tenant

from . import services
from .models import Candidate, ScanRun
from .tasks import RECAPTURE_LOCK_SECONDS, exclusive

detection_router = CamelRouter(auth=session_auth)


class ScanRunOut(CamelSchema):
    """Mirrors ScanRun in frontend/src/lib/types.ts.

    ``finished_at`` is declared because django-ninja filters a response
    through this schema and silently drops what it does not name:
    :func:`scan_run_out` has always built the key and it has never left the
    building. A run with no finish time cannot be told from one still running
    except by its status, which is the thing a caller wants to cross-check.
    """

    id: str
    tenant_id: str
    trigger: str
    started_at: Any
    finished_at: Any = None
    duration_sec: float
    status: str
    assets_checked: int
    candidates: int
    findings_raised: int
    errors: int
    source: str
    provider: str
    error_summary: str = ""


class ManualScanIn(CamelSchema):
    asset_ids: list[str] | None = None
    #: Lowered in a demo so a manual scan finishes while somebody is watching;
    #: the scheduled path uses the configured cap. Bounded by
    #: ``MANUAL_PERMUTATION_CAP`` in the handler rather than here, so the
    #: refusal can say why the bound exists instead of reading as a schema
    #: complaint about a number.
    permutation_cap: int | None = None


def scan_run_out(run: ScanRun) -> dict[str, Any]:
    return {
        "id": str(run.pk),
        "tenantId": str(run.tenant_id),
        "trigger": run.trigger,
        "startedAt": run.started_at,
        "finishedAt": run.finished_at,
        "durationSec": round(run.duration_seconds, 1),
        "status": run.status,
        "assetsChecked": run.assets_checked,
        "candidates": run.candidates_found,
        "findingsRaised": run.findings_raised,
        "errors": run.errors,
        "source": run.source,
        "provider": run.provider,
        "errorSummary": run.error_summary,
    }


@detection_router.get("/scans", response=list[ScanRunOut])
def list_scans(request: HttpRequest, tenant: str | None = None, limit: int = 50):  # type: ignore[no-untyped-def]
    require("operations.view")

    with operator_scope(request, tenant, reason="scan history") as scoped:
        qs = (
            ScanRun.objects.for_tenant(scoped)
            if scoped
            else ScanRun.objects.all()
        )
        return [scan_run_out(run) for run in qs.order_by("-started_at")[:limit]]


@detection_router.get("/scans/{run_id}", response=ScanRunOut)
def get_scan(request: HttpRequest, run_id: str):  # type: ignore[no-untyped-def]
    """One scan run, by id.

    Exists so the outcome of a manual scan is a *link* rather than something
    a screen has to remember. The trigger redirects carrying the run id and
    this is what that page reads, so the result survives a reload, can be
    sent to somebody else, and is re-read live rather than restated from the
    query string.
    """
    require("operations.view")

    with operator_scope(request, reason="scan run"):
        # Plain ``objects`` inside the cross-tenant block, as the candidates
        # read below does: the widening is the context manager's, not the
        # queryset's, so it stays audited and fails closed without one.
        run = ScanRun.objects.filter(pk=run_id).first()
        if run is None:
            from apps.common.errors import NotFound

            raise NotFound(f"No scan run {run_id}")

    return scan_run_out(run)


@detection_router.post("/scans", response=dict)
def run_manual_scan(request: HttpRequest, tenant: str, payload: ManualScanIn):  # type: ignore[no-untyped-def]
    """Trigger a scan now (FR-SCH-07, trigger ``manual``).

    Runs inline rather than queued, because the operator who pressed the
    button is waiting for the result. With Celery eager in development the
    two paths are the same anyway.

    It takes the scheduler's own per-tenant lock, so pressing this while a
    pass is already running is refused rather than run alongside it. See
    :func:`apps.detection.tasks.exclusive` for what the collision costs.
    """
    require("asset.configure")

    cap = payload.permutation_cap
    if cap is not None and not 1 <= cap <= services.MANUAL_PERMUTATION_CAP:
        # Zero is the quiet one: ``permutation_cap or settings.PERMUTATION_CAP``
        # reads a falsy cap as "unset", so a cap of 0 would run the full
        # configured cap inline rather than nothing at all.
        raise ValidationFailed(
            "A manual scan generates between 1 and "
            f"{services.MANUAL_PERMUTATION_CAP} permutations per asset. It "
            "runs while you wait, so the ceiling is what keeps the press "
            "useful; the scheduled pass uses the configured cap.",
            message_ar=(
                "الفحص اليدوي "
                "يولّد بين ١ و"
                f"{services.MANUAL_PERMUTATION_CAP} "
                "تبديلاً لكل "
                "أصل، لأنّه "
                "يُنفّذ أثناء "
                "انتطارك. أمّا "
                "الفحص المجدول "
                "فيستخدم الحد "
                "المضبوط."
            ),
            field="permutationCap",
        )

    with operator_scope(request, tenant, reason="manual scan"), exclusive(
        f"scan:{tenant}"
    ) as held:
        if not held:
            raise Conflict(
                "A scan is already running for this client. Two passes at "
                "once would count one detection twice on every case both of "
                "them see.",
                message_ar=(
                    "هناك فحص قيد "
                    "التنفيذ لهذا "
                    "العميل بالفعل، "
                    "وتشغيل فحصين "
                    "معاً يحسب الرصد "
                    "مرتين على كل "
                    "حالة يراها "
                    "كلاهما."
                ),
            )

        summary = services.run_scan(
            get_tenant(tenant),
            trigger=ScanRun.Trigger.MANUAL,
            asset_ids=payload.asset_ids,
            triggered_by_id=str(current_user(request).pk),
            permutation_cap=cap,
        )
        return {
            "run": scan_run_out(summary.run),
            "candidates": summary.candidates,
            "raised": summary.raised,
            "updated": summary.updated,
            "rejected": summary.rejected,
            "errors": summary.errors[:10],
        }


@detection_router.get("/scans/{run_id}/candidates", response=dict)
def run_candidates(  # type: ignore[no-untyped-def]
    request: HttpRequest, run_id: str, rejected_only: bool = False, limit: int = 200
):
    """The candidates one scan produced, rejections included.

    Rejections are the useful half: "why did we not raise this?" is asked far
    more often than it sounds, and the reason is recorded rather than derived.
    """
    require("operations.view")

    with operator_scope(request, reason="scan candidates"):
        run = ScanRun.objects.filter(pk=run_id).first()
        if run is None:
            from apps.common.errors import NotFound

            raise NotFound(f"No scan run {run_id}")

    from apps.common.context import tenant_context

    with tenant_context(str(run.tenant_id)):
        qs = Candidate.objects.filter(scan_run_id=run_id)
        if rejected_only:
            qs = qs.exclude(rejected_reason="")

        total = qs.count()
        rows = qs.select_related("asset").order_by("-observed_at")[:limit]

        return {
            "total": total,
            "items": [
                {
                    "id": str(c.pk),
                    "rawValue": c.raw_value,
                    "normalisedValue": c.normalised_value,
                    "source": c.source,
                    "permutationKind": c.permutation_kind,
                    "observedAt": c.observed_at,
                    "raised": c.raised,
                    "rejectedReason": c.rejected_reason or None,
                    "rejectedDetail": c.rejected_detail or None,
                    "asset": c.asset.label if c.asset else None,
                }
                for c in rows
            ],
        }


@detection_router.get("/queues", response=list[dict])
def queues(request: HttpRequest):  # type: ignore[no-untyped-def]
    """The per-tenant scheduler view (FR-SCH-05).

    Mirrors TenantQueue on the frontend. Share percentages come from running
    and queued counts rather than from broker introspection, because the
    broker cannot be inspected in development and this screen has to work
    there too.
    """
    require("operations.view")

    from .tasks import queue_snapshot

    with operator_scope(request, reason="scheduler view"):
        return queue_snapshot()


@detection_router.get("/workers", response=dict)
def workers(request: HttpRequest):  # type: ignore[no-untyped-def]
    """The worker classes and how work is actually being executed.

    Architecture §2.2 separates workers by risk, resource profile and failure
    mode, and the operations screen is where an operator checks that. The
    ``broker`` field is the honest part: in development Celery runs eagerly
    in-process, and a screen implying six separate workers when there is one
    Python process would be describing a deployment that does not exist.
    """
    require("operations.view")

    from django.conf import settings as dj

    from .tasks import consecutive_failures

    eager = bool(getattr(dj, "CELERY_TASK_ALWAYS_EAGER", False))

    # Depth per queue, read from the scan runs rather than from the broker:
    # the broker cannot be inspected when Celery is eager, and this screen
    # has to work in development too.
    from .models import ScanRun

    running = ScanRun.objects.unscoped().filter(status=ScanRun.Status.RUNNING).count()

    # `up` and `total` are honest about the deployment. Eager means one
    # process doing everything, so claiming six live workers would be
    # describing infrastructure that is not there.
    live = 0 if eager else 1

    classes = [
        {
            "id": "scan",
            "label": "Scan workers",
            "labelAr": "عوامل الفحص",
            "up": live,
            "total": live,
            "queue": running,
            "purpose": "Permutations, CT, NRD, RDAP, DNS",
            "purposeAr": "التباديل وسجلات الشهادات والنطاقات الجديدة وبيانات التسجيل",
            "whySeparate": (
                "Long-running, network-bound and bursty; needs its own "
                "concurrency and rate-limit budget."
            ),
        },
        {
            "id": "capture",
            "label": "Capture workers",
            "labelAr": "عوامل الالتقاط",
            "up": live,
            "total": live,
            "queue": 0,
            "purpose": "Isolated headless browser",
            "purposeAr": "متصفح معزول بلا واجهة",
            "whySeparate": (
                "Executes a browser against hostile content, so it is sandboxed "
                "and resource-capped on its own."
            ),
        },
        {
            "id": "enrich",
            "label": "Enrichment workers",
            "labelAr": "عوامل الإثراء",
            "up": live,
            "total": live,
            "queue": 0,
            "purpose": "Perceptual hashing, image embeddings, external lookups",
            "purposeAr": "البصمات البصرية والتمثيلات الصورية والاستعلامات الخارجية",
            "whySeparate": (
                "Holds an image model in memory; keeping it out of the web tier "
                "saves about a gigabyte there."
            ),
        },
        {
            "id": "agent",
            "label": "Agent workers",
            "labelAr": "عوامل الذكاء الاصطناعي",
            "up": live,
            "total": live,
            "queue": 0,
            "purpose": "Model invocations",
            "purposeAr": "استدعاءات النموذج",
            "whySeparate": (
                "Calls a paid external API with its own latency and spend "
                "profile, and must be independently pausable — which is also "
                "the fallback mechanism (FR-AI-10)."
            ),
        },
        {
            "id": "notify",
            "label": "Mail and webhook workers",
            "labelAr": "عوامل البريد ونقاط الاستقبال",
            "up": live,
            "total": live,
            "queue": 0,
            "purpose": "Mail, webhooks, CEF",
            "purposeAr": "البريد ونقاط الاستقبال وسجلات CEF",
            "whySeparate": (
                "Must be reliable and ordered for mail, so it gets its own "
                "retry semantics."
            ),
        },
        {
            "id": "beat",
            "label": "Scheduler",
            "labelAr": "المُجدول",
            "up": live,
            "total": live,
            "queue": 0,
            "purpose": "Per-tenant schedules",
            "purposeAr": "جداول الفحص لكل عميل",
            "whySeparate": "Single-instance scheduler. Must never run twice.",
        },
    ]

    from apps.tenancy.services import scanning_tenant_ids

    failing = [
        {"tenantId": tenant_id, "consecutiveFailures": consecutive_failures(tenant_id)}
        for tenant_id in scanning_tenant_ids()
        if consecutive_failures(tenant_id) > 0
    ]

    return {
        "broker": {
            "mode": "eager (in-process)" if eager else "redis",
            "url": "memory://" if eager else str(dj.CELERY_BROKER_URL).split("@")[-1],
            "eager": eager,
            "note": (
                "Tasks run inline in this process. The call sites are identical "
                "to production; only the transport differs."
                if eager
                else "Tasks are dispatched to per-tenant queues and consumed "
                "round-robin (FR-SCH-05)."
            ),
            "noteAr": (
                "تُنفَّذ المهام داخل العملية نفسها؛ نقاط الاستدعاء مطابقة للإنتاج."
                if eager
                else "تُوزَّع المهام على قوائم كل عميل وتُستهلك بالتدوير."
            ),
        },
        "failureThreshold": dj.SCAN_FAILURE_ALERT_THRESHOLD,
        "failing": failing,
        "classes": classes,
    }


@detection_router.get("/feeds", response=list[dict])
def feeds(request: HttpRequest):  # type: ignore[no-untyped-def]
    """Collection feed cursors and their health.

    A feed that has not advanced is the difference between "nothing new" and
    "nothing arriving" — the distinction FR-API-07 exists for — so the cursor
    position and the consecutive failure count are both shown.
    """
    require("operations.view")

    from .models import FeedCursor

    return [
        {
            "feed": cursor.feed,
            "position": cursor.position or None,
            "lastRunAt": cursor.last_run_at,
            "lastSuccessAt": cursor.last_success_at,
            "consecutiveFailures": cursor.consecutive_failures,
            "lastError": cursor.last_error or None,
            "recordsSeen": cursor.records_seen,
        }
        for cursor in FeedCursor.objects.all()
    ]


@detection_router.post("/feeds/{feed}/ingest", response=dict)
def ingest(request: HttpRequest, feed: str):  # type: ignore[no-untyped-def]
    """Read one global feed now and fan matches out to every tenant."""
    require("platform.configure")
    return services.ingest_feed(feed)


@detection_router.post("/recapture", response=dict)
def recapture(request: HttpRequest, tenant: str):  # type: ignore[no-untyped-def]
    """Re-capture open cases on the FR-CAP-07 schedule.

    Shares the scheduled pass's lock, so a manual press during one is refused
    rather than racing it: both would ask the capture provider for the same
    hosts and each would decide on its own whether the result is a material
    change worth storing.
    """
    require("asset.configure")

    with operator_scope(request, tenant, reason="recapture"), exclusive(
        f"recapture:{tenant}", seconds=RECAPTURE_LOCK_SECONDS
    ) as held:
        if not held:
            raise Conflict(
                "A re-capture pass is already running for this client.",
                message_ar=(
                    "هناك جولة "
                    "التقاط قيد "
                    "التنفيذ لهذا "
                    "العميل بالفعل."
                ),
            )

        return services.recapture_open_cases(get_tenant(tenant))


@detection_router.get("/permutations/preview", response=dict)
def preview_permutations(request: HttpRequest, value: str, cap: int = 200):  # type: ignore[no-untyped-def]
    """Preview what a brand term or domain expands to (FR-DOM-01 … 03).

    Exists so an operator configuring an asset can see what will actually be
    monitored, and see which classes the cap is dropping — FR-DOM-03 requires
    a documented generation priority, and this is where it becomes visible
    rather than documented only on paper.
    """
    require("asset.configure")

    from .permutations import CLASS_PRIORITY, class_counts, generate, is_confusable

    permutations = generate(value if "." in value else f"{value}.com", cap=cap)
    uncapped = generate(value if "." in value else f"{value}.com", cap=1_000_000)

    return {
        "value": value,
        "cap": cap,
        "generated": len(permutations),
        "available": len(uncapped),
        "priority": CLASS_PRIORITY,
        "classCounts": class_counts(permutations),
        "droppedClasses": sorted(
            set(class_counts(uncapped)) - set(class_counts(permutations))
        ),
        "sample": [
            {
                "value": p.value,
                "kind": p.kind,
                "confusable": is_confusable(p.value),
            }
            for p in permutations[:60]
        ],
    }
