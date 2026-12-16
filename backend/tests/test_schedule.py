"""The periodic schedule, and the runner for a host with no Celery beat.

Nothing was scheduled before this: ``CELERY_BEAT_SCHEDULER`` named a scheduler,
``django_celery_beat`` was installed, and no schedule entry existed anywhere —
so the fair per-tenant scan scheduler ran only when an operator pressed a
button. These tests cover the schedule itself, the cron-driven runner, and the
one defect that absence was hiding: every task in ``apps/detection/tasks.py``
reached for a manager that does not exist, so the entire scheduled scan path
raised ``AttributeError`` the first time anything called it.
"""

from __future__ import annotations

from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone

from apps.common.models import PeriodicJobRun
from apps.common.schedule import JOBS, JOBS_BY_NAME, beat_schedule


def _registry():
    """Celery's task registry, with autodiscovery forced.

    ``autodiscover_tasks`` registers a callback a worker evaluates on start-up
    and nothing evaluates in-process, which is why the runner has to force it
    too.
    """
    from config.celery import app

    app.loader.import_default_modules()
    return app.tasks


def test_every_scheduled_job_names_a_task_that_exists():
    """A schedule entry that names nothing is a job that silently never runs.

    This is the cheapest possible guard and the one that matters most: beat
    logs an unregistered task and carries on, so a typo here costs a
    capability rather than a crash.
    """
    registry = _registry()
    missing = [job.task for job in JOBS if job.task not in registry]
    assert missing == [], f"scheduled but not registered: {missing}"


def test_every_job_takes_no_arguments():
    """A scheduled job is called with none, by beat and by the runner alike.

    Per-tenant work (``detection.recapture``, ``detection.discover_assets``)
    takes a tenant id and therefore cannot be a schedule entry — the
    ``dispatch_*`` tasks exist to be the half that can.
    """
    import inspect

    registry = _registry()
    for job in JOBS:
        signature = inspect.signature(registry[job.task].run)
        required = [
            name
            for name, p in signature.parameters.items()
            if p.default is inspect.Parameter.empty
            and p.kind
            in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY)
        ]
        assert required == [], f"{job.task} requires arguments: {required}"


def test_the_beat_schedule_is_the_job_list():
    """One definition, two runners. A second list is a list that drifts."""
    schedule = beat_schedule()
    assert set(schedule) == {job.task for job in JOBS}
    for job in JOBS:
        assert schedule[job.task]["task"] == job.task
        assert schedule[job.task]["schedule"] == job.every.total_seconds()


def test_job_names_are_unique():
    assert len(JOBS_BY_NAME) == len(JOBS)


def test_the_escalation_sweep_runs_well_inside_the_hold_window():
    """AC-M3-07 bounds how late a timeout decision may be.

    The default hold is 30 minutes. A sweep interval at or above that would
    let a window close and stay unprocessed for a second full window, so the
    relationship is asserted rather than left to a comment.
    """
    from django.conf import settings

    sweep = JOBS_BY_NAME["escalation.expire_due"].seconds
    assert sweep * 2 <= settings.DEFAULT_HOLD_MINUTES * 60


# -- The runner --------------------------------------------------------------


@pytest.mark.django_db
def test_listing_the_schedule_names_every_job_and_needs_no_rows():
    out = StringIO()
    call_command("run_due_jobs", "--list", stdout=out)
    printed = out.getvalue()

    for job in JOBS:
        assert job.task in printed
        assert job.purpose in printed
    assert "never" in printed
    assert PeriodicJobRun.objects.count() == 0


@pytest.mark.django_db
def test_a_job_with_no_history_is_due_and_one_just_run_is_not():
    out = StringIO()
    call_command(
        "run_due_jobs", "--job", "integrations.roll_counters", stdout=out, stderr=out
    )
    assert "ran        integrations.roll_counters" in out.getvalue()

    row = PeriodicJobRun.objects.get(job="integrations.roll_counters")
    assert row.last_status == PeriodicJobRun.Status.OK
    assert row.run_count == 1
    assert row.last_finished_at is not None

    again = StringIO()
    call_command(
        "run_due_jobs", "--job", "integrations.roll_counters", stdout=again, stderr=again
    )
    assert "Nothing due." in again.getvalue()
    assert PeriodicJobRun.objects.get(job="integrations.roll_counters").run_count == 1


@pytest.mark.django_db
def test_force_ignores_the_interval():
    for _ in range(2):
        out = StringIO()
        call_command(
            "run_due_jobs",
            "--job",
            "integrations.roll_counters",
            "--force",
            stdout=out,
            stderr=out,
        )
        assert "ran        " in out.getvalue()

    assert PeriodicJobRun.objects.get(job="integrations.roll_counters").run_count == 2


@pytest.mark.django_db
def test_a_dry_run_decides_without_doing():
    out = StringIO()
    call_command(
        "run_due_jobs", "--job", "integrations.roll_counters", "--dry-run", stdout=out
    )
    assert "would run  integrations.roll_counters" in out.getvalue()
    assert PeriodicJobRun.objects.count() == 0


@pytest.mark.django_db
def test_only_essential_skips_the_jobs_a_constrained_host_can_drop():
    out = StringIO()
    call_command("run_due_jobs", "--only-essential", "--dry-run", stdout=out)
    printed = out.getvalue()

    assert "audit.run_integrity_check" not in printed  # non-essential
    assert "detection.dispatch_due_scans" in printed  # essential
    assert any(not job.essential for job in JOBS), "the flag would be meaningless"


@pytest.mark.django_db
def test_an_unknown_job_is_refused_by_name():
    with pytest.raises(CommandError) as refused:
        call_command("run_due_jobs", "--job", "detection.does_not_exist")

    assert "Unknown job(s)" in str(refused.value)
    assert "detection.dispatch_due_scans" in str(refused.value)  # lists the real ones


@pytest.mark.django_db
def test_a_failing_job_is_recorded_and_does_not_stop_the_others(monkeypatch):
    """One bad sweep must not take the scan scheduler down with it.

    The exit is still non-zero, because a cron wrapper has no other way to
    notice — but it happens after everything else has had its turn.
    """
    from apps.common.management.commands import run_due_jobs as module

    real_call = module.Command._call

    def explode(task_name: str):
        if task_name == "integrations.roll_counters":
            raise RuntimeError("the counter roller fell over")
        return real_call(task_name)

    monkeypatch.setattr(module.Command, "_call", staticmethod(explode))

    out, err = StringIO(), StringIO()
    with pytest.raises(CommandError):
        call_command(
            "run_due_jobs",
            "--job",
            "integrations.roll_counters",
            "--job",
            "reporting.expire_exports",
            stdout=out,
            stderr=err,
        )

    failed = PeriodicJobRun.objects.get(job="integrations.roll_counters")
    assert failed.last_status == PeriodicJobRun.Status.FAILED
    assert "the counter roller fell over" in failed.last_error
    # It still counts as a run: a job that crashed halfway ran.
    assert failed.run_count == 1

    survived = PeriodicJobRun.objects.get(job="reporting.expire_exports")
    assert survived.last_status == PeriodicJobRun.Status.OK


@pytest.mark.django_db
def test_a_job_left_running_is_not_started_again():
    """A job slower than the cron interval overlaps itself."""
    PeriodicJobRun.objects.create(
        job="integrations.roll_counters",
        last_started_at=timezone.now(),
        last_status=PeriodicJobRun.Status.RUNNING,
    )

    out = StringIO()
    call_command(
        "run_due_jobs",
        "--job",
        "integrations.roll_counters",
        "--force",
        stdout=out,
        stderr=out,
    )
    assert "skipped    integrations.roll_counters (already running)" in out.getvalue()


@pytest.mark.django_db
def test_a_stale_running_claim_is_taken_back():
    """Otherwise one crash mid-flight retires a job permanently."""
    from datetime import timedelta

    PeriodicJobRun.objects.create(
        job="integrations.roll_counters",
        last_started_at=timezone.now() - timedelta(days=1),
        last_status=PeriodicJobRun.Status.RUNNING,
    )

    out, err = StringIO(), StringIO()
    call_command(
        "run_due_jobs",
        "--job",
        "integrations.roll_counters",
        "--force",
        stdout=out,
        stderr=err,
    )
    assert "reclaiming" in err.getvalue()
    assert PeriodicJobRun.objects.get(
        job="integrations.roll_counters"
    ).last_status == PeriodicJobRun.Status.OK


# -- The defect the missing schedule was hiding -------------------------------


@pytest.mark.django_db
def test_the_scheduled_scan_task_can_resolve_its_tenant(
    tenant_a, scoring_rules, settings
):
    """Every task in detection/tasks.py reached for ``Tenant.unsafe``.

    Tenant is the root of the isolation hierarchy rather than a row inside it,
    so it has one ordinary manager and no ``unsafe``. Nothing called these
    tasks — ``seed_demo`` drives ``services.run_scan`` directly and the manual
    endpoint runs inline — so the whole scheduled path raised AttributeError
    the first time it was asked to do anything. Asserting on the *outcome*
    rather than the attribute, so the test survives a refactor of how the
    tenant is loaded.
    """
    # The task takes no cap of its own — it is a scheduled job, and the
    # scheduled path deliberately runs at the configured ceiling. Lowering
    # the setting keeps the test to a second instead of thirty.
    settings.PERMUTATION_CAP = 20

    from apps.detection.tasks import scan_tenant

    result = scan_tenant.apply(
        args=[str(tenant_a.pk)], kwargs={"trigger": "scheduled", "source": "nrd"}
    ).get()

    assert result.get("tenantId") == str(tenant_a.pk)
    assert "skipped" not in result


@pytest.mark.django_db
def test_recapture_and_discovery_fan_out_over_scanning_tenants(
    tenant_a, tenant_b, scoring_rules, settings
):
    """The per-tenant tasks take an id, so a scheduler needs this half."""
    settings.PERMUTATION_CAP = 20

    from apps.detection.tasks import dispatch_discovery, dispatch_recaptures

    dispatched = set(dispatch_recaptures.apply().get()["dispatched"])
    assert {str(tenant_a.pk), str(tenant_b.pk)} <= dispatched

    dispatched = set(dispatch_discovery.apply().get()["dispatched"])
    assert {str(tenant_a.pk), str(tenant_b.pk)} <= dispatched


@pytest.mark.django_db
def test_a_suspended_tenant_is_not_scanned_by_the_scheduler(
    tenant_a, scoring_rules, settings
):
    """FR-TEN-05: scanning stops at ``suspended`` and later."""
    settings.PERMUTATION_CAP = 20

    from apps.common.context import system_context
    from apps.detection.tasks import dispatch_recaptures, scan_tenant
    from apps.tenancy.services import set_lifecycle

    with system_context("test"):
        set_lifecycle(tenant_a, "suspended")

    result = scan_tenant.apply(args=[str(tenant_a.pk)]).get()
    assert result == {"skipped": True, "reason": "tenant is suspended"}

    assert str(tenant_a.pk) not in dispatch_recaptures.apply().get()["dispatched"]
