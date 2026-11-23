"""Asset, allowlist, suppression and discovered-inventory endpoints."""

from __future__ import annotations

from typing import Any

from django.http import HttpRequest

from apps.accounts.permissions import require
from apps.common.auth import operator_scope, session_auth
from apps.common.errors import NotFound
from apps.common.schemas import CamelRouter, CamelSchema, Ok
from apps.tenancy.services import get_tenant

from . import services
from .models import AllowlistEntry, Asset, BrandAsset, DiscoveredAsset

assets_router = CamelRouter(auth=session_auth)


class AssetOut(CamelSchema):
    id: str
    tenant_id: str
    label: str
    label_ar: str
    asset_type: str
    value: str
    normalised_value: str
    cadence_override: str
    effective_cadence: str
    cadence_source: str
    severity_floor: str
    is_active: bool
    created_at: Any
    created_by: str | None = None


class AssetIn(CamelSchema):
    label: str
    asset_type: str
    value: str
    label_ar: str = ""
    cadence_override: str = ""
    severity_floor: str = ""


class AssetPatchIn(CamelSchema):
    label: str | None = None
    label_ar: str | None = None
    cadence_override: str | None = None
    severity_floor: str | None = None
    is_active: bool | None = None


class AllowlistIn(CamelSchema):
    pattern: str
    pattern_type: str = "exact"
    note: str = ""
    note_ar: str = ""


class CadenceIn(CamelSchema):
    asset_type: str
    cadence: str


class ClassifyIn(CamelSchema):
    classification: str


def asset_out(asset: Asset) -> dict[str, Any]:
    resolved = services.resolve_cadence(asset)
    return {
        "id": str(asset.pk),
        "tenantId": str(asset.tenant_id),
        "label": asset.label,
        "labelAr": asset.label_ar,
        "assetType": asset.asset_type,
        "value": asset.value,
        "normalisedValue": asset.normalised_value,
        "cadenceOverride": asset.cadence_override,
        # Resolved, not stored (FR-SCH-02). The source is returned alongside
        # so the screen can say *why* an asset scans when it does — an
        # effective cadence with no explanation is the thing operators ask
        # about most.
        "effectiveCadence": resolved.cadence,
        "cadenceSource": resolved.source,
        "severityFloor": asset.severity_floor,
        "isActive": asset.is_active,
        "createdAt": asset.created_at,
        "createdBy": asset.created_by.name if asset.created_by else None,
    }


# ── Assets ────────────────────────────────────────────────────────────────


@assets_router.get("", response=list[AssetOut])
def list_assets(  # type: ignore[no-untyped-def]
    request: HttpRequest,
    tenant: str,
    asset_type: str | None = None,
    active_only: bool = False,
):
    require("findings.view_own_tenant")

    with operator_scope(request, tenant, reason="asset list") as scoped:
        return [
            asset_out(asset)
            for asset in services.list_assets(
                scoped,
                asset_types=[asset_type] if asset_type else None,
                active_only=active_only,
            )
        ]


@assets_router.post("", response=AssetOut)
def create_asset(request: HttpRequest, tenant: str, payload: AssetIn):  # type: ignore[no-untyped-def]
    """FR-AST-02 — add a monitored asset, enforcing the package limit."""
    require("asset.configure")

    from apps.common.auth import current_user

    with operator_scope(request, tenant, reason="asset creation"):
        asset = services.create_asset(
            get_tenant(tenant),
            label=payload.label,
            asset_type=payload.asset_type,
            value=payload.value,
            label_ar=payload.label_ar,
            cadence_override=payload.cadence_override,
            severity_floor=payload.severity_floor,
            created_by_id=str(current_user(request).pk),
        )
        return asset_out(asset)


# ── Cadence (FR-SCH-02) ───────────────────────────────────────────────────


@assets_router.post("/cadence", response=dict)
def set_asset_type_cadence(request: HttpRequest, tenant: str, payload: CadenceIn):  # type: ignore[no-untyped-def]
    require("asset.configure")

    from apps.common.auth import current_user

    with operator_scope(request, tenant, reason="cadence configuration"):
        override = services.set_asset_type_cadence(
            get_tenant(tenant),
            asset_type=payload.asset_type,
            cadence=payload.cadence,
            updated_by_id=str(current_user(request).pk),
        )
        return {
            "id": str(override.pk),
            "assetType": override.asset_type,
            "cadence": override.cadence,
            "updatedAt": override.updated_at,
        }


# ── Allowlist (FR-AST-03) ─────────────────────────────────────────────────


@assets_router.get("/allowlist", response=list[dict])
def list_allowlist(request: HttpRequest, tenant: str):  # type: ignore[no-untyped-def]
    require("findings.view_own_tenant")

    with operator_scope(request, tenant, reason="allowlist") as scoped:
        return [
            {
                "id": str(entry.pk),
                "pattern": entry.pattern,
                "patternType": entry.pattern_type,
                "source": entry.source,
                "note": entry.note,
                "noteAr": entry.note_ar,
                "addedBy": entry.added_by.name if entry.added_by else "system",
                "addedAt": entry.created_at,
            }
            for entry in AllowlistEntry.objects.for_tenant(str(scoped))
        ]


@assets_router.post("/allowlist", response=dict)
def add_allowlist(request: HttpRequest, tenant: str, payload: AllowlistIn):  # type: ignore[no-untyped-def]
    require("asset.configure")

    from apps.common.auth import current_user

    with operator_scope(request, tenant, reason="allowlist entry"):
        entry = services.add_allowlist_entry(
            get_tenant(tenant),
            pattern=payload.pattern,
            pattern_type=payload.pattern_type,
            source=AllowlistEntry.Source.ANALYST,
            note=payload.note,
            note_ar=payload.note_ar,
            added_by_id=str(current_user(request).pk),
        )
        return {
            "id": str(entry.pk),
            "pattern": entry.pattern,
            "patternType": entry.pattern_type,
            "source": entry.source,
        }


@assets_router.delete("/allowlist/{entry_id}", response=Ok)
def remove_allowlist(request: HttpRequest, entry_id: str):  # type: ignore[no-untyped-def]
    require("asset.configure")

    with operator_scope(request, reason="allowlist removal"):
        entry = AllowlistEntry.objects.filter(pk=entry_id).first()
        if entry is None:
            raise NotFound(f"No allowlist entry {entry_id}")

        pattern = entry.pattern
        tenant_id = str(entry.tenant_id)
        entry.delete()

        from apps.audit.services import record

        record(
            category="config",
            action="allowlist.removed",
            action_ar="إزالة من القائمة المسموحة",
            object_type="allowlist_entry",
            object_id=str(entry_id),
            tenant_id=tenant_id,
            before=pattern,
        )
        return {"ok": True}


# ── Suppressions (FR-AST-04) ──────────────────────────────────────────────


@assets_router.get("/suppressions", response=list[dict])
def list_suppressions(request: HttpRequest, tenant: str | None = None, active_only: bool = False):  # type: ignore[no-untyped-def]
    require("findings.view_own_tenant")

    with operator_scope(request, tenant, reason="suppression list") as scoped:
        return [
            {
                "id": str(entry.pk),
                "tenantId": str(entry.tenant_id),
                "value": entry.value,
                "caseRef": entry.case_ref,
                "reason": entry.reason,
                "reasonAr": entry.reason_ar,
                "suppressedBy": (
                    entry.suppressed_by.name if entry.suppressed_by else "system"
                ),
                "suppressedAt": entry.suppressed_at,
                "expiresAt": entry.expires_at,
                "reRaiseOnChange": entry.re_raise_on_change,
                "active": entry.active,
                "liftedAt": entry.lifted_at,
                "liftedReason": entry.lifted_reason or None,
            }
            for entry in services.list_suppressions(scoped, active_only=active_only)
        ]


@assets_router.post("/suppressions/{suppression_id}/lift", response=Ok)
def lift_suppression(request: HttpRequest, suppression_id: str, reason: str = "manual"):  # type: ignore[no-untyped-def]
    require("case.work")

    from .models import Suppression

    with operator_scope(request, reason="suppression lift"):
        entry = Suppression.objects.filter(pk=suppression_id).first()
        if entry is None:
            raise NotFound(f"No suppression {suppression_id}")

    from apps.common.context import tenant_context

    with tenant_context(str(entry.tenant_id)):
        services.lift(entry, reason=reason)
        return {"ok": True}


# ── Discovered inventory (FR-EASM) ────────────────────────────────────────


@assets_router.get("/discovered", response=list[dict])
def list_discovered(request: HttpRequest, tenant: str):  # type: ignore[no-untyped-def]
    require("findings.view_own_tenant")

    with operator_scope(request, tenant, reason="discovered assets") as scoped:
        return [
            {
                "id": str(d.pk),
                "tenantId": str(d.tenant_id),
                "host": d.host,
                "classification": d.classification,
                "firstSeen": d.first_seen,
                "lastSeen": d.last_seen,
                "source": d.source,
                "ip": d.ip,
                "certExpiry": d.cert_expiry,
                "certIssuer": d.cert_issuer or None,
                "cnameTarget": d.cname_target or None,
                "resolves": d.resolves,
                "classifiedBy": d.classified_by.name if d.classified_by else None,
            }
            for d in services.list_discovered(str(scoped))
        ]


@assets_router.post("/discovered/{discovered_id}/classify", response=dict)
def classify_discovered(request: HttpRequest, discovered_id: str, payload: ClassifyIn):  # type: ignore[no-untyped-def]
    """Confirm or reject a discovered host.

    Confirming is what feeds the allowlist (AC-M2-05) — and it happens on a
    human classification, not on discovery, because a certificate for a
    subdomain is evidence that something exists, not that it is ours.
    """
    require("asset.configure")

    from apps.common.auth import current_user
    from apps.common.context import tenant_context

    with operator_scope(request, reason="asset classification"):
        discovered = DiscoveredAsset.objects.filter(pk=discovered_id).first()
        if discovered is None:
            raise NotFound(f"No discovered asset {discovered_id}")

    with tenant_context(str(discovered.tenant_id)):
        updated = services.classify_discovered(
            discovered,
            classification=payload.classification,
            classified_by_id=str(current_user(request).pk),
        )
        return {
            "id": str(updated.pk),
            "host": updated.host,
            "classification": updated.classification,
        }


@assets_router.post("/discover", response=dict)
def run_discovery(request: HttpRequest, tenant: str):  # type: ignore[no-untyped-def]
    """Trigger a passive discovery sweep (D-16: passive only)."""
    require("asset.configure")

    from apps.detection.services import discover_assets

    with operator_scope(request, tenant, reason="asset discovery"):
        return discover_assets(get_tenant(tenant))


# ── Brand reference material (FR-AST-05) ──────────────────────────────────


@assets_router.get("/brand", response=list[dict])
def list_brand_assets(request: HttpRequest, tenant: str):  # type: ignore[no-untyped-def]
    require("findings.view_own_tenant")

    with operator_scope(request, tenant, reason="brand assets") as scoped:
        return [
            {
                "id": str(asset.pk),
                "kind": asset.kind,
                "label": asset.label,
                "colourValue": asset.colour_value or None,
                "phash": asset.phash or None,
                "sha256": asset.sha256 or None,
                "uploadedBy": asset.uploaded_by.name if asset.uploaded_by else None,
                "createdAt": asset.created_at,
            }
            for asset in BrandAsset.objects.for_tenant(str(scoped))
        ]


@assets_router.get("/executives", response=list[dict])
def list_executives(request: HttpRequest, tenant: str):  # type: ignore[no-untyped-def]
    """FR-AST-06 — the executive list for impersonation detection.

    Personal data under PDPL, so it is behind the same capability as asset
    configuration rather than readable by anyone who can see findings.
    """
    require("asset.configure")

    with operator_scope(request, tenant, reason="executive list") as scoped:
        return [
            {
                "id": str(executive.pk),
                "name": executive.name,
                "nameAr": executive.name_ar,
                "roleTitle": executive.role_title,
                "roleTitleAr": executive.role_title_ar,
                "officialHandles": executive.official_handles or {},
                "isActive": executive.is_active,
            }
            for executive in services.list_executives(str(scoped), active_only=False)
        ]


# ── One asset ─────────────────────────────────────────────────────────────
# Last, after every literal sub-path, which is how it reads: the collection,
# then its named views, then one member of it. CamelRouter enforces that order
# regardless (a `/{asset_id}` above `/allowlist` would otherwise swallow it),
# so this is for the reader rather than for the router.


@assets_router.patch("/{asset_id}", response=AssetOut)
def patch_asset(request: HttpRequest, asset_id: str, payload: AssetPatchIn):  # type: ignore[no-untyped-def]
    require("asset.configure")

    with operator_scope(request, reason="asset update"):
        asset = services.get_asset(asset_id)

    from apps.common.context import tenant_context

    with tenant_context(str(asset.tenant_id)):
        changes = {
            key: value
            for key, value in {
                "label": payload.label,
                "label_ar": payload.label_ar,
                "cadence_override": payload.cadence_override,
                "severity_floor": payload.severity_floor,
                "is_active": payload.is_active,
            }.items()
            if value is not None
        }
        return asset_out(services.update_asset(services.get_asset(asset_id), **changes))


@assets_router.delete("/{asset_id}", response=AssetOut)
def deactivate_asset(request: HttpRequest, asset_id: str):  # type: ignore[no-untyped-def]
    """Stop monitoring. Assets are never hard-deleted.

    Findings reference the asset that produced them, and a case whose origin
    has vanished cannot be explained to a client or to an auditor.
    """
    require("asset.configure")

    from apps.common.context import tenant_context

    with operator_scope(request, reason="asset deactivation"):
        asset = services.get_asset(asset_id)

    with tenant_context(str(asset.tenant_id)):
        return asset_out(services.deactivate_asset(services.get_asset(asset_id)))
