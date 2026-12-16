"""Asset service layer: normalisation, allowlisting, suppression, cadence."""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from datetime import timedelta

import idna
from django.db import transaction
from django.utils import timezone

from apps.common.crypto import sha256_hex
from apps.common.enums import CADENCE_MINUTES, AssetType
from apps.common.errors import Conflict, NotFound, ValidationFailed
from apps.tenancy.models import LimitName, Tenant
from apps.tenancy.quotas import enforce_cadence_allowed, enforce_count_limit

from .models import (
    AllowlistEntry,
    Asset,
    BrandAsset,
    DiscoveredAsset,
    Executive,
    ScheduleOverride,
    Suppression,
)

#: Asset types that count against the "domains" limit, and those that count
#: against "handles". Taken from §6.1, where the two rows are "monitored
#: domains / brand keywords" and "social handles / brand terms".
DOMAIN_LIKE = {AssetType.DOMAIN, AssetType.EMAIL_DOMAIN, AssetType.BRAND_TERM}
HANDLE_LIKE = {AssetType.SOCIAL_HANDLE, AssetType.EXECUTIVE, AssetType.APP_IDENTIFIER}

SUPPRESSION_DEFAULT_DAYS = 180


# ── Normalisation ─────────────────────────────────────────────────────────


def normalise(value: str, asset_type: str = AssetType.DOMAIN) -> str:
    """Fold a value to the form matching and uniqueness are done on.

    Domains go to lowercase punycode with any scheme, path, port and leading
    ``www.`` removed, so the same host written five ways is one asset. IDNs
    are encoded here rather than at comparison time, because comparing a
    Unicode domain against a punycode one is the kind of mismatch that makes a
    homoglyph attack invisible (FR-DOM-02).
    """
    raw = (value or "").strip()
    if not raw:
        return ""

    if asset_type in {AssetType.DOMAIN, AssetType.EMAIL_DOMAIN}:
        raw = re.sub(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", "", raw)
        raw = raw.split("/")[0].split("?")[0].split("#")[0]
        raw = raw.split("@")[-1]
        # Strip a port, but not an IPv6 literal's colons.
        if ":" in raw and not raw.startswith("["):
            raw = raw.split(":")[0]
        raw = raw.strip(".").lower()
        if raw.startswith("www."):
            raw = raw[4:]
        return to_punycode(raw)

    if asset_type == AssetType.SOCIAL_HANDLE:
        return raw.lstrip("@").lower()

    return " ".join(raw.lower().split())


def to_punycode(host: str) -> str:
    """ASCII form of a possibly-internationalised host.

    ``idna`` is used rather than ``str.encode("idna")`` because the stdlib
    codec rejects labels the standard permits and chokes on an empty label,
    both of which occur in real certificate-transparency data. On failure the
    input is returned unchanged: a host we cannot encode is still a host we
    must be able to record.
    """
    if not host or host.isascii():
        return host
    try:
        return idna.encode(host, uts46=True).decode()
    except idna.IDNAError:
        try:
            return host.encode("idna").decode()
        except (UnicodeError, ValueError):
            return host


#: A hostname, loosely: dot-separated labels of letters, digits and hyphens,
#: with at least one dot. Deliberately not a full RFC 1035 validator — an
#: underscore appears in real certificate-transparency data and a label may be
#: longer than the standard permits — because this is a gate on what somebody
#: typed, not a parser for what the internet contains.
_HOSTNAME = re.compile(
    r"^(?!-)[a-z0-9_-]{1,63}(?<!-)(\.(?!-)[a-z0-9_-]{1,63}(?<!-))+$"
)


def assert_plausible(normalised: str, asset_type: str) -> None:
    """Refuse a "domain" that is not shaped like one.

    ``normalise`` folds a value; it does not judge it. That was adequate while
    assets were only ever added by an operator from a form they had read — a
    typo was somebody else's typo and it was noticed. FR-TEN-07 changed it: a
    client registers and types the domain themselves, and "my company website"
    normalises to exactly that and is accepted.

    The cost is not cosmetic. Every monitored domain becomes up to three
    thousand permutations per scan, each an RDAP lookup against a real registry
    under a per-minute budget (A-17, free sources only). A nonsense asset
    spends that budget on nothing, and it does so every cadence interval
    forever.

    Only domain-shaped types are checked. A brand term is free text by
    definition — "Bank Al-Noor" is a legitimate value — and a social handle is
    whatever the platform allows.
    """
    if asset_type not in {AssetType.DOMAIN, AssetType.EMAIL_DOMAIN}:
        return

    if not _HOSTNAME.match(normalised):
        raise ValidationFailed(
            f"{normalised!r} is not a domain name. Enter the domain on its own, "
            f"like 'example.com' — no scheme, no path, and no spaces.",
            message_ar=(
                "القيمة المُدخلة ليست اسم نطاق. أدخل النطاق وحده، مثل "
                "example.com، دون بروتوكول أو مسار أو مسافات."
            ),
            field="value",
        )


def to_unicode(host: str) -> str:
    """Display form of a punycode host, for a screen that must show both."""
    if not host.startswith("xn--") and ".xn--" not in host:
        return host
    try:
        return idna.decode(host)
    except idna.IDNAError:
        return host


# ── Assets ────────────────────────────────────────────────────────────────


@transaction.atomic
def create_asset(
    tenant: Tenant,
    *,
    label: str,
    asset_type: str,
    value: str,
    label_ar: str = "",
    cadence_override: str = "",
    severity_floor: str = "",
    created_by_id: str | None = None,
) -> Asset:
    """Add a monitored asset, enforcing the package limit at the point of use.

    FR-QTA-04 puts enforcement here rather than in a periodic reconciliation,
    which is the difference between a clear refusal at the moment of the
    action and a client discovering next month that half their assets were
    never scanned.
    """
    if asset_type not in AssetType.values:
        raise ValidationFailed(f"Unknown asset type {asset_type}", field="assetType")

    normalised = normalise(value, asset_type)
    if not normalised:
        raise ValidationFailed(
            "An asset needs a value.", message_ar="يجب إدخال قيمة للأصل.", field="value"
        )

    assert_plausible(normalised, asset_type)

    if Asset.objects.filter(
        tenant=tenant, asset_type=asset_type, normalised_value=normalised
    ).exists():
        raise Conflict(
            f"{normalised} is already monitored for this tenant.",
            message_ar="هذا الأصل مُراقب بالفعل لهذا العميل.",
            field="value",
        )

    enforce_count_limit(tenant, _limit_for(asset_type))

    if cadence_override:
        enforce_cadence_allowed(tenant, cadence_override)

    asset = Asset.objects.create(
        tenant=tenant,
        label=label,
        label_ar=label_ar,
        asset_type=asset_type,
        value=value.strip(),
        normalised_value=normalised,
        cadence_override=cadence_override,
        severity_floor=severity_floor,
        created_by_id=created_by_id,
    )

    from apps.audit.services import record

    record(
        category="config",
        action="asset.created",
        action_ar="إضافة أصل",
        object_type="asset",
        object_id=str(asset.pk),
        tenant_id=str(tenant.pk),
        after=f"{asset_type}:{normalised}",
    )
    return asset


def _limit_for(asset_type: str) -> str:
    return LimitName.DOMAINS if asset_type in DOMAIN_LIKE else LimitName.HANDLES


@transaction.atomic
def update_asset(asset: Asset, **changes: object) -> Asset:
    """Apply changes, auditing each field that actually moved (FR-AST-07)."""
    allowed = {"label", "label_ar", "cadence_override", "severity_floor", "is_active"}
    before: dict[str, object] = {}

    for field, value in changes.items():
        if field not in allowed:
            raise ValidationFailed(f"{field} cannot be changed on an asset", field=field)
        current = getattr(asset, field)
        if current != value:
            before[field] = current
            setattr(asset, field, value)

    if not before:
        return asset

    if "cadence_override" in before and asset.cadence_override:
        enforce_cadence_allowed(asset.tenant, asset.cadence_override)

    asset.save(update_fields=[*before.keys(), "updated_at"])

    from apps.audit.services import record

    record(
        category="config",
        action="asset.updated",
        action_ar="تعديل أصل",
        object_type="asset",
        object_id=str(asset.pk),
        tenant_id=str(asset.tenant_id),
        before=", ".join(f"{k}={v}" for k, v in before.items()),
        after=", ".join(f"{k}={getattr(asset, k)}" for k in before),
    )
    return asset


def deactivate_asset(asset: Asset) -> Asset:
    """Stop monitoring without deleting.

    Assets are never hard-deleted: findings reference the asset that produced
    them, and a case whose origin has vanished cannot be explained to a client
    or to an auditor.
    """
    return update_asset(asset, is_active=False)


def list_assets(
    tenant_id: str | None = None,
    *,
    asset_types: list[str] | None = None,
    active_only: bool = False,
) -> list[Asset]:
    qs = Asset.objects.for_tenant(tenant_id) if tenant_id else Asset.objects.all()
    if asset_types:
        qs = qs.filter(asset_type__in=asset_types)
    if active_only:
        qs = qs.filter(is_active=True)
    return list(qs)


def get_asset(asset_id: str) -> Asset:
    asset = Asset.objects.filter(pk=asset_id).select_related("tenant").first()
    if asset is None:
        raise NotFound(f"No asset with id {asset_id}")
    return asset


def count_assets(tenant: Tenant, *, kinds: set[str]) -> int:
    return Asset.objects.for_tenant(str(tenant.pk)).filter(
        asset_type__in=kinds, is_active=True
    ).count()


# ── Allowlist (FR-AST-03) ─────────────────────────────────────────────────


def add_allowlist_entry(
    tenant: Tenant,
    *,
    pattern: str,
    pattern_type: str = AllowlistEntry.PatternType.EXACT,
    source: str = AllowlistEntry.Source.ANALYST,
    note: str = "",
    note_ar: str = "",
    added_by_id: str | None = None,
) -> AllowlistEntry:
    cleaned = (
        normalise(pattern, AssetType.DOMAIN)
        if pattern_type in {AllowlistEntry.PatternType.EXACT, AllowlistEntry.PatternType.SUFFIX}
        else pattern.strip()
    )
    if not cleaned:
        raise ValidationFailed("An allowlist entry needs a pattern", field="pattern")

    if pattern_type == AllowlistEntry.PatternType.REGEX:
        try:
            re.compile(cleaned)
        except re.error as exc:
            raise ValidationFailed(
                f"That is not a valid regular expression: {exc}", field="pattern"
            ) from exc

    if pattern_type == AllowlistEntry.PatternType.CIDR:
        try:
            ipaddress.ip_network(cleaned, strict=False)
        except ValueError as exc:
            raise ValidationFailed(f"That is not a valid IP range: {exc}", field="pattern") from exc

    entry, created = AllowlistEntry.objects.get_or_create(
        tenant=tenant,
        pattern=cleaned,
        pattern_type=pattern_type,
        defaults={
            "source": source,
            "note": note,
            "note_ar": note_ar,
            "added_by_id": added_by_id,
        },
    )
    if not created:
        raise Conflict(f"{cleaned} is already allowlisted", field="pattern")

    from apps.audit.services import record

    record(
        category="config",
        action="allowlist.added",
        action_ar="إضافة إلى القائمة المسموحة",
        object_type="allowlist_entry",
        object_id=str(entry.pk),
        tenant_id=str(tenant.pk),
        after=f"{pattern_type}:{cleaned}",
    )
    return entry


def is_allowlisted(tenant_id: str, value: str, *, ip: str | None = None) -> bool:
    """Whether a candidate must never raise a finding.

    Evaluated in ascending cost: exact, then suffix, then IP range, then
    regular expressions last — a tenant with a long regex list should not pay
    for it on every one of several thousand permutations.
    """
    host = normalise(value, AssetType.DOMAIN)
    entries = list(AllowlistEntry.objects.for_tenant(tenant_id))

    for entry in entries:
        if entry.pattern_type == AllowlistEntry.PatternType.EXACT and entry.pattern == host:
            return True

    for entry in entries:
        if entry.pattern_type == AllowlistEntry.PatternType.SUFFIX and (
            host == entry.pattern or host.endswith(f".{entry.pattern}")
        ):
            return True

    if ip:
        for entry in entries:
            if entry.pattern_type == AllowlistEntry.PatternType.CIDR:
                try:
                    if ipaddress.ip_address(ip) in ipaddress.ip_network(
                        entry.pattern, strict=False
                    ):
                        return True
                except ValueError:
                    continue

    for entry in entries:
        if entry.pattern_type == AllowlistEntry.PatternType.REGEX:
            try:
                if re.search(entry.pattern, host):
                    return True
            except re.error:
                continue

    return False


# ── Suppression (FR-AST-04) ───────────────────────────────────────────────


def suppression_fingerprint(**facts: object) -> str:
    """Hash the facts that would make a re-detection materially different.

    Deliberately narrow: hosting state, whether a login form is present, the
    resolved address and the certificate issuer. A changed page title is not
    material; a parked domain that now serves a login form very much is.
    """
    material = "|".join(f"{k}={facts.get(k) or ''}" for k in sorted(facts))
    return sha256_hex(material)


def suppress(
    tenant: Tenant,
    *,
    identity_key: str,
    value: str,
    reason: str,
    reason_ar: str = "",
    case_ref: str = "",
    fingerprint: str = "",
    days: int = SUPPRESSION_DEFAULT_DAYS,
    re_raise_on_change: bool = True,
    suppressed_by_id: str | None = None,
) -> Suppression:
    if not reason.strip():
        raise ValidationFailed(
            "Record why this is a false positive.",
            message_ar="سجّل سبب اعتبارها نتيجة خاطئة.",
            field="reason",
        )

    suppression = Suppression.objects.create(
        tenant=tenant,
        identity_key=identity_key,
        value=value,
        case_ref=case_ref,
        reason=reason,
        reason_ar=reason_ar,
        fingerprint=fingerprint,
        re_raise_on_change=re_raise_on_change,
        suppressed_by_id=suppressed_by_id,
        expires_at=timezone.now() + timedelta(days=days),
    )

    from apps.audit.services import record

    record(
        category="case",
        action="suppression.added",
        action_ar="كتم نتيجة خاطئة",
        object_type="suppression",
        object_id=str(suppression.pk),
        tenant_id=str(tenant.pk),
        after=f"{value} for {days}d",
        detail={"reason": reason},
    )
    return suppression


@dataclass(frozen=True, slots=True)
class SuppressionVerdict:
    suppressed: bool
    entry: Suppression | None = None
    reason: str = ""


def check_suppressed(
    tenant_id: str, identity_key: str, *, fingerprint: str = ""
) -> SuppressionVerdict:
    """Whether a re-detection should stay silent.

    An active suppression normally silences. It stops applying when the
    subject has materially changed, which is what ``re_raise_on_change``
    plus the fingerprint comparison implements — and the entry is lifted at
    that point rather than left to expire, so the audit trail shows why the
    finding came back.
    """
    entry = (
        Suppression.objects.for_tenant(tenant_id)
        .filter(
            identity_key=identity_key,
            lifted_at__isnull=True,
            expires_at__gt=timezone.now(),
        )
        .order_by("-suppressed_at")
        .first()
    )
    if entry is None:
        return SuppressionVerdict(suppressed=False)

    if (
        entry.re_raise_on_change
        and fingerprint
        and entry.fingerprint
        and fingerprint != entry.fingerprint
    ):
        lift(entry, reason="materially_changed")
        return SuppressionVerdict(
            suppressed=False, entry=entry, reason="subject materially changed"
        )

    return SuppressionVerdict(suppressed=True, entry=entry, reason=entry.reason)


def lift(entry: Suppression, *, reason: str) -> Suppression:
    entry.lifted_at = timezone.now()
    entry.lifted_reason = reason
    entry.save(update_fields=["lifted_at", "lifted_reason", "updated_at"])

    from apps.audit.services import record

    record(
        category="case",
        action="suppression.lifted",
        action_ar="إلغاء كتم النتيجة",
        object_type="suppression",
        object_id=str(entry.pk),
        tenant_id=str(entry.tenant_id),
        before="suppressed",
        after=reason,
    )
    return entry


def list_suppressions(
    tenant_id: str | None = None, *, active_only: bool = False
) -> list[Suppression]:
    qs = (
        Suppression.objects.for_tenant(tenant_id)
        if tenant_id
        else Suppression.objects.all()
    )
    if active_only:
        qs = qs.filter(lifted_at__isnull=True, expires_at__gt=timezone.now())
    return list(qs.select_related("suppressed_by").order_by("expires_at"))


# ── Cadence resolution (FR-SCH-02) ────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class ResolvedCadence:
    cadence: str
    source: str  # asset_override | tenant_asset_type | tenant_default | package_minimum
    minutes: int


def resolve_cadence(asset: Asset) -> ResolvedCadence:
    """Resolve in the order the specification fixes, then apply the floor.

    asset override → tenant+asset-type → tenant default → package minimum.
    Whatever wins, it is then clamped so it cannot beat the package minimum
    (FR-SCH-03) — a tenant default of hourly on a Basic package resolves to
    the package floor rather than quietly scanning twenty-four times a day.
    """
    from apps.tenancy.quotas import minimum_interval_minutes

    tenant = asset.tenant
    floor_minutes = minimum_interval_minutes(tenant)

    if asset.cadence_override:
        chosen, source = asset.cadence_override, "asset_override"
    else:
        override = ScheduleOverride.objects.filter(
            tenant=tenant, asset_type=asset.asset_type
        ).first()
        if override:
            chosen, source = override.cadence, "tenant_asset_type"
        elif tenant.default_cadence:
            chosen, source = tenant.default_cadence, "tenant_default"
        else:
            chosen, source = _cadence_for_minutes(floor_minutes), "package_minimum"

    minutes = CADENCE_MINUTES.get(chosen, floor_minutes)
    if minutes < floor_minutes:
        return ResolvedCadence(
            cadence=_cadence_for_minutes(floor_minutes),
            source="package_minimum",
            minutes=floor_minutes,
        )
    return ResolvedCadence(cadence=chosen, source=source, minutes=minutes)


def _cadence_for_minutes(minutes: int) -> str:
    for name, value in sorted(CADENCE_MINUTES.items(), key=lambda kv: kv[1]):
        if value >= minutes:
            return name
    return "weekly"


def set_asset_type_cadence(
    tenant: Tenant, *, asset_type: str, cadence: str, updated_by_id: str | None = None
) -> ScheduleOverride:
    enforce_cadence_allowed(tenant, cadence)
    override, _ = ScheduleOverride.objects.update_or_create(
        tenant=tenant,
        asset_type=asset_type,
        defaults={"cadence": cadence, "updated_by_id": updated_by_id},
    )

    from apps.audit.services import record

    record(
        category="config",
        action="schedule.asset_type_cadence_set",
        action_ar="تحديد وتيرة الفحص لنوع الأصل",
        object_type="schedule_override",
        object_id=str(override.pk),
        tenant_id=str(tenant.pk),
        after=f"{asset_type}={cadence}",
    )
    return override


# ── Discovered assets (FR-EASM) ───────────────────────────────────────────


def record_discovered(
    tenant: Tenant,
    *,
    host: str,
    source: str,
    ip: str = "",
    cert_issuer: str = "",
    cert_expiry: object = None,
    cname_target: str = "",
) -> tuple[DiscoveredAsset, bool]:
    normalised = normalise(host, AssetType.DOMAIN)
    asset, created = DiscoveredAsset.objects.get_or_create(
        tenant=tenant,
        host=normalised,
        defaults={
            "source": source,
            "ip": ip,
            "cert_issuer": cert_issuer,
            "cert_expiry": cert_expiry,
            "cname_target": cname_target,
        },
    )
    if not created:
        asset.last_seen = timezone.now()
        asset.ip = ip or asset.ip
        asset.cert_issuer = cert_issuer or asset.cert_issuer
        asset.cert_expiry = cert_expiry or asset.cert_expiry
        asset.save(update_fields=["last_seen", "ip", "cert_issuer", "cert_expiry", "updated_at"])
    return asset, created


def classify_discovered(
    discovered: DiscoveredAsset, *, classification: str, classified_by_id: str | None = None
) -> DiscoveredAsset:
    """Confirm or reject a discovered host; confirming feeds the allowlist.

    AC-M2-05 asks for the inventory to feed the allowlist, and this is the
    moment it does — on a human classification, not on discovery.
    """
    before = discovered.classification
    discovered.classification = classification
    discovered.classified_by_id = classified_by_id
    discovered.save(update_fields=["classification", "classified_by", "updated_at"])

    if classification == DiscoveredAsset.Classification.OWNED_CONFIRMED:
        already = AllowlistEntry.objects.for_tenant(str(discovered.tenant_id)).filter(
            pattern=discovered.host
        ).exists()
        if not already:
            add_allowlist_entry(
                discovered.tenant,
                pattern=discovered.host,
                pattern_type=AllowlistEntry.PatternType.EXACT,
                source=AllowlistEntry.Source.EASM,
                note="Confirmed owned by asset discovery",
                note_ar="مؤكد ملكيته عبر اكتشاف الأصول",
                added_by_id=classified_by_id,
            )

    from apps.audit.services import record

    record(
        category="config",
        action="discovered_asset.classified",
        action_ar="تصنيف أصل مكتشف",
        object_type="discovered_asset",
        object_id=str(discovered.pk),
        tenant_id=str(discovered.tenant_id),
        before=before,
        after=classification,
    )
    return discovered


def list_discovered(tenant_id: str) -> list[DiscoveredAsset]:
    return list(DiscoveredAsset.objects.for_tenant(tenant_id).order_by("host"))


# ── Brand reference material and executives ───────────────────────────────


def list_brand_assets(tenant_id: str) -> list[BrandAsset]:
    return list(BrandAsset.objects.for_tenant(tenant_id))


def reference_logins(tenant_id: str) -> list[BrandAsset]:
    return list(
        BrandAsset.objects.for_tenant(tenant_id).filter(
            kind=BrandAsset.Kind.LOGIN_REFERENCE
        )
    )


def list_executives(tenant_id: str, *, active_only: bool = True) -> list[Executive]:
    qs = Executive.objects.for_tenant(tenant_id)
    if active_only:
        qs = qs.filter(is_active=True)
    return list(qs)
