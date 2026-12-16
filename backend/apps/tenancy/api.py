"""Tenant, quota and platform-settings endpoints."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from django.http import HttpRequest

from apps.accounts.permissions import require
from apps.common.auth import current_user, operator_scope, session_auth
from apps.common.context import tenant_context
from apps.common.enums import Cadence, Locale, PackageTier, TenantLifecycle, TimeoutPolicy
from apps.common.schemas import CamelRouter, CamelSchema, Ok

from . import quotas, services
from .models import LimitName, Package, Tenant

tenants_router = CamelRouter(auth=session_auth)
platform_router = CamelRouter(auth=session_auth)


# ── Schemas ───────────────────────────────────────────────────────────────


class TenantOut(CamelSchema):
    """Mirrors Tenant in frontend/src/lib/types.ts.

    The counters are computed, not stored: a stored ``openCases`` is a number
    that goes wrong the first time a case closes outside the one code path
    that remembered to decrement it.
    """

    id: str
    name: str
    name_ar: str
    short_name: str
    sector: str
    sector_ar: str
    tier: str
    lifecycle: str
    #: Where this tenant may legally go next (FR-TEN-05). Declared here as
    #: well as built in `tenant_summary`, because the response is filtered
    #: through this schema — a key the schema does not name is dropped on
    #: the way out, silently.
    lifecycle_options: list[str] = []
    mark: str
    accent: str
    open_cases: int
    critical_cases: int
    monitored_assets: int
    removed_total: int
    takedowns_used: int
    takedowns_allowed: int | None
    cadence: str
    brand_seed_expires: Any = None
    #: The authorisation's own identifiers (FR-TEN-06). The admin screen used
    #: to render an invented reference of the form ``BSA-<mark>-2026-04``;
    #: these are the two things that actually identify the document a takedown
    #: would be submitted under, and the hash is what makes it checkable.
    brand_seed_document: str = ""
    brand_seed_sha256: str = ""
    brand_seed_party: str = ""
    brand_seed_party_ar: str = ""
    four_eyes_required: bool
    hold_minutes: int
    timeout_policy: str
    mfa_required: bool
    locale: str
    timezone: str
    retention_years: int


class TenantCreateIn(CamelSchema):
    name: str
    name_ar: str
    short_name: str
    sector: str
    sector_ar: str = ""
    package_tier: str = PackageTier.PRO
    mark: str = ""
    accent: str = "#3f6cb4"
    default_cadence: str = Cadence.DAILY
    four_eyes_required: bool = True
    hold_minutes: int = 30
    timeout_policy: str = TimeoutPolicy.HOLD_INDEFINITELY
    locale: str = Locale.EN
    timezone: str = "Asia/Riyadh"
    retention_years: int = 7


class TenantPatchIn(CamelSchema):
    name: str | None = None
    name_ar: str | None = None
    sector: str | None = None
    sector_ar: str | None = None
    accent: str | None = None
    default_cadence: str | None = None
    four_eyes_required: bool | None = None
    hold_minutes: int | None = None
    timeout_policy: str | None = None
    mfa_required: bool | None = None
    locale: str | None = None
    timezone: str | None = None
    retention_years: int | None = None


class MfaPolicyIn(CamelSchema):
    required: bool


class QuotaOut(CamelSchema):
    """Mirrors QuotaLimit."""

    key: str
    package_value: str
    effective_value: str
    usage: int | None = None
    usage_of: int | None = None
    overridden: bool
    history: list[dict[str, Any]] = []


class OverrideIn(CamelSchema):
    limit_name: str
    new_value: str
    reason: str
    reason_ar: str = ""


class BrandAuthIn(CamelSchema):
    authorising_party: str
    authorising_party_ar: str = ""
    document_name: str
    document_sha256: str = ""
    # Dates, not strings. Declared as `str` these reached a DateField
    # unparsed: the row saved (Django coerces on the way in) and then
    # `is_valid()` compared a str to a date and raised, so the endpoint
    # answered 500 having already written the record. Typed properly, a
    # malformed date is a 422 naming the field and nothing is written.
    effective_from: date
    expires_at: date | None = None


class LifecycleIn(CamelSchema):
    lifecycle: str


class PackageOut(CamelSchema):
    id: str
    tier: str
    name: str
    name_ar: str
    limits: dict[str, str]
    roadmap_features: list[str] = []


# ── Serialisation ─────────────────────────────────────────────────────────


def tenant_summary(tenant: Tenant) -> dict[str, Any]:
    """One tenant, with its live counters.

    Called inside a bound tenant context: the counters go through the scoped
    managers, so a caller who has not bound a tenant gets zeroes rather than
    another client's numbers.
    """
    from apps.assets.models import Asset
    from apps.cases.models import Case
    from apps.common.enums import OPEN_STATES, CaseState

    cases = Case.objects.for_tenant(str(tenant.pk))
    open_cases = cases.filter(state__in=OPEN_STATES)

    takedowns_limit = quotas.effective_limit(tenant, LimitName.TAKEDOWNS)
    seed = tenant.brand_seed

    return {
        "id": str(tenant.pk),
        "name": tenant.name,
        "nameAr": tenant.name_ar,
        "shortName": tenant.short_name,
        "sector": tenant.sector,
        "sectorAr": tenant.sector_ar,
        "tier": tenant.package.tier,
        "lifecycle": tenant.lifecycle,
        # The legal next states, from the service that owns the table. The
        # screen draws the control; the service decides what it may offer.
        "lifecycleOptions": services.permitted_lifecycles(tenant),
        "mark": tenant.mark,
        "accent": tenant.accent,
        "openCases": open_cases.count(),
        "criticalCases": open_cases.filter(severity="critical").count(),
        "monitoredAssets": Asset.objects.for_tenant(str(tenant.pk))
        .filter(is_active=True)
        .count(),
        "removedTotal": cases.filter(state=CaseState.RESOLVED_REMOVED).count(),
        "takedownsUsed": quotas.usage_for(tenant, LimitName.TAKEDOWNS) or 0,
        "takedownsAllowed": takedowns_limit.as_int(),
        "cadence": tenant.default_cadence,
        "brandSeedExpires": seed.expires_at if seed else None,
        "brandSeedDocument": seed.document_name if seed else "",
        "brandSeedSha256": seed.document_sha256 if seed else "",
        "brandSeedParty": seed.authorising_party if seed else "",
        "brandSeedPartyAr": seed.authorising_party_ar if seed else "",
        "fourEyesRequired": tenant.four_eyes_required,
        "holdMinutes": tenant.hold_minutes,
        "timeoutPolicy": tenant.timeout_policy,
        "mfaRequired": tenant.mfa_required,
        "locale": tenant.locale,
        "timezone": tenant.timezone,
        "retentionYears": tenant.retention_years,
    }


# ── Endpoints ─────────────────────────────────────────────────────────────


@tenants_router.get("", response=list[TenantOut])
def list_tenants(request: HttpRequest, lifecycle: str | None = None):  # type: ignore[no-untyped-def]
    """Every tenant the caller may see.

    A tenant user gets exactly their own, so the portal can render a tenant
    switcher that has one entry rather than failing on an empty list.
    """
    user = current_user(request)

    if user.scope == "tenant":
        with tenant_context(str(user.tenant_id)):
            return [tenant_summary(services.get_tenant(str(user.tenant_id)))]

    require("findings.view_all_tenants")

    with operator_scope(request, reason="tenant list"):
        tenants = services.list_tenants(
            lifecycles=[lifecycle] if lifecycle else None
        )

    # Counters are read per tenant inside that tenant's own context, so each
    # count goes through the scoped manager rather than an unbounded query.
    summaries = []
    for tenant in tenants:
        with tenant_context(str(tenant.pk)):
            summaries.append(tenant_summary(tenant))
    return summaries


@tenants_router.post("", response=TenantOut)
def create_tenant(request: HttpRequest, payload: TenantCreateIn):  # type: ignore[no-untyped-def]
    """FR-TEN-01 — onboarding end to end, with no developer involvement."""
    require("tenant.manage")

    with operator_scope(request, reason="tenant creation"):
        tenant = services.create_tenant(
            name=payload.name,
            name_ar=payload.name_ar,
            short_name=payload.short_name,
            sector=payload.sector,
            sector_ar=payload.sector_ar,
            package_tier=payload.package_tier,
            mark=payload.mark,
            accent=payload.accent,
            default_cadence=payload.default_cadence,
            four_eyes_required=payload.four_eyes_required,
            hold_minutes=payload.hold_minutes,
            timeout_policy=payload.timeout_policy,
            locale=payload.locale,
            timezone_name=payload.timezone,
            retention_years=payload.retention_years,
        )

    with tenant_context(str(tenant.pk)):
        services.bootstrap_tenant(tenant)
        return tenant_summary(tenant)


@tenants_router.get("/{tenant_id}", response=TenantOut)
def get_tenant(request: HttpRequest, tenant_id: str):  # type: ignore[no-untyped-def]
    with operator_scope(request, tenant_id, reason="tenant detail") as scoped:
        return tenant_summary(services.get_tenant(str(scoped)))


@tenants_router.patch("/{tenant_id}", response=TenantOut)
def patch_tenant(request: HttpRequest, tenant_id: str, payload: TenantPatchIn):  # type: ignore[no-untyped-def]
    """Update tenant configuration, auditing each field that moved.

    The escalation timeout policy is routed through its own service function
    rather than set here, because FR-ESC-07 requires that one change to be
    audited with its previous and new value named — it is the setting that
    decides whether the platform may act without a person.
    """
    require("tenant.manage")

    with operator_scope(request, tenant_id, reason="tenant configuration"):
        tenant = services.get_tenant(tenant_id)
        changed: dict[str, tuple[Any, Any]] = {}

        simple = {
            "name": payload.name,
            "name_ar": payload.name_ar,
            "sector": payload.sector,
            "sector_ar": payload.sector_ar,
            "accent": payload.accent,
            "locale": payload.locale,
            "timezone": payload.timezone,
            "retention_years": payload.retention_years,
            "four_eyes_required": payload.four_eyes_required,
            "default_cadence": payload.default_cadence,
            "mfa_required": payload.mfa_required,
        }

        for field, value in simple.items():
            if value is None:
                continue
            before = getattr(tenant, field)
            if before != value:
                changed[field] = (before, value)
                setattr(tenant, field, value)

        if payload.default_cadence is not None:
            quotas.enforce_cadence_allowed(tenant, payload.default_cadence)

        if changed:
            tenant.save(update_fields=[*changed.keys(), "updated_at"])

            from apps.audit.services import record

            record(
                category="config",
                action="tenant.updated",
                action_ar="تعديل بيانات العميل",
                object_type="tenant",
                object_id=str(tenant.pk),
                tenant_id=str(tenant.pk),
                before="; ".join(f"{k}={v[0]}" for k, v in changed.items()),
                after="; ".join(f"{k}={v[1]}" for k, v in changed.items()),
            )

        from apps.escalation.services import set_hold_minutes, set_timeout_policy

        if payload.timeout_policy is not None:
            set_timeout_policy(tenant, policy=payload.timeout_policy)
        if payload.hold_minutes is not None and payload.hold_minutes != tenant.hold_minutes:
            set_hold_minutes(tenant, minutes=payload.hold_minutes)

        tenant.refresh_from_db()
        return tenant_summary(tenant)


@tenants_router.post("/{tenant_id}/mfa-policy", response=dict)
def set_tenant_mfa_policy(request: HttpRequest, tenant_id: str, payload: MfaPolicyIn):  # type: ignore[no-untyped-def]
    """Raise or lower this client's own second-factor floor.

    Separate from PATCH /tenants/{id} on purpose. That endpoint is operator
    configuration and takes ``tenant.manage``, which no client role holds.
    This one takes ``users.manage``, which a client_admin does hold — it is
    the same authority as inviting and suspending their own colleagues, and
    compelling a second factor is the same kind of decision about the same
    people. ``operator_scope`` pins a tenant caller to their own tenant and
    refuses anybody else's, so the capability cannot be used sideways.

    Raising it compels every user in the tenant to enrol at their next
    sign-in. Lowering it disables nothing: it returns the choice to each
    user, and anyone who already holds a factor keeps being challenged for
    it. Saying so out loud matters, because "turn the requirement off" and
    "turn everybody's second factor off" are a dangerous pair to confuse.
    """
    require("users.manage")

    with operator_scope(request, tenant_id, reason="tenant MFA policy"):
        tenant = services.get_tenant(tenant_id)
        before = tenant.mfa_required

        if before != payload.required:
            tenant.mfa_required = payload.required
            tenant.save(update_fields=["mfa_required", "updated_at"])

            from apps.audit.services import record

            record(
                category="config",
                action="tenant.mfa_policy_changed",
                action_ar="تغيير سياسة التحقق بخطوتين",
                object_type="tenant",
                object_id=str(tenant.pk),
                tenant_id=str(tenant.pk),
                before=f"mfa_required={before}",
                after=f"mfa_required={payload.required}",
            )

        return {"mfaRequired": tenant.mfa_required}


@tenants_router.post("/{tenant_id}/lifecycle", response=TenantOut)
def set_lifecycle(request: HttpRequest, tenant_id: str, payload: LifecycleIn):  # type: ignore[no-untyped-def]
    require("tenant.manage")

    with operator_scope(request, tenant_id, reason="tenant lifecycle"):
        tenant = services.set_lifecycle(
            services.get_tenant(tenant_id), payload.lifecycle
        )
        return tenant_summary(tenant)


# ── Quotas (FR-QTA) ───────────────────────────────────────────────────────


@tenants_router.get("/{tenant_id}/quotas", response=list[QuotaOut])
def get_quotas(request: HttpRequest, tenant_id: str):  # type: ignore[no-untyped-def]
    """Current usage against every limit (FR-QTA-06), with change history."""
    with operator_scope(request, tenant_id, reason="quota review") as scoped:
        tenant = services.get_tenant(str(scoped))
        rows: list[dict[str, Any]] = []

        for limit in quotas.all_effective_limits(tenant):
            usage = quotas.usage_for(tenant, limit.limit_name)
            history = [
                {
                    "at": override.changed_at,
                    "by": override.changed_by.name if override.changed_by else "system",
                    "from": override.old_value,
                    "to": override.new_value,
                    "reason": override.reason,
                    "reasonAr": override.reason_ar,
                }
                for override in services.override_history(tenant, limit.limit_name)
            ]
            rows.append(
                {
                    "key": limit.limit_name,
                    "packageValue": limit.package_value,
                    "effectiveValue": limit.effective_value,
                    "usage": usage,
                    "usageOf": limit.as_int(),
                    "overridden": limit.overridden,
                    "history": history,
                }
            )
        return rows


@tenants_router.post("/{tenant_id}/quotas", response=QuotaOut)
def apply_override(request: HttpRequest, tenant_id: str, payload: OverrideIn):  # type: ignore[no-untyped-def]
    """FR-QTA-02/03 — a custom quota, recorded with actor, values and reason."""
    require("quota.override")

    with operator_scope(request, tenant_id, reason="quota override"):
        tenant = services.get_tenant(tenant_id)
        services.apply_override(
            tenant,
            limit_name=payload.limit_name,
            new_value=payload.new_value,
            reason=payload.reason,
            reason_ar=payload.reason_ar,
        )

        limit = quotas.effective_limit(tenant, payload.limit_name)
        return {
            "key": limit.limit_name,
            "packageValue": limit.package_value,
            "effectiveValue": limit.effective_value,
            "usage": quotas.usage_for(tenant, limit.limit_name),
            "usageOf": limit.as_int(),
            "overridden": limit.overridden,
            "history": [
                {
                    "at": o.changed_at,
                    "by": o.changed_by.name if o.changed_by else "system",
                    "from": o.old_value,
                    "to": o.new_value,
                    "reason": o.reason,
                    "reasonAr": o.reason_ar,
                }
                for o in services.override_history(tenant, payload.limit_name)
            ],
        }


# ── Brand authorisation (FR-TEN-06) ───────────────────────────────────────


@tenants_router.get("/{tenant_id}/brand-authorisation", response=dict | None)
def get_brand_authorisation(request: HttpRequest, tenant_id: str):  # type: ignore[no-untyped-def]
    with operator_scope(request, tenant_id, reason="brand authorisation") as scoped:
        tenant = services.get_tenant(str(scoped))
        seed = tenant.brand_seed
        if seed is None:
            return None
        return {
            "id": str(seed.pk),
            "authorisingParty": seed.authorising_party,
            "authorisingPartyAr": seed.authorising_party_ar,
            "documentName": seed.document_name,
            "documentSha256": seed.document_sha256,
            "effectiveFrom": seed.effective_from,
            "expiresAt": seed.expires_at,
            "valid": seed.is_valid(),
        }


@tenants_router.post("/{tenant_id}/brand-authorisation", response=dict)
def record_brand_authorisation(request: HttpRequest, tenant_id: str, payload: BrandAuthIn):  # type: ignore[no-untyped-def]
    require("tenant.manage")

    with operator_scope(request, tenant_id, reason="brand authorisation"):
        tenant = services.get_tenant(tenant_id)
        auth = services.record_brand_authorisation(
            tenant,
            authorising_party=payload.authorising_party,
            authorising_party_ar=payload.authorising_party_ar,
            document_name=payload.document_name,
            document_sha256=payload.document_sha256,
            effective_from=payload.effective_from,
            expires_at=payload.expires_at,
        )
        return {
            "id": str(auth.pk),
            "authorisingParty": auth.authorising_party,
            "effectiveFrom": auth.effective_from,
            "expiresAt": auth.expires_at,
            "valid": auth.is_valid(),
        }


# ── Keys (FR-FDB-08) ──────────────────────────────────────────────────────


@tenants_router.post("/{tenant_id}/keys/rotate", response=dict)
def rotate_key(request: HttpRequest, tenant_id: str):  # type: ignore[no-untyped-def]
    require("platform.configure")

    with operator_scope(request, tenant_id, reason="key rotation"):
        key = services.rotate_key(services.get_tenant(tenant_id))
        return {"id": str(key.pk), "createdAt": key.created_at, "active": key.is_active}


@tenants_router.post("/{tenant_id}/keys/destroy", response=dict)
def destroy_keys(request: HttpRequest, tenant_id: str, reason: str):  # type: ignore[no-untyped-def]
    """Crypto-shred a tenant (FR-FDB-08).

    Irreversible: it renders all of that tenant's evidence and encrypted
    fields permanently unreadable. Restricted to a super_admin, requires a
    reason, and refuses while the tenant is still active — an erasure of a
    live client is far more likely to be a mistake than an intention.
    """
    require("tenant_key.destroy")

    if not reason.strip():
        from apps.common.errors import ValidationFailed

        raise ValidationFailed(
            "Record why this tenant's data is being erased.",
            message_ar="سجّل سبب إتلاف بيانات هذا العميل.",
            field="reason",
        )

    with operator_scope(request, tenant_id, reason="crypto-shredding"):
        tenant = services.get_tenant(tenant_id)

        if tenant.lifecycle not in {TenantLifecycle.OFFBOARDING, TenantLifecycle.CLOSED}:
            from apps.common.errors import Conflict

            raise Conflict(
                f"{tenant.name} is {tenant.lifecycle}. Move the tenant to "
                "offboarding or closed before erasing its data.",
                message_ar="انقل العميل إلى مرحلة الإنهاء قبل إتلاف البيانات.",
                field="lifecycle",
            )

        destroyed = services.destroy_keys(tenant, reason=reason)
        return {"destroyedKeys": destroyed, "tenantId": str(tenant.pk)}


# ── Packages and platform settings ────────────────────────────────────────


@platform_router.get("/packages", response=list[PackageOut])
def list_packages(request: HttpRequest):  # type: ignore[no-untyped-def]
    return [
        {
            "id": str(package.pk),
            "tier": package.tier,
            "name": package.name,
            "nameAr": package.name_ar,
            "limits": {
                limit.limit_name: limit.limit_value for limit in package.limits.all()
            },
            "roadmapFeatures": package.roadmap_features or [],
        }
        for package in Package.objects.prefetch_related("limits")
    ]


@platform_router.get("/settings", response=dict)
def platform_settings(request: HttpRequest):  # type: ignore[no-untyped-def]
    """Mirrors PlatformSettings in frontend/src/lib/types.ts.

    Read from live settings and live state rather than from a stored copy, so
    the screen cannot claim a session policy the server is not enforcing —
    which is the whole point of presenting these as configuration.
    """
    from django.conf import settings as dj

    from apps.comms.models import Mailbox
    from apps.tenancy.models import TenantKey

    require("operations.view")

    mailbox = Mailbox.objects.filter(is_active=True).first()
    wrapped = TenantKey.objects.filter(destroyed_at__isnull=True).count()
    last_rotated = (
        TenantKey.objects.filter(rotated_at__isnull=False)
        .order_by("-rotated_at")
        .values_list("rotated_at", flat=True)
        .first()
    )

    return {
        "session": {
            "absoluteHours": dj.SESSION_ABSOLUTE_HOURS,
            "idleMinutes": dj.SESSION_IDLE_MINUTES,
            "invalidateOnRoleChange": dj.SESSION_INVALIDATE_ON_ROLE_CHANGE,
        },
        "mfa": {
            "operatorRequired": dj.MFA_OPERATOR_REQUIRED,
            "tenantRequired": dj.MFA_TENANT_REQUIRED,
            "methods": ["totp"],
        },
        "retention": {
            "years": dj.RETENTION_YEARS,
            "archiveThenPurge": True,
            "cryptoShredding": True,
        },
        "locale": {
            "defaultLocale": dj.LANGUAGE_CODE,
            "timezone": dj.TIME_ZONE,
            "numerals": "latn",
        },
        "mail": {
            "transport": mailbox.transport if mailbox else "mock",
            "accessPolicy": (
                "Application-restricted mailbox access, limited to the four "
                "operator abuse mailboxes."
            ),
            "accessPolicyAr": (
                "وصول مقيَّد للتطبيق على صناديق بريد الإساءة الأربعة الخاصة بالمشغّل."
            ),
            "spf": "pass" if mailbox and mailbox.spf_pass else "fail",
            "dkim": "pass" if mailbox and mailbox.dkim_pass else "fail",
            "dmarc": (mailbox.dmarc_policy if mailbox and mailbox.dmarc_policy else "none"),
            "policy": "Outbound takedown mail is sent only from operator mailboxes.",
        },
        "secrets": {
            # DEV-01 is a documented deviation, and the settings screen states
            # it rather than implying a vault the deployment does not have.
            "masterKeySource": (
                "Environment variable with application-layer envelope "
                "encryption (documented deviation DEV-01)"
            ),
            "masterKeySourceAr": (
                "متغير بيئة مع تشفير على مستوى التطبيق (انحراف موثّق DEV-01)"
            ),
            "lastRotatedAt": last_rotated,
            "rotationDueAt": None,
            "wrappedKeys": wrapped,
        },
        "capture": {
            "sandboxed": True,
            "egress": "restricted",
            "readOnlyRoot": True,
            "concurrency": 2,
        },
    }


@platform_router.get("/backup", response=dict)
def backup_posture(request: HttpRequest):  # type: ignore[no-untyped-def]
    """Backup and restore posture for the health screen (NFR-REL-02).

    The two objectives are commitments and come from settings. The two
    timestamps are observations and come from the environment, where whatever
    actually takes the backup writes them — this application does not take
    backups, and a screen that showed a comfortable "last backup 03:00"
    produced by nothing would be discovered to be fiction during the first
    real restore. ``configured`` is what the screen keys off: false means no
    backup job has reported in, which is a finding, not an empty card.

    The database size is measured, because that one the application can
    honestly see.
    """
    from django.conf import settings as dj
    from django.db import connection
    from django.utils.dateparse import parse_datetime

    require("operations.view")

    last_backup = parse_datetime(dj.BACKUP_LAST_AT) if dj.BACKUP_LAST_AT else None
    last_test = (
        parse_datetime(dj.BACKUP_LAST_RESTORE_TEST_AT)
        if dj.BACKUP_LAST_RESTORE_TEST_AT
        else None
    )

    engine = connection.vendor
    size_bytes: int | None = None
    try:
        if engine == "postgresql":
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_database_size(current_database())")
                size_bytes = int(cursor.fetchone()[0])
        elif engine == "sqlite":
            path = Path(str(connection.settings_dict["NAME"]))
            if path.exists():
                size_bytes = path.stat().st_size
    except Exception:  # pragma: no cover - size is informational only
        size_bytes = None

    return {
        "rpoHours": dj.BACKUP_RPO_HOURS,
        "rtoHours": dj.BACKUP_RTO_HOURS,
        "lastBackupAt": last_backup,
        "lastRestoreTestAt": last_test,
        "configured": last_backup is not None,
        "engine": engine,
        "sizeBytes": size_bytes,
        "note": (
            "Backups are taken by the database operator; the platform reports "
            "what has been declared to it. No backup has reported in."
            if last_backup is None
            else "Reported by the backup job."
        ),
        "noteAr": (
            "النسخ الاحتياطي من مسؤولية مشغّل قاعدة البيانات، والنظام يعرض ما "
            "أُبلغ به. لم تُسجَّل أي نسخة احتياطية بعد."
            if last_backup is None
            else "مُبلَّغ من مهمة النسخ الاحتياطي."
        ),
    }


@platform_router.get("/vocabulary", response=dict)
def vocabulary(request: HttpRequest):  # type: ignore[no-untyped-def]
    """Every enumeration the UI renders, from the single source of truth.

    Served so a filter dropdown cannot drift from what the server accepts —
    the frontend has its own copies in types.ts for compile-time exhaustiveness
    and this endpoint is what the two are checked against.
    """
    from apps.common import enums

    return {
        "severities": enums.SEVERITY_ORDER,
        "caseStates": list(enums.CaseState.values),
        "openStates": enums.OPEN_STATES,
        "terminalStates": enums.TERMINAL_STATES,
        "abuseTypes": list(enums.AbuseType.values),
        "hostingStates": list(enums.HostingState.values),
        "detectionSources": list(enums.DetectionSource.values),
        "assetTypes": list(enums.AssetType.values),
        "cadences": list(enums.Cadence.values),
        "packageTiers": list(enums.PackageTier.values),
        "tenantLifecycles": list(enums.TenantLifecycle.values),
        "roles": list(enums.Role.values),
        "milestones": list(enums.Milestone.values),
        "evidenceKinds": list(enums.EvidenceKind.values),
        "takedownStates": list(enums.TakedownState.values),
        "takedownChannels": list(enums.TakedownChannel.values),
        "playbookKinds": list(enums.PlaybookKind.values),
        "agentKinds": list(enums.AgentKind.values),
        "timeoutPolicies": list(enums.TimeoutPolicy.values),
        "escalationOutcomes": list(enums.EscalationOutcome.values),
        "auditCategories": list(enums.AuditCategory.values),
        "apiScopes": list(enums.ApiScope.values),
        "webhookEvents": list(enums.WebhookEvent.values),
        "reportModes": list(enums.ReportMode.values),
        "locales": list(enums.Locale.values),
        "limitNames": list(LimitName.values),
    }


@platform_router.post("/seed-defaults", response=Ok)
def seed_defaults(request: HttpRequest):  # type: ignore[no-untyped-def]
    """Install the catalogues a fresh deployment needs. Idempotent."""
    require("platform.configure")

    from apps.common.catalogues import install_catalogues, install_packages

    # Packages are installed here too. They were not, and `create_tenant`
    # refuses a tier with no Package row — so a deployment could be configured
    # through this endpoint right up to the point of onboarding anybody, and
    # then could not. `manage.py seed_platform` does the same work before any
    # account exists, which is when a fresh deployment actually needs it.
    packages = install_packages()
    return {"ok": True, "packages": packages, **install_catalogues()}
