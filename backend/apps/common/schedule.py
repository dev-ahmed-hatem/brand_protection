"""The periodic work, in one place, for two runners.

Before this, nothing was scheduled at all. ``CELERY_BEAT_SCHEDULER`` named a
scheduler and ``django_celery_beat`` was installed, but no ``PeriodicTask`` row
was ever created and no ``CELERY_BEAT_SCHEDULE`` existed — so
``dispatch_due_scans``, the fair per-tenant scan scheduler, ran only when an
operator pressed a button. A platform whose whole proposition is continuous
monitoring was monitoring on demand.

There are two runners because there are two kinds of host:

* **With a worker**: ``celery -A config beat`` reads ``CELERY_BEAT_SCHEDULE``,
  built from :data:`JOBS` by :func:`beat_schedule`.
* **With cron only** (PythonAnywhere's Scheduled Tasks, or a VPS before Redis
  exists): ``manage.py run_due_jobs`` fires on the host's cadence and uses the
  ``every`` interval here to decide which jobs are actually due, recording each
  run in ``PeriodicJobRun``.

Keeping one definition is the point. Two lists drift, and the way they drift is
that a job is added to the one the deployment in front of you does not use.

**On the cadences.** Each is derived from the deadline it serves rather than
chosen for roundness:

* ``escalation.expire_due`` is the tightest, because the default hold window is
  30 minutes (``DEFAULT_HOLD_MINUTES``) and a sweep that runs every 5 minutes
  bounds the lateness of a timeout decision to 5 minutes.
* ``detection.dispatch_due_scans`` runs every 15 minutes and decides nothing
  itself — it compares each tenant's own cadence against its last run, so the
  interval here is the *resolution* of the schedule, not its frequency. The
  fastest package cadence is hourly, so 15 minutes is four times finer than the
  tightest promise.
* ``comms.poll_mailboxes`` every 10 minutes: provider replies move case state,
  and AC-M3-04 threading is only useful if the reply arrives while anyone is
  still looking.
* ``detection.dispatch_social_scans`` every 6 hours, which is as often as it is
  worth running: the social sources are quota-limited per *day* rather than per
  minute — YouTube's 10,000 units is a hundred searches — and results are cached
  for a day, so a tighter interval would spend the quota re-reading an answer it
  already had. Four passes a day is the most that can tell you anything new.
* ``audit.run_integrity_check`` weekly, because it verifies every audit chain
  and every evidence object across every tenant. On the demonstration data that
  is 8,558 records and 1,332 objects; it is a compliance artefact, not a
  heartbeat, and FR-AUD-06 also exposes it as a control an auditor can start.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta


@dataclass(frozen=True, slots=True)
class Job:
    """One scheduled task.

    ``task`` is the Celery task name, which is also the key in
    ``PeriodicJobRun`` — one vocabulary, so a job cannot be scheduled under one
    name and recorded under another.
    """

    task: str
    every: timedelta
    #: What it is for, in a sentence, shown by ``run_due_jobs --list``.
    purpose: str
    #: False for work that is useful but not load-bearing, so a constrained
    #: host can run ``--only-essential`` and still be correct.
    essential: bool = True

    @property
    def seconds(self) -> int:
        return int(self.every.total_seconds())


JOBS: tuple[Job, ...] = (
    Job(
        "escalation.expire_due",
        timedelta(minutes=5),
        "Close hold windows that have elapsed, under the tenant's timeout policy.",
    ),
    Job(
        "escalation.notify_secondary",
        timedelta(minutes=5),
        "Notify the second contact tier once the primary's share of the hold has passed.",
    ),
    Job(
        "integrations.retry_webhooks",
        timedelta(minutes=5),
        "Re-attempt webhook deliveries that failed, within the attempt ceiling.",
    ),
    Job(
        "comms.poll_mailboxes",
        timedelta(minutes=10),
        "Read provider replies and thread them onto the submission that provoked them.",
    ),
    Job(
        "detection.dispatch_due_scans",
        timedelta(minutes=15),
        "Queue a scan for every tenant whose cadence is due, most overdue first.",
    ),
    Job(
        "integrations.refresh_health",
        timedelta(minutes=15),
        "Re-read every adapter's health so the connector registry is not stale.",
        essential=False,
    ),
    Job(
        "takedown.escalate_overdue",
        timedelta(hours=1),
        "Escalate submissions past their playbook's response window.",
    ),
    Job(
        "detection.ingest_feeds",
        timedelta(hours=1),
        "Read the global collection feeds and fan matches out to tenants.",
    ),
    Job(
        "integrations.roll_counters",
        timedelta(hours=1),
        "Roll the 24-hour delivery and rate-limit counters.",
        essential=False,
    ),
    Job(
        "reporting.expire_exports",
        timedelta(hours=1),
        "Expire findings exports past their link lifetime (FR-FDB-04).",
    ),
    Job(
        "detection.dispatch_recaptures",
        timedelta(hours=6),
        "Re-capture open cases so a removal is observed rather than assumed.",
    ),
    Job(
        "detection.dispatch_social_scans",
        timedelta(hours=6),
        "Sweep the social platforms, app stores and marketplaces for each tenant.",
    ),
    Job(
        "detection.dispatch_discovery",
        timedelta(hours=24),
        "Passive subdomain and asset discovery per tenant (CT and DNS only).",
    ),
    Job(
        "comms.verify_mailboxes",
        timedelta(hours=24),
        "Re-check SPF, DKIM and DMARC on the sending domain (AC-M0-06).",
        essential=False,
    ),
    Job(
        "takedown.recompute_outcomes",
        timedelta(hours=24),
        "Recompute each playbook's 90-day submission and removal figures.",
        essential=False,
    ),
    Job(
        "audit.run_integrity_check",
        timedelta(days=7),
        "Verify every audit chain and evidence object across every tenant.",
        essential=False,
    ),
)

JOBS_BY_NAME: dict[str, Job] = {job.task: job for job in JOBS}


def beat_schedule() -> dict[str, dict[str, object]]:
    """``CELERY_BEAT_SCHEDULE``, derived from :data:`JOBS`.

    Keyed by task name rather than by a separate label, so a schedule entry and
    the job it schedules cannot be given different names.
    """
    return {
        job.task: {"task": job.task, "schedule": job.every.total_seconds()}
        for job in JOBS
    }
