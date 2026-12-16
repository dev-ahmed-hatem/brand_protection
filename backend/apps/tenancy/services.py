"""Tenancy service layer — the only way other modules touch tenant state."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from django.db import transaction
from django.utils import timezone

from apps.common import crypto
from apps.common.context import current_principal
from apps.common.enums import TenantLifecycle
from apps.common.errors import Conflict, NotFound, ValidationFailed

from .models import (
    BrandAuthorisation,
    LimitName,
    Package,
    PackageOverride,
    Tenant,
    TenantKey,
)
from .quotas import effective_limit

# ── Reads ─────────────────────────────────────────────────────────────────


def get_tenant(tenant_id: str) -> Tenant:
    tenant = Tenant.objects.filter(pk=tenant_id).select_related("package").first()
    if tenant is None:
        raise NotFound(f"No tenant with id {tenant_id}")
    return tenant


def get_tenant_by_short_name(short_name: str) -> Tenant:
    tenant = Tenant.objects.filter(short_name=short_name).select_related("package").first()
    if tenant is None:
        raise NotFound(f"No tenant with short name {short_name}")
    return tenant


def list_tenants(*, lifecycles: list[str] | None = None) -> list[Tenant]:
    qs = Tenant.objects.select_related("package").all()
    if lifecycles:
        qs = qs.filter(lifecycle__in=lifecycles)
    return list(qs)


def scanning_tenant_ids() -> list[str]:
    """Tenants the scheduler should still be queueing work for (FR-TEN-05)."""
    return [
        str(pk)
        for pk in Tenant.objects.filter(
            lifecycle__in=[TenantLifecycle.ONBOARDING, TenantLifecycle.ACTIVE]
        ).values_list("pk", flat=True)
    ]


# ── Lifecycle ─────────────────────────────────────────────────────────────

#: Transitions FR-TEN-05 permits. Reopening a closed tenant is not one of
#: them: a closed tenant may have been crypto-shredded, so the honest path is
#: a new tenant rather than a revival that silently has no readable history.
_LIFECYCLE_TRANSITIONS: dict[str, set[str]] = {
    TenantLifecycle.ONBOARDING: {TenantLifecycle.ACTIVE, TenantLifecycle.CLOSED},
    TenantLifecycle.ACTIVE: {TenantLifecycle.SUSPENDED, TenantLifecycle.OFFBOARDING},
    TenantLifecycle.SUSPENDED: {TenantLifecycle.ACTIVE, TenantLifecycle.OFFBOARDING},
    TenantLifecycle.OFFBOARDING: {TenantLifecycle.CLOSED, TenantLifecycle.ACTIVE},
    TenantLifecycle.CLOSED: set(),
}


def permitted_lifecycles(tenant: Tenant) -> list[str]:
    """Where this tenant may legally go next, from the table above.

    Exposed for the same reason :func:`apps.cases.services.permitted_transitions`
    is: the admin screen has to draw exactly the moves that are legal, and a
    second copy of the table in TypeScript would be a second implementation
    of FR-TEN-05 — the one on screen, which is the one nobody tests.

    A closed tenant returns an empty list, and that is the interesting case.
    Closing is final here: a closed tenant may have been crypto-shredded, so
    there is nothing to reopen into.
    """
    return sorted(_LIFECYCLE_TRANSITIONS.get(tenant.lifecycle, set()))


def set_lifecycle(tenant: Tenant, lifecycle: str) -> Tenant:
    if lifecycle == tenant.lifecycle:
        return tenant

    allowed = _LIFECYCLE_TRANSITIONS.get(tenant.lifecycle, set())
    if lifecycle not in allowed:
        raise Conflict(
            f"A tenant cannot move from {tenant.lifecycle} to {lifecycle}. "
            f"Permitted: {', '.join(sorted(allowed)) or 'none'}.",
            message_ar="انتقال غير مسموح في دورة حياة العميل",
            field="lifecycle",
        )

    from apps.audit.services import record

    before = tenant.lifecycle
    tenant.lifecycle = lifecycle
    tenant.save(update_fields=["lifecycle", "updated_at"])

    record(
        category="config",
        action="tenant.lifecycle_changed",
        action_ar="تغيير حالة العميل",
        object_type="tenant",
        object_id=str(tenant.pk),
        tenant_id=str(tenant.pk),
        before=before,
        after=lifecycle,
    )
    return tenant


# ── Creation (FR-TEN-01) ──────────────────────────────────────────────────


@transaction.atomic
def create_tenant(
    *,
    name: str,
    name_ar: str,
    short_name: str,
    sector: str,
    sector_ar: str,
    package_tier: str,
    mark: str = "",
    accent: str = "#3f6cb4",
    default_cadence: str = "daily",
    four_eyes_required: bool = True,
    hold_minutes: int = 30,
    timeout_policy: str = "hold_indefinitely",
    locale: str = "en",
    timezone_name: str = "Asia/Riyadh",
    retention_years: int = 7,
) -> Tenant:
    """Create a tenant and its data encryption key in one transaction.

    The key is created here rather than lazily on first use, because a tenant
    without a key cannot store evidence, and discovering that at capture time
    means a scan run that fails for a reason nobody configured.
    """
    package = Package.objects.filter(tier=package_tier).first()
    if package is None:
        raise ValidationFailed(f"No package with tier {package_tier}", field="packageTier")

    if Tenant.objects.filter(short_name=short_name).exists():
        raise Conflict(f"A tenant with short name {short_name} already exists",
                       field="shortName")

    tenant = Tenant.objects.create(
        name=name,
        name_ar=name_ar,
        short_name=short_name,
        sector=sector,
        sector_ar=sector_ar,
        package=package,
        lifecycle=TenantLifecycle.ONBOARDING,
        mark=mark or _initials(name),
        accent=accent,
        default_cadence=default_cadence,
        four_eyes_required=four_eyes_required,
        hold_minutes=hold_minutes,
        timeout_policy=timeout_policy,
        locale=locale,
        timezone=timezone_name,
        retention_years=retention_years,
    )
    provision_key(tenant)

    from apps.audit.services import record

    record(
        category="config",
        action="tenant.created",
        action_ar="إنشاء عميل",
        object_type="tenant",
        object_id=str(tenant.pk),
        tenant_id=str(tenant.pk),
        after=f"{name} ({package_tier})",
    )
    return tenant


def bootstrap_tenant(tenant: Tenant) -> None:
    """Give a new tenant the rows it cannot function without.

    A tenant with no CC lists is a tenant whose first report publication fails
    for a reason nobody configured, so the defaults are created at onboarding
    rather than discovered later.

    Here rather than in the API module because there are now two onboarding
    paths — the operator's form and a verified self-service registration — and
    a tenant that was bootstrapped down one and not the other is a tenant that
    behaves differently for a reason invisible from its row.
    """
    from apps.comms.models import CcList

    for report_type in CcList.ReportType.values:
        CcList.objects.get_or_create(
            tenant=tenant, report_type=report_type, defaults={"cc": [], "bcc": []}
        )


def _initials(name: str) -> str:
    parts = [p for p in name.replace("-", " ").split() if p]
    if not parts:
        return "??"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[1][0]).upper()


# ── Quota overrides (FR-QTA-02/03) ────────────────────────────────────────


@transaction.atomic
def apply_override(
    tenant: Tenant, *, limit_name: str, new_value: str, reason: str, reason_ar: str = ""
) -> PackageOverride:
    if limit_name not in LimitName.values:
        raise ValidationFailed(f"Unknown limit {limit_name}", field="limitName")
    if not reason.strip():
        raise ValidationFailed(
            "An override must record why it was granted",
            message_ar="يجب تسجيل سبب الاستثناء",
            field="reason",
        )

    current = effective_limit(tenant, limit_name)
    principal = current_principal()

    # The sequence is assigned from the current head rather than from a
    # timestamp; see the note on the field. select_for_update serialises two
    # concurrent overrides on the same limit so they cannot claim the same
    # position — and the unique constraint catches it if they somehow do.
    previous = (
        PackageOverride.objects.select_for_update()
        .filter(tenant=tenant, limit_name=limit_name)
        .order_by("-sequence")
        .first()
    )

    override = PackageOverride.objects.create(
        tenant=tenant,
        limit_name=limit_name,
        old_value=current.effective_value,
        new_value=new_value,
        reason=reason,
        reason_ar=reason_ar,
        changed_by_id=principal.actor_id if principal.actor_type == "user" else None,
        changed_at=timezone.now(),
        sequence=(previous.sequence + 1) if previous else 1,
    )

    from apps.audit.services import record

    record(
        category="config",
        action="quota.overridden",
        action_ar="تعديل الحد المسموح",
        object_type="package_override",
        object_id=str(override.pk),
        tenant_id=str(tenant.pk),
        before=f"{limit_name}={current.effective_value}",
        after=f"{limit_name}={new_value}",
        detail={"reason": reason},
    )
    return override


def override_history(tenant: Tenant, limit_name: str) -> list[PackageOverride]:
    """Newest first, ordered by sequence rather than by timestamp."""
    return list(
        PackageOverride.objects.filter(tenant=tenant, limit_name=limit_name)
        .select_related("changed_by")
        .order_by("-sequence")
    )


# ── Brand-seed authorisation (FR-TEN-06) ──────────────────────────────────


def record_brand_authorisation(
    tenant: Tenant,
    *,
    authorising_party: str,
    document_name: str,
    effective_from: Any,
    expires_at: Any = None,
    authorising_party_ar: str = "",
    document_sha256: str = "",
) -> BrandAuthorisation:
    principal = current_principal()
    auth = BrandAuthorisation.objects.create(
        tenant=tenant,
        authorising_party=authorising_party,
        authorising_party_ar=authorising_party_ar,
        document_name=document_name,
        document_sha256=document_sha256,
        effective_from=effective_from,
        expires_at=expires_at,
        recorded_by_id=principal.actor_id if principal.actor_type == "user" else None,
    )

    from apps.audit.services import record

    record(
        category="config",
        action="brand_authorisation.recorded",
        action_ar="تسجيل تفويض العلامة",
        object_type="brand_authorisation",
        object_id=str(auth.pk),
        tenant_id=str(tenant.pk),
        after=f"{authorising_party} until {expires_at or 'open-ended'}",
    )
    return auth


def assert_may_submit_takedowns(tenant: Tenant) -> None:
    """Block takedown submission without a valid brand seed (FR-TEN-06)."""
    if tenant.may_submit_takedowns():
        return
    seed = tenant.brand_seed
    detail = "expired" if seed else "never recorded"
    raise Conflict(
        f"No valid brand-seed authorisation for {tenant.name} ({detail}). A "
        "takedown cannot be submitted on a brand we cannot show we were "
        "authorised to act for.",
        message_ar="لا يوجد تفويض سارٍ للعلامة التجارية، ولا يمكن تقديم طلب إزالة",
        field="brandAuthorisation",
    )


# ── Per-tenant keys (FR-TEN-04, FR-FDB-08) ────────────────────────────────


def provision_key(tenant: Tenant) -> TenantKey:
    existing = TenantKey.objects.filter(tenant=tenant, is_active=True).first()
    if existing:
        return existing
    return TenantKey.objects.create(
        tenant=tenant, wrapped_dek=crypto.wrap_dek(crypto.generate_dek())
    )


def active_key(tenant_id: str) -> TenantKey:
    """The tenant's current data encryption key, or an explanation.

    A crypto-shredded tenant has no *active* key, because destroying one also
    retires it. Reporting that as "no active key" would read as a
    misconfiguration, when it is a deliberate, recorded erasure — so the
    destroyed key is looked up specifically and reported as such. That
    distinction is the reason the rows are kept at all (FR-FDB-08): an
    erasure has to be demonstrable, and an absence demonstrates nothing.
    """
    key = TenantKey.objects.filter(tenant_id=tenant_id, is_active=True).first()

    if key is None:
        shredded = (
            TenantKey.objects.filter(tenant_id=tenant_id, destroyed_at__isnull=False)
            .order_by("-destroyed_at")
            .first()
        )
        if shredded is not None:
            raise crypto.TenantKeyDestroyed(
                f"The data encryption keys for tenant {tenant_id} were "
                f"destroyed on {shredded.destroyed_at:%Y-%m-%d}; its data is "
                "no longer readable, by design"
            )
        raise NotFound(f"Tenant {tenant_id} has no active data encryption key")

    if key.destroyed:
        raise crypto.TenantKeyDestroyed(
            f"The data encryption key for tenant {tenant_id} was destroyed on "
            f"{key.destroyed_at:%Y-%m-%d}; its data is no longer readable by design"
        )
    return key


@lru_cache(maxsize=64)
def _unwrap_cached(wrapped: str) -> bytes:
    """Unwrapping is a KDF-backed decrypt; caching keeps capture loops cheap.

    Keyed by ciphertext rather than tenant id, so a rotated or destroyed key
    is a different cache entry and a stale key can never be served.
    """
    return crypto.unwrap_dek(wrapped)


def tenant_dek(tenant_id: str) -> bytes:
    return _unwrap_cached(active_key(tenant_id).wrapped_dek)


@transaction.atomic
def rotate_key(tenant: Tenant) -> TenantKey:
    """Issue a new DEK, retiring the current one.

    Existing ciphertext stays readable through the retired key, which is kept
    for that purpose. Re-encrypting history is a background job, not part of
    rotation, because rotation has to be fast enough to be done on suspicion.
    """
    now = timezone.now()
    TenantKey.objects.filter(tenant=tenant, is_active=True).update(
        is_active=False, rotated_at=now
    )
    key = TenantKey.objects.create(
        tenant=tenant, wrapped_dek=crypto.wrap_dek(crypto.generate_dek())
    )

    from apps.audit.services import record

    record(
        category="config",
        action="tenant_key.rotated",
        action_ar="تدوير مفتاح التشفير",
        object_type="tenant_key",
        object_id=str(key.pk),
        tenant_id=str(tenant.pk),
    )
    return key


@transaction.atomic
def destroy_keys(tenant: Tenant, *, reason: str) -> int:
    """Crypto-shred a tenant (FR-FDB-08).

    Clears the wrapped key material from every key the tenant has, which
    renders all evidence and encrypted fields permanently unreadable. The rows
    are kept so the erasure is provable — PDPL erasure has to be demonstrable,
    and a deleted row demonstrates nothing.
    """
    now = timezone.now()
    count = TenantKey.objects.filter(tenant=tenant, destroyed_at__isnull=True).update(
        wrapped_dek="", destroyed_at=now, is_active=False
    )
    _unwrap_cached.cache_clear()

    from apps.audit.services import record

    record(
        category="config",
        action="tenant_key.destroyed",
        action_ar="إتلاف مفاتيح التشفير",
        object_type="tenant",
        object_id=str(tenant.pk),
        tenant_id=str(tenant.pk),
        after=f"{count} key(s) destroyed",
        detail={"reason": reason},
    )
    return count
