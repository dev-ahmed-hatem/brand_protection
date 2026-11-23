"""Integration endpoints: API keys, webhooks, CEF targets, health.

Two routers. ``integrations_router`` is the console surface, session
authenticated. ``public_router`` is the machine surface (FR-API-03): API-key
authenticated, read-mostly, and deliberately much narrower — a stolen key
should reach findings and reports, not the configuration that governs them.
"""

from __future__ import annotations

from typing import Any

from django.http import HttpRequest

from apps.accounts.permissions import require
from apps.common.auth import (
    api_key_auth,
    api_key_scope,
    operator_scope,
    require_scope,
    session_auth,
)
from apps.common.context import tenant_context
from apps.common.schemas import CamelRouter, CamelSchema, Ok
from apps.tenancy.services import get_tenant

from . import services
from .models import ApiKey, Integration, WebhookEndpoint

integrations_router = CamelRouter(auth=session_auth)
public_router = CamelRouter(auth=api_key_auth)


class ApiKeyIn(CamelSchema):
    label: str
    scopes: list[str]
    expires_at: Any = None
    rate_limit_per_min: int | None = None


class WebhookIn(CamelSchema):
    url: str
    events: list[str]


class WebhookStatusIn(CamelSchema):
    status: str


class CefIn(CamelSchema):
    host: str
    port: int = 514
    protocol: str = "tls"
    is_active: bool = True


def api_key_out(key: ApiKey) -> dict[str, Any]:
    """Mirrors ApiKey. The secret is never included — it is shown once."""
    return {
        "id": str(key.pk),
        "label": key.label,
        "tenantId": str(key.tenant_id),
        "prefix": key.prefix,
        "scopes": key.scopes or [],
        "createdBy": key.created_by.name if key.created_by else "system",
        "createdAt": key.created_at,
        "lastUsedAt": key.last_used_at,
        "expiresAt": key.expires_at,
        "rateLimitPerMin": key.rate_limit_per_min,
        "usedLastHour": services.usage_last_hour(key),
        "status": key.status,
    }


def webhook_out(endpoint: WebhookEndpoint) -> dict[str, Any]:
    """Mirrors WebhookEndpoint. Only the secret prefix is exposed."""
    return {
        "id": str(endpoint.pk),
        "tenantId": str(endpoint.tenant_id),
        "url": endpoint.url,
        "events": endpoint.events or [],
        "secretPrefix": endpoint.secret_prefix,
        "status": endpoint.status,
        "createdAt": endpoint.created_at,
        "lastDeliveryAt": endpoint.last_delivery_at,
        "delivered24h": endpoint.delivered_24h,
        "failed24h": endpoint.failed_24h,
        "consecutiveFailures": endpoint.consecutive_failures,
    }


def integration_out(integration: Integration) -> dict[str, Any]:
    """Mirrors Integration in frontend/src/lib/types.ts."""
    return {
        "id": integration.slug,
        "name": integration.name,
        "nameAr": integration.name_ar,
        "category": integration.category,
        "dependency": integration.dependency,
        "dependencyAr": integration.dependency_ar,
        "status": integration.status,
        "authKind": integration.auth_kind,
        "rateLimit": (
            {
                "used": integration.rate_limit_used,
                "limit": integration.rate_limit_total,
                "window": integration.rate_limit_window,
                "resetsAt": integration.rate_limit_resets_at,
            }
            if integration.has_quota
            else None
        ),
        "retries24h": integration.retries_24h,
        "lastSuccessAt": integration.last_success_at,
        "lastErrorAt": integration.last_error_at,
        "lastError": integration.last_error or None,
        "lastErrorAr": integration.last_error_ar or None,
        "milestone": integration.milestone,
        "perTenant": integration.per_tenant,
        # Which implementation is actually in force. While the real providers
        # are unbuilt this names the mock, which is what stops a green
        # dashboard implying a live integration.
        "adapter": integration.adapter_path or None,
    }


# ── Health (FR-API-07) ────────────────────────────────────────────────────


@integrations_router.get("", response=dict)
def list_integrations(request: HttpRequest, refresh: bool = True):  # type: ignore[no-untyped-def]
    require("operations.view")

    if refresh:
        services.refresh_health()

    return {
        "summary": services.health_summary(),
        "items": [integration_out(i) for i in services.list_integrations()],
        "adapters": _adapter_states(),
    }


@integrations_router.get("/health", response=dict)
def health(request: HttpRequest):  # type: ignore[no-untyped-def]
    """The health strip, plus what each adapter reports about itself."""
    require("operations.view")
    services.refresh_health()
    return {"summary": services.health_summary(), "adapters": _adapter_states()}


def _adapter_states() -> list[dict[str, Any]]:
    from adapters.base import all_adapters

    rows = []
    for slot, adapter in all_adapters().items():
        state = adapter.health()
        rows.append(
            {
                "slot": slot,
                "name": state.name,
                "status": state.status,
                "detail": state.detail,
                "detailAr": state.detail_ar,
                "lastSuccessAt": state.last_success_at,
                "lastErrorAt": state.last_error_at,
                "lastError": state.last_error or None,
                # The honest flag. Every mock reports `synthetic: true`, and
                # it reaches the UI.
                "synthetic": state.synthetic,
                "implementation": f"{type(adapter).__module__}.{type(adapter).__name__}",
            }
        )
    return rows


@integrations_router.get("/{slug}", response=dict)
def get_integration(request: HttpRequest, slug: str):  # type: ignore[no-untyped-def]
    require("operations.view")
    return integration_out(services.get_integration(slug))


# ── API keys (FR-API-03) ──────────────────────────────────────────────────


@integrations_router.get("/keys/list", response=list[dict])
def list_api_keys(request: HttpRequest, tenant: str | None = None):  # type: ignore[no-untyped-def]
    require("integration.manage")

    with operator_scope(request, tenant, reason="API key list") as scoped:
        return [api_key_out(key) for key in services.list_api_keys(scoped)]


@integrations_router.post("/keys", response=dict)
def create_api_key(request: HttpRequest, tenant: str, payload: ApiKeyIn):  # type: ignore[no-untyped-def]
    """Mint a key. The secret is returned once and never again.

    Only a keyed hash and a display prefix are stored, so the database alone
    does not yield a working credential.
    """
    require("integration.manage")

    with operator_scope(request, tenant, reason="API key issue"):
        issued = services.issue_api_key(
            get_tenant(tenant),
            label=payload.label,
            scopes=payload.scopes,
            expires_at=payload.expires_at,
            rate_limit_per_min=payload.rate_limit_per_min,
        )
        return {
            **api_key_out(issued.api_key),
            "secret": issued.secret,
            "secretShownOnce": True,
        }


@integrations_router.delete("/keys/{key_id}", response=dict)
def revoke_api_key(request: HttpRequest, key_id: str):  # type: ignore[no-untyped-def]
    require("integration.manage")

    with operator_scope(request, reason="API key revocation"):
        key = ApiKey.objects.filter(pk=key_id).first()
        if key is None:
            from apps.common.errors import NotFound

            raise NotFound(f"No API key {key_id}")

    with tenant_context(str(key.tenant_id)):
        return api_key_out(services.revoke_api_key(key_id))


# ── Webhooks (FR-API-05) ──────────────────────────────────────────────────


@integrations_router.get("/webhooks/list", response=list[dict])
def list_webhooks(request: HttpRequest, tenant: str | None = None):  # type: ignore[no-untyped-def]
    require("integration.manage")

    with operator_scope(request, tenant, reason="webhook list") as scoped:
        return [webhook_out(e) for e in services.list_webhooks(scoped)]


@integrations_router.post("/webhooks", response=dict)
def create_webhook(request: HttpRequest, tenant: str, payload: WebhookIn):  # type: ignore[no-untyped-def]
    require("integration.manage")

    with operator_scope(request, tenant, reason="webhook creation"):
        created = services.create_webhook(
            get_tenant(tenant), url=payload.url, events=payload.events
        )
        return {
            **webhook_out(created.endpoint),
            "secret": created.secret,
            "secretShownOnce": True,
            # Receivers need both to verify a delivery.
            "signatureHeader": "X-BP-Signature",
            "timestampHeader": "X-BP-Timestamp",
        }


@integrations_router.patch("/webhooks/{endpoint_id}", response=dict)
def set_webhook_status(request: HttpRequest, endpoint_id: str, payload: WebhookStatusIn):  # type: ignore[no-untyped-def]
    require("integration.manage")

    with operator_scope(request, reason="webhook status"):
        endpoint = WebhookEndpoint.objects.filter(pk=endpoint_id).first()
        if endpoint is None:
            from apps.common.errors import NotFound

            raise NotFound(f"No webhook endpoint {endpoint_id}")

    with tenant_context(str(endpoint.tenant_id)):
        return webhook_out(services.set_webhook_status(endpoint_id, status=payload.status))


@integrations_router.get("/webhooks/deliveries", response=list[dict])
def list_deliveries(  # type: ignore[no-untyped-def]
    request: HttpRequest,
    endpoint: str | None = None,
    tenant: str | None = None,
    limit: int = 100,
):
    """Delivery attempts. Mirrors WebhookDelivery.

    Attempts are rows rather than a counter: "failed five times with a 502
    then succeeded" and "failed once with a 401" need different responses, and
    a counter cannot tell them apart.
    """
    require("integration.manage")

    with operator_scope(request, tenant, reason="webhook deliveries") as scoped:
        return [
            {
                "id": str(d.pk),
                "endpointId": str(d.endpoint_id),
                "event": d.event,
                "objectId": d.object_id,
                "at": d.at,
                "attempt": d.attempt,
                "maxAttempts": d.max_attempts,
                "httpStatus": d.http_status,
                "latencyMs": d.latency_ms,
                "outcome": d.outcome,
                "error": d.error or None,
                "errorAr": d.error_ar or None,
                "nextRetryAt": d.next_retry_at,
            }
            for d in services.list_deliveries(
                endpoint_id=endpoint, tenant_id=scoped, limit=limit
            )
        ]


@integrations_router.post("/webhooks/retry", response=dict)
def retry_deliveries(request: HttpRequest):  # type: ignore[no-untyped-def]
    require("integration.manage")
    return {"attempted": services.retry_pending_deliveries()}


# ── CEF (FR-API-06) ───────────────────────────────────────────────────────


@integrations_router.get("/cef/{tenant_id}", response=list[dict])
def list_cef_targets(request: HttpRequest, tenant_id: str):  # type: ignore[no-untyped-def]
    require("integration.manage")

    from .models import CefTarget

    with operator_scope(request, tenant_id, reason="CEF targets") as scoped:
        return [
            {
                "id": str(target.pk),
                "host": target.host,
                "port": target.port,
                "protocol": target.protocol,
                "isActive": target.is_active,
                "lastSentAt": target.last_sent_at,
                "lastError": target.last_error or None,
                "sent24h": target.sent_24h,
                "failed24h": target.failed_24h,
            }
            for target in CefTarget.objects.for_tenant(str(scoped))
        ]


@integrations_router.post("/cef/{tenant_id}", response=dict)
def create_cef_target(request: HttpRequest, tenant_id: str, payload: CefIn):  # type: ignore[no-untyped-def]
    require("integration.manage")

    from .models import CefTarget

    with operator_scope(request, tenant_id, reason="CEF target"):
        target = CefTarget.objects.create(
            tenant=get_tenant(tenant_id),
            host=payload.host,
            port=payload.port,
            protocol=payload.protocol,
            is_active=payload.is_active,
        )

        from apps.audit.services import record

        record(
            category="config",
            action="cef_target.created",
            action_ar="إضافة هدف CEF",
            object_type="cef_target",
            object_id=str(target.pk),
            tenant_id=tenant_id,
            after=f"{target.host}:{target.port}/{target.protocol}",
        )
        return {"id": str(target.pk), "host": target.host, "port": target.port}


@integrations_router.get("/cef/preview/{event}", response=dict)
def preview_cef(request: HttpRequest, event: str, tenant: str):  # type: ignore[no-untyped-def]
    """Show the CEF line an event would produce.

    Exists because AC-M3-09 is demonstrated against a test SIEM endpoint with
    "correct signatures and field mapping", and field mapping is far easier to
    agree with a client from a rendered example than from a specification.
    """
    require("integration.manage")

    line = services.cef_record(
        event,
        tenant_id=tenant,
        payload={
            "caseRef": "BP-2026-0001",
            "identifier": "example-login.com",
            "severity": "critical",
            "state": "confirmed",
        },
    )
    return {"event": event, "line": line}


# ── The machine surface (FR-API-03) ───────────────────────────────────────


@public_router.get("/whoami", response=dict)
def whoami(request: HttpRequest):  # type: ignore[no-untyped-def]
    """What this key is and what it may do."""
    key = request.api_key  # type: ignore[attr-defined]
    with api_key_scope(request) as tenant_id:
        return {
            "tenantId": tenant_id,
            "label": key.label,
            "prefix": key.prefix,
            "scopes": key.scopes or [],
            "rateLimitPerMin": key.rate_limit_per_min,
            "expiresAt": key.expires_at,
        }


@public_router.get("/findings", response=dict)
def public_findings(  # type: ignore[no-untyped-def]
    request: HttpRequest,
    severity: str | None = None,
    state: str | None = None,
    open_only: bool = False,
    since_days: int | None = None,
    limit: int = 100,
    offset: int = 0,
):
    """Findings for this key's tenant only.

    The tenant comes from the key, never from a parameter, so there is no
    query a client could construct that reaches another tenant's rows.
    """
    require_scope(request, "findings:read")

    from apps.cases.serializers import case_list_out
    from apps.cases.services import CaseFilters, list_cases

    with api_key_scope(request) as tenant_id:
        qs = list_cases(
            CaseFilters(
                tenant_id=tenant_id,
                severities=[severity] if severity else None,
                states=[state] if state else None,
                open_only=open_only,
                since_days=since_days,
            )
        )
        total = qs.count()
        limit = min(limit, 200)
        rows = qs.select_related("assignee")[offset : offset + limit]

        return {
            "items": [case_list_out(case) for case in rows],
            "total": total,
            "limit": limit,
            "offset": offset,
        }


@public_router.get("/cases/{case_ref}", response=dict)
def public_case(request: HttpRequest, case_ref: str):  # type: ignore[no-untyped-def]
    """One case, redacted the way the portal redacts it.

    The same serialiser as the client portal: internal comments and agent
    internals are not an API client's business either (FR-POR-07).
    """
    require_scope(request, "cases:read")

    from apps.cases.serializers import portal_case_detail_out
    from apps.cases.services import portal_case

    with api_key_scope(request) as tenant_id:
        return portal_case_detail_out(portal_case(case_ref, tenant_id))


@public_router.get("/reports", response=list[dict])
def public_reports(request: HttpRequest):  # type: ignore[no-untyped-def]
    require_scope(request, "reports:read")

    from apps.reporting.api import report_out
    from apps.reporting.services import list_reports

    with api_key_scope(request) as tenant_id:
        return [
            report_out(instance)
            for instance in list_reports(tenant_id)
            if instance.status in {"issued", "superseded"}
        ]


@public_router.post("/cases/{case_ref}/confirm-remediation", response=Ok)
def public_confirm_remediation(request: HttpRequest, case_ref: str):  # type: ignore[no-untyped-def]
    """FR-POR-06 by API, for a client that automates its own confirmation."""
    require_scope(request, "cases:write")

    from apps.cases.services import confirm_remediation, portal_case

    with api_key_scope(request) as tenant_id:
        confirm_remediation(portal_case(case_ref, tenant_id))
        return {"ok": True}


@public_router.get("/events/schema", response=dict)
def event_schema(request: HttpRequest):  # type: ignore[no-untyped-def]
    """The webhook event catalogue and the signing scheme.

    Published so an integrator can verify deliveries without reading our
    source: the signature covers the timestamp and the body, which is what
    stops a captured delivery being replayed indefinitely.
    """
    from apps.common.enums import WebhookEvent

    return {
        "events": list(WebhookEvent.values),
        "signature": {
            "header": "X-BP-Signature",
            "timestampHeader": "X-BP-Timestamp",
            "algorithm": "HMAC-SHA256",
            "signedMaterial": "<timestamp>.<raw request body>",
            "format": "sha256=<hex digest>",
            "note": (
                "Reject a delivery whose timestamp is older than your "
                "tolerance window; the timestamp is inside the signed "
                "material precisely so replay is detectable."
            ),
        },
    }
