"""Run the periodic work that is due, for a host with cron but no Celery beat.

PythonAnywhere offers Scheduled Tasks and no long-running scheduler process; a
small VPS has crontab before it has Redis. Both can call this on a fixed
cadence — every five minutes is the useful floor — and it decides for itself
which of ``apps.common.schedule.JOBS`` are actually due, from the interval each
job declares and the last run recorded in ``PeriodicJobRun``.

So the same list drives both runners. A deployment that later gains a worker
starts ``celery -A config beat`` and stops this cron entry; nothing about the
jobs changes.

**Why a table rather than the cache.** A cache is permitted to forget, and the
consequence of forgetting here is re-running the weekly integrity sweep over
every audit chain and every evidence object in the platform. The marker has to
be durable or the schedule is not one.

**Tasks are called, not queued.** Under ``CELERY_TASK_ALWAYS_EAGER`` — which is
how a worker-less host is configured — ``.delay()`` would execute inline
anyway; calling the registered task directly makes that explicit and keeps the
traceback attached to this process rather than to a task result nobody reads. A
deployment with a real worker should not be using this command at all.

Usage::

    manage.py run_due_jobs                  # everything due
    manage.py run_due_jobs --list           # what exists and when it last ran
    manage.py run_due_jobs --only-essential
    manage.py run_due_jobs --job detection.dispatch_due_scans --force
"""

from __future__ import annotations

import time
from typing import Any

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.common.models import PeriodicJobRun
from apps.common.schedule import JOBS, JOBS_BY_NAME, Job


class Command(BaseCommand):
    help = "Run scheduled jobs that are due. For hosts with cron but no Celery beat."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument(
            "--job",
            action="append",
            default=[],
            metavar="TASK",
            help="Run only this task name. Repeatable.",
        )
        parser.add_argument(
            "--only-essential",
            action="store_true",
            help=(
                "Skip jobs marked non-essential - health refreshes, counter "
                "rolls, the integrity sweep. A constrained host stays correct "
                "without them."
            ),
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="Ignore the interval and run the selected jobs now.",
        )
        parser.add_argument(
            "--list",
            action="store_true",
            help="Print the schedule and each job's last run, and do nothing else.",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Say what would run, without running it.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        if options["list"]:
            self._list()
            return

        selected = self._select(options)
        if not selected:
            self.stdout.write("Nothing due.")
            return

        if options["dry_run"]:
            for job in selected:
                self.stdout.write(f"would run  {job.task}")
            return

        failures = 0
        for job in selected:
            if not self._run(job):
                failures += 1

        if failures:
            # A non-zero exit so a cron wrapper or an uptime check notices. The
            # other jobs still ran: one failing sweep must not stop the scan
            # scheduler, which is the job a client would actually miss.
            raise CommandError(f"{failures} job(s) failed; see the output above.")

    # -- Selection ---------------------------------------------------------

    def _select(self, options: dict[str, Any]) -> list[Job]:
        names: list[str] = options["job"]
        if names:
            unknown = [n for n in names if n not in JOBS_BY_NAME]
            if unknown:
                raise CommandError(
                    f"Unknown job(s): {', '.join(unknown)}. "
                    f"Known: {', '.join(sorted(JOBS_BY_NAME))}"
                )
            candidates = [JOBS_BY_NAME[n] for n in names]
        else:
            candidates = list(JOBS)

        if options["only_essential"]:
            candidates = [job for job in candidates if job.essential]

        if options["force"]:
            return candidates

        return [job for job in candidates if self._is_due(job)]

    def _is_due(self, job: Job) -> bool:
        row = PeriodicJobRun.objects.filter(job=job.task).first()
        if row is None or row.last_started_at is None:
            return True
        elapsed = (timezone.now() - row.last_started_at).total_seconds()
        return elapsed >= job.seconds

    # -- Running -----------------------------------------------------------

    def _run(self, job: Job) -> bool:
        """Run one job. Returns whether it succeeded."""
        row = self._claim(job)
        if row is None:
            self.stdout.write(f"skipped    {job.task} (already running)")
            return True

        started = time.monotonic()
        try:
            result = self._call(job.task)
        except Exception as exc:  # noqa: BLE001 - one job must not stop the rest
            elapsed_ms = int((time.monotonic() - started) * 1000)
            PeriodicJobRun.objects.filter(pk=row.pk).update(
                last_finished_at=timezone.now(),
                last_status=PeriodicJobRun.Status.FAILED,
                last_error=f"{type(exc).__name__}: {exc}"[:4000],
                last_detail="",
            )
            self.stderr.write(
                self.style.ERROR(f"failed     {job.task} after {elapsed_ms} ms: {exc}")
            )
            return False

        elapsed_ms = int((time.monotonic() - started) * 1000)
        PeriodicJobRun.objects.filter(pk=row.pk).update(
            last_finished_at=timezone.now(),
            last_status=PeriodicJobRun.Status.OK,
            last_detail=str(result)[:4000],
            last_error="",
        )
        self.stdout.write(f"ran        {job.task} in {elapsed_ms} ms - {result}")
        return True

    def _claim(self, job: Job) -> PeriodicJobRun | None:
        """Mark the job running, or decline if another process got there first.

        Two scheduled runs overlapping is not hypothetical: a job that takes
        longer than the cron interval overlaps itself. The claim is one row
        update inside a transaction, so the second process reads the first
        one's ``running`` and leaves it alone.

        ``run_count`` increments on the claim rather than on completion,
        because a job that crashed halfway still ran.
        """
        with transaction.atomic():
            row, _ = PeriodicJobRun.objects.select_for_update().get_or_create(
                job=job.task
            )
            if row.last_status == PeriodicJobRun.Status.RUNNING:
                stale_after = max(job.seconds * 3, 3600)
                age = (
                    (timezone.now() - row.last_started_at).total_seconds()
                    if row.last_started_at
                    else stale_after + 1
                )
                if age < stale_after:
                    return None
                # Long enough that the holder is gone rather than slow. Taking
                # the claim back is the lesser risk: the alternative is a job
                # that never runs again after one crash mid-flight.
                self.stderr.write(
                    self.style.WARNING(
                        f"reclaiming {job.task}: left running {int(age)}s ago"
                    )
                )

            row.last_started_at = timezone.now()
            row.last_status = PeriodicJobRun.Status.RUNNING
            row.run_count += 1
            row.save(update_fields=["last_started_at", "last_status", "run_count"])
            return row

    @staticmethod
    def _call(task_name: str) -> object:
        """Invoke the registered task.

        Resolved through Celery's own registry so the task name is the only
        name, rather than a second mapping from name to import path that can
        disagree with the first.

        ``autodiscover_tasks`` is lazy — it registers a callback that a worker
        evaluates on start-up, and nothing evaluates it in a management
        command. Importing the task modules is what makes the registry
        populated, and skipping it is why this looked like fifteen
        unregistered tasks rather than one missing call.
        """
        from config.celery import app

        app.loader.import_default_modules()

        task = app.tasks.get(task_name)
        if task is None:
            raise CommandError(
                f"Task {task_name!r} is not registered. autodiscover_tasks() "
                f"finds apps.*.tasks; a job named in the schedule has to exist "
                f"there."
            )
        return task.run()

    # -- Listing -----------------------------------------------------------

    def _list(self) -> None:
        rows = {row.job: row for row in PeriodicJobRun.objects.all()}
        header = "JOB".ljust(38) + "EVERY".rjust(8) + "  " + "LAST RUN".ljust(22)
        self.stdout.write(header + "STATUS")

        for job in JOBS:
            row = rows.get(job.task)
            last = (
                f"{row.last_started_at:%Y-%m-%d %H:%M} UTC"
                if row and row.last_started_at
                else "never"
            )
            status = row.last_status if row else "-"
            marker = "" if job.essential else "  (non-essential)"
            every = _humanise(job.seconds)
            self.stdout.write(
                f"{job.task:<38}{every:>8}  {last:<22}{status}{marker}"
            )

        self.stdout.write("")
        for job in JOBS:
            self.stdout.write(f"  {job.task}")
            self.stdout.write(f"      {job.purpose}")


def _humanise(seconds: int) -> str:
    if seconds % 86400 == 0:
        return f"{seconds // 86400}d"
    if seconds % 3600 == 0:
        return f"{seconds // 3600}h"
    return f"{seconds // 60}m"
