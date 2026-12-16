"""Abstract bases every model in the platform is built from, and one table.

The table is :class:`PeriodicJobRun`, which does not belong to any module's
domain: it records when each scheduled job last ran. It lives here because
every module has one and none of them owns the question.
"""

from __future__ import annotations

import uuid

from django.db import models

from .scoping import TenantScopedManager, assert_tenant_write_allowed


class UUIDModel(models.Model):
    """UUID primary keys throughout.

    Sequential integer ids leak volume and make an IDOR attempt cheap to
    enumerate; neither is acceptable on a multi-tenant evidence store.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    class Meta:
        abstract = True


class TimestampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class TenantScopedModel(UUIDModel, TimestampedModel):
    """Base for every table carrying a tenant_id.

    ``tenant`` is non-nullable on every tenant-scoped table (Architecture §4)
    and carries an RLS policy in production. ``objects`` narrows to the bound
    tenant; ``unsafe`` does not and exists for migrations, seeding and tests.
    """

    tenant = models.ForeignKey(
        "tenancy.Tenant",
        on_delete=models.CASCADE,
        related_name="%(class)ss",
        db_index=True,
    )

    objects = TenantScopedManager()
    # noqa on the next line: ruff's DJ012 check reads `models.Manager()` as a
    # field rather than a manager, so it reports a plain second manager as a
    # field declared out of order. The order here is the documented one:
    # fields, managers, Meta, methods.
    unsafe = models.Manager()  # noqa: DJ012

    class Meta:
        abstract = True
        base_manager_name = "unsafe"

    def save(self, *args: object, **kwargs: object) -> None:
        # Mirrors the WITH CHECK half of the RLS policy, so a mismatched
        # write is refused on SQLite too.
        assert_tenant_write_allowed(str(self.tenant_id) if self.tenant_id else None)
        super().save(*args, **kwargs)  # type: ignore[arg-type]


class AppendOnlyModel(models.Model):
    """A table that may be inserted into but never updated or deleted.

    In production the guarantee is enforced by the database: UPDATE and DELETE
    are revoked from the application role and a trigger rejects them outright,
    which is what FR-AUD-02 and AC-M1-10 require ("an attempt to modify an
    audit row is rejected by the database"). These Python guards are the
    portable equivalent for SQLite, and they also turn what would be a bare
    ``ProgrammingError`` into a message that explains itself.
    """

    class Meta:
        abstract = True

    def save(self, *args: object, **kwargs: object) -> None:
        if self._state.adding:
            super().save(*args, **kwargs)  # type: ignore[arg-type]
            return
        raise PermissionError(
            f"{type(self).__name__} is append-only; rows may not be updated "
            "once written (FR-AUD-02)"
        )

    def delete(self, *args: object, **kwargs: object) -> None:
        raise PermissionError(
            f"{type(self).__name__} is append-only; rows may not be deleted "
            "(FR-AUD-02)"
        )


class PeriodicJobRun(models.Model):
    """When each scheduled job last ran, and what happened.

    Two things need this, and neither is served by Celery's own bookkeeping.

    **A host with cron but no beat.** ``manage.py run_due_jobs`` is driven by a
    single cron entry or a Scheduled Task, so it fires on the host's cadence
    rather than each job's. Without a durable marker it would run the weekly
    integrity sweep on every tick. The marker cannot live in the cache: a cache
    is allowed to forget, and a forgotten marker runs a full audit sweep again.

    **The health screen.** "Nothing has been detected" and "nothing has run"
    look identical from the outside, which is the distinction FR-API-07 exists
    to make. A row here is the difference.

    Not tenant-scoped: these are platform jobs. ``job`` is the Celery task name
    so there is no second vocabulary to keep in step.
    """

    class Status(models.TextChoices):
        OK = "ok", "Completed"
        FAILED = "failed", "Failed"
        RUNNING = "running", "Running"

    job = models.CharField(max_length=100, unique=True)
    last_started_at = models.DateTimeField(null=True, blank=True)
    last_finished_at = models.DateTimeField(null=True, blank=True)
    last_status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.OK
    )
    #: Whatever the task returned, as text. Not parsed by anything — it is read
    #: by a person looking at why a job did nothing.
    last_detail = models.TextField(blank=True)
    last_error = models.TextField(blank=True)
    run_count = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["job"]
        verbose_name = "periodic job run"

    def __str__(self) -> str:
        return f"{self.job} ({self.last_status})"
