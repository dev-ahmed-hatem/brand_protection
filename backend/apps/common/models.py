"""Abstract bases every model in the platform is built from."""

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
