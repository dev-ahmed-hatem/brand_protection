"""API keys, webhook delivery, CEF syslog and integration health.

:func:`emit_event` is called from across the platform and is written to be
impossible to get wrong from a caller's side: it never raises, never blocks on
a slow endpoint, and never fails the business transaction that triggered it. A
webhook is a courtesy to a third party; a case state change is the product.

Delivery itself is a Celery task. Retries use exponential backoff capped by
``WEBHOOK_MAX_ATTEMPTS``, and an endpoint that fails repeatedly is marked
``failing`` rather than silently retried forever — FR-API-07 again: an
operator has to be able to tell a quiet endpoint from a broken one.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import timedelta
from typing import Any
from urllib import error as urlerror
from urllib import request as urlrequest

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.common import crypto
from apps.common.context import current_principal, system_context, tenant_context
from apps.common.enums import ApiScope, WebhookEvent
from apps.common.errors import Conflict, NotFound, RateLimited, ValidationFailed

from .models import ApiKey, CefTarget, Integration, WebhookDelivery, WebhookEndpoint

logger = logging.getLogger(__name__)

API_KEY_PREFIX = "bpk_"
WEBHOOK_TIMEOUT_SECONDS = 10


# ── API keys (FR-API-03, FR-API-04) ───────────────────────────────────────


@dataclass(frozen=True, slots=True)
class IssuedKey:
    api_key: ApiKey
    #: Shown once, never stored in full, and never retrievable again.
    secret: str


def issue_api_key(
    tenant,
    *,
    label: str,
    scopes: list[str],
    expires_at: Any = None,
    rate_limit_per_min: int | None = None,
) -> IssuedKey:
    """Mint a key, returning the secret exactly once.

    Only a keyed hash and a display prefix are stored, so the table does not
    hand an attacker a working credential for every tenant.
    """
    from apps.accounts.permissions import require

    require("integration.manage")

    unknown = set(scopes) - set(ApiScope.values)
    if unknown:
        raise ValidationFailed(
            f"Unknown scope(s): {', '.join(sorted(unknown))}", field="scopes"
        )

    secret = f"{API_KEY_PREFIX}{crypto.new_token(32)}"
    principal = current_principal()

    api_key = ApiKey.objects.create(
        tenant=tenant,
        label=label,
        prefix=secret[:12],
        key_fingerprint=crypto.token_fingerprint(secret),
        scopes=scopes,
        created_by_id=principal.actor_id if principal.actor_type == "user" else None,
        expires_at=expires_at,
        rate_limit_per_min=rate_limit_per_min or settings.API_KEY_DEFAULT_RATE_LIMIT_PER_MIN,
    )

    from apps.audit.services import record

    record(
        category="config",
        action="api_key.issued",
        action_ar="إصدار مفتاح واجهة برمجية",
        object_type="api_key",
        object_id=str(api_key.pk),
        tenant_id=str(tenant.pk),
        after=f"{label} ({api_key.prefix}…) scopes={','.join(scopes)}",
    )

    return IssuedKey(api_key=api_key, secret=secret)


def authenticate_api_key(secret: str) -> ApiKey:
    """Resolve a presented key, or refuse.

    The lookup is by fingerprint, so a timing difference between a wrong key
    and a right one does not reveal which prefix exists.
    """
    from apps.common.errors import AuthenticationRequired

    if not secret or not secret.startswith(API_KEY_PREFIX):
        raise AuthenticationRequired("That API key is not valid")

    api_key = (
        ApiKey.unsafe.filter(key_fingerprint=crypto.token_fingerprint(secret))
        .select_related("tenant")
        .first()
    )
    if api_key is None:
        raise AuthenticationRequired("That API key is not valid")

    if not api_key.usable:
        if api_key.expires_at and api_key.expires_at <= timezone.now():
            api_key.status = ApiKey.Status.EXPIRED
            api_key.save(update_fields=["status", "updated_at"])
        raise AuthenticationRequired(
            f"That API key is {api_key.status}",
            message_ar="مفتاح الواجهة البرمجية غير صالح",
        )

    _enforce_rate_limit(api_key)

    api_key.last_used_at = timezone.now()
    api_key.save(update_fields=["last_used_at", "updated_at"])
    return api_key


def _enforce_rate_limit(api_key: ApiKey) -> None:
    """FR-API-04 — requests per minute, per key.

    Counted in the cache rather than the database: a rate limiter that writes
    a row per request is a rate limiter that becomes the bottleneck it was
    meant to protect against. On the dev locmem cache this is per-process,
    which is correct there because there is one process.
    """
    from django.core.cache import cache

    window = timezone.now().strftime("%Y%m%d%H%M")
    bucket = f"apikey:{api_key.pk}:{window}"

    try:
        count = cache.get_or_set(bucket, 0, timeout=120)
        count = cache.incr(bucket)
    except ValueError:
        # The key expired between get_or_set and incr.
        cache.set(bucket, 1, timeout=120)
        count = 1

    if count > api_key.rate_limit_per_min:
        raise RateLimited(
            f"This key is limited to {api_key.rate_limit_per_min} requests per "
            f"minute.",
            message_ar=f"الحد المسموح {api_key.rate_limit_per_min} طلب في الدقيقة.",
            retry_after=60,
        )


def usage_last_hour(api_key: ApiKey) -> int:
    """Approximate recent usage, for the key list screen."""
    from django.core.cache import cache

    now = timezone.now()
    total = 0
    for minute in range(60):
        window = (now - timedelta(minutes=minute)).strftime("%Y%m%d%H%M")
        total += cache.get(f"apikey:{api_key.pk}:{window}") or 0
    return total


def revoke_api_key(api_key_id: str) -> ApiKey:
    from apps.accounts.permissions import require

    require("integration.manage")

    api_key = ApiKey.objects.filter(pk=api_key_id).first()
    if api_key is None:
        raise NotFound(f"No API key {api_key_id}")
    if api_key.status == ApiKey.Status.REVOKED:
        return api_key

    api_key.status = ApiKey.Status.REVOKED
    api_key.revoked_at = timezone.now()
    api_key.save(update_fields=["status", "revoked_at", "updated_at"])

    from apps.audit.services import record

    record(
        category="config",
        action="api_key.revoked",
        action_ar="إلغاء مفتاح واجهة برمجية",
        object_type="api_key",
        object_id=str(api_key.pk),
        tenant_id=str(api_key.tenant_id),
        before="active",
        after="revoked",
    )
    return api_key


def list_api_keys(tenant_id: str | None = None) -> list[ApiKey]:
    """Active keys first, then by creation date.

    A revoked key stays visible — it is part of the record of who had access
    — but never at the top.
    """
    qs = ApiKey.objects.select_related("created_by", "tenant")
    if tenant_id:
        qs = qs.filter(tenant_id=tenant_id)

    rows = list(qs)
    rows.sort(key=lambda k: (k.status != ApiKey.Status.ACTIVE, -k.created_at.timestamp()))
    return rows


# ── Webhooks (FR-API-05) ──────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class CreatedEndpoint:
    endpoint: WebhookEndpoint
    secret: str


def create_webhook(
    tenant, *, url: str, events: list[str]
) -> CreatedEndpoint:
    from apps.accounts.permissions import require

    require("integration.manage")

    unknown = set(events) - set(WebhookEvent.values)
    if unknown:
        raise ValidationFailed(
            f"Unknown event(s): {', '.join(sorted(unknown))}", field="events"
        )
    if not url.startswith("https://"):
        raise ValidationFailed(
            "A webhook endpoint must use HTTPS: the payload carries case "
            "identifiers and findings.",
            message_ar="يجب أن تستخدم نقطة الاستقبال HTTPS.",
            field="url",
        )

    secret = crypto.new_token(32)
    principal = current_principal()

    endpoint = WebhookEndpoint.objects.create(
        tenant=tenant,
        url=url,
        events=events,
        secret_encrypted=crypto.encrypt_with_master(secret),
        secret_prefix=secret[:8],
        created_by_id=principal.actor_id if principal.actor_type == "user" else None,
    )

    from apps.audit.services import record

    record(
        category="config",
        action="webhook.created",
        action_ar="إضافة نقطة استقبال",
        object_type="webhook_endpoint",
        object_id=str(endpoint.pk),
        tenant_id=str(tenant.pk),
        after=f"{url} for {len(events)} event(s)",
    )

    return CreatedEndpoint(endpoint=endpoint, secret=secret)


def emit_event(
    event: str, *, tenant_id: str, object_id: str, payload: dict[str, Any]
) -> int:
    """Queue a webhook delivery to every subscribed endpoint.

    Never raises. This is called from inside case transitions, takedown
    submissions and escalation decisions, and a webhook failure must not roll
    back any of them — a third party's outage is not our transaction's problem.
    """
    try:
        return _queue_deliveries(
            event, tenant_id=tenant_id, object_id=object_id, payload=payload
        )
    except Exception:
        logger.exception(
            "webhook emission failed",
            extra={"event": event, "tenant_id": tenant_id, "object_id": object_id},
        )
        return 0


def _queue_deliveries(
    event: str, *, tenant_id: str, object_id: str, payload: dict[str, Any]
) -> int:
    endpoints = [
        e
        for e in WebhookEndpoint.unsafe.filter(
            tenant_id=tenant_id,
            status__in=[WebhookEndpoint.Status.ACTIVE, WebhookEndpoint.Status.FAILING],
        )
        if e.subscribes_to(event)
    ]
    if not endpoints:
        _emit_cef(event, tenant_id=tenant_id, payload=payload)
        return 0

    queued = 0
    for endpoint in endpoints:
        delivery = WebhookDelivery.objects.create(
            tenant_id=tenant_id,
            endpoint=endpoint,
            event=event,
            object_id=str(object_id),
            payload={
                "event": event,
                "objectId": str(object_id),
                "occurredAt": timezone.now().isoformat(),
                "tenantId": str(tenant_id),
                "data": payload,
            },
            outcome=WebhookDelivery.Outcome.RETRYING,
            max_attempts=settings.WEBHOOK_MAX_ATTEMPTS,
        )
        queued += 1

        from .tasks import deliver_webhook

        # on_commit so the row is visible to the worker: an eager task would
        # otherwise read a delivery its own transaction has not committed.
        transaction.on_commit(
            lambda delivery_id=str(delivery.pk): deliver_webhook.delay(delivery_id)
        )

    _emit_cef(event, tenant_id=tenant_id, payload=payload)
    return queued


def attempt_delivery(delivery_id: str) -> WebhookDelivery:
    """Deliver one webhook, signed, and record the outcome."""
    delivery = (
        WebhookDelivery.unsafe.filter(pk=delivery_id)
        .select_related("endpoint")
        .first()
    )
    if delivery is None:
        raise NotFound(f"No webhook delivery {delivery_id}")

    endpoint = delivery.endpoint
    body = json.dumps(delivery.payload, ensure_ascii=False).encode()
    timestamp = str(int(timezone.now().timestamp()))

    try:
        secret = crypto.decrypt_with_master(endpoint.secret_encrypted)
    except crypto.KeyUnavailable:
        delivery.outcome = WebhookDelivery.Outcome.FAILED
        delivery.error = "signing secret could not be decrypted"
        delivery.save(update_fields=["outcome", "error"])
        return delivery

    signature = crypto.webhook_signature(secret, timestamp, body)

    request = urlrequest.Request(
        endpoint.url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "User-Agent": f"{settings.BRAND['name']}-Webhook/1.0",
            "X-BP-Event": delivery.event,
            "X-BP-Delivery": str(delivery.pk),
            "X-BP-Timestamp": timestamp,
            # The timestamp is inside the signed material, so a captured
            # delivery cannot be replayed indefinitely.
            "X-BP-Signature": signature,
        },
    )

    started = timezone.now()
    try:
        with urlrequest.urlopen(request, timeout=WEBHOOK_TIMEOUT_SECONDS) as response:
            status = response.status
            error = ""
    except urlerror.HTTPError as exc:
        status, error = exc.code, f"HTTP {exc.code}"
    except Exception as exc:  # noqa: BLE001
        status, error = None, str(exc)[:500]

    latency = int((timezone.now() - started).total_seconds() * 1000)
    delivered = status is not None and 200 <= status < 300

    delivery.http_status = status
    delivery.latency_ms = latency
    delivery.error = error

    if delivered:
        delivery.outcome = WebhookDelivery.Outcome.DELIVERED
        delivery.next_retry_at = None
    elif delivery.attempt >= delivery.max_attempts:
        delivery.outcome = WebhookDelivery.Outcome.FAILED
        delivery.next_retry_at = None
    else:
        delivery.outcome = WebhookDelivery.Outcome.RETRYING
        # Exponential backoff: 1, 2, 4, 8 minutes.
        delivery.next_retry_at = timezone.now() + timedelta(
            minutes=2 ** (delivery.attempt - 1)
        )

    delivery.save(
        update_fields=[
            "http_status", "latency_ms", "error", "outcome", "next_retry_at", "updated_at",
        ]
    )
    _update_endpoint_health(endpoint, delivered=delivered)
    return delivery


def _update_endpoint_health(endpoint: WebhookEndpoint, *, delivered: bool) -> None:
    endpoint.last_delivery_at = timezone.now()

    if delivered:
        endpoint.delivered_24h += 1
        endpoint.consecutive_failures = 0
        if endpoint.status == WebhookEndpoint.Status.FAILING:
            endpoint.status = WebhookEndpoint.Status.ACTIVE
    else:
        endpoint.failed_24h += 1
        endpoint.consecutive_failures += 1
        # Marked failing rather than retried forever, so the integrations
        # screen distinguishes it from an endpoint nobody is sending to.
        if endpoint.consecutive_failures >= 5:
            endpoint.status = WebhookEndpoint.Status.FAILING

    endpoint.save(
        update_fields=[
            "last_delivery_at", "delivered_24h", "failed_24h",
            "consecutive_failures", "status", "updated_at",
        ]
    )


def retry_pending_deliveries() -> int:
    """Re-attempt deliveries whose backoff has elapsed."""
    due = WebhookDelivery.unsafe.filter(
        outcome=WebhookDelivery.Outcome.RETRYING, next_retry_at__lte=timezone.now()
    ).select_related("endpoint")

    attempted = 0
    with system_context("webhook retry sweep"):
        for delivery in due[:200]:
            with tenant_context(str(delivery.tenant_id)):
                delivery.attempt += 1
                delivery.save(update_fields=["attempt"])
                attempt_delivery(str(delivery.pk))
                attempted += 1
    return attempted


def list_webhooks(tenant_id: str | None = None) -> list[WebhookEndpoint]:
    qs = WebhookEndpoint.objects.select_related("tenant", "created_by")
    if tenant_id:
        qs = qs.filter(tenant_id=tenant_id)
    return list(qs)


def list_deliveries(
    *, endpoint_id: str | None = None, tenant_id: str | None = None, limit: int = 100
) -> list[WebhookDelivery]:
    qs = WebhookDelivery.objects.select_related("endpoint")
    if endpoint_id:
        qs = qs.filter(endpoint_id=endpoint_id)
    if tenant_id:
        qs = qs.filter(tenant_id=tenant_id)
    return list(qs.order_by("-at")[:limit])


def set_webhook_status(endpoint_id: str, *, status: str) -> WebhookEndpoint:
    from apps.accounts.permissions import require

    require("integration.manage")

    endpoint = WebhookEndpoint.objects.filter(pk=endpoint_id).first()
    if endpoint is None:
        raise NotFound(f"No webhook endpoint {endpoint_id}")
    if status not in WebhookEndpoint.Status.values:
        raise Conflict(f"{status} is not a webhook status")

    before = endpoint.status
    endpoint.status = status
    if status == WebhookEndpoint.Status.ACTIVE:
        endpoint.consecutive_failures = 0
    endpoint.save(update_fields=["status", "consecutive_failures", "updated_at"])

    from apps.audit.services import record

    record(
        category="config",
        action="webhook.status_changed",
        action_ar="تغيير حالة نقطة الاستقبال",
        object_type="webhook_endpoint",
        object_id=str(endpoint.pk),
        tenant_id=str(endpoint.tenant_id),
        before=before,
        after=status,
    )
    return endpoint


# ── CEF syslog (FR-API-06, D-17) ──────────────────────────────────────────

#: CEF severity is 0–10; our five levels map onto it.
_CEF_SEVERITY = {
    "critical": 10, "high": 8, "medium": 5, "low": 3, "informational": 1,
}


def cef_record(event: str, *, tenant_id: str, payload: dict[str, Any]) -> str:
    """One CEF line.

    The format is fixed by the standard: pipe-delimited header, then
    space-separated key=value extensions with pipes and equals signs escaped.
    Getting the escaping wrong is the usual reason a SIEM silently drops
    records, so it is done explicitly rather than by string formatting.
    """
    severity = _CEF_SEVERITY.get(str(payload.get("severity", "")), 4)

    def escape_header(value: str) -> str:
        return str(value).replace("\\", "\\\\").replace("|", "\\|")

    def escape_extension(value: str) -> str:
        return (
            str(value)
            .replace("\\", "\\\\")
            .replace("=", "\\=")
            .replace("\n", " ")
            .replace("\r", " ")
        )

    header = "|".join(
        [
            "CEF:0",
            # CEF slots one and two are vendor then product. The vendor is
            # the operator; the product is what it does.
            settings.BRAND["name"],
            "Brand Protection",
            "1.0",
            escape_header(event),
            escape_header(event.replace(".", " ").title()),
            str(severity),
        ]
    )

    extensions = {
        "end": timezone.now().strftime("%b %d %Y %H:%M:%S"),
        "cs1Label": "tenantId",
        "cs1": tenant_id,
        "cs2Label": "caseRef",
        "cs2": payload.get("caseRef", ""),
        "cs3Label": "identifier",
        "cs3": payload.get("identifier", ""),
        "cs4Label": "state",
        "cs4": payload.get("state", payload.get("outcome", "")),
        "cat": event,
    }

    rendered = " ".join(
        f"{key}={escape_extension(value)}" for key, value in extensions.items() if value
    )
    return f"{header}|{rendered}"


def _emit_cef(event: str, *, tenant_id: str, payload: dict[str, Any]) -> None:
    """Send a CEF line to each configured SIEM target.

    Best-effort by design, like the webhooks: a SIEM that is down must not
    stop a case from changing state.
    """
    targets = list(CefTarget.unsafe.filter(tenant_id=tenant_id, is_active=True))
    if not targets:
        return

    line = cef_record(event, tenant_id=tenant_id, payload=payload)

    for target in targets:
        try:
            _send_syslog(target, line)
            target.sent_24h += 1
            target.last_sent_at = timezone.now()
            target.last_error = ""
        except Exception as exc:  # noqa: BLE001
            target.failed_24h += 1
            target.last_error = str(exc)[:500]
            logger.warning("CEF delivery failed to %s: %s", target.host, exc)

        target.save(
            update_fields=[
                "sent_24h", "failed_24h", "last_sent_at", "last_error", "updated_at",
            ]
        )


def _send_syslog(target: CefTarget, line: str) -> None:
    import socket

    payload = f"<134>{line}".encode()

    if target.protocol == "udp":
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(5)
            sock.sendto(payload, (target.host, target.port))
        return

    with socket.create_connection((target.host, target.port), timeout=5) as sock:
        if target.protocol == "tls":
            import ssl

            context = ssl.create_default_context()
            with context.wrap_socket(sock, server_hostname=target.host) as secure:
                secure.sendall(payload + b"\n")
            return
        sock.sendall(payload + b"\n")


# ── Integration health (FR-API-07) ────────────────────────────────────────

#: The connector catalogue. Seeded as data so the integrations screen reflects
#: what the platform is *meant* to have, including connectors that are not
#: configured yet — which FR-API-07 counts separately from an outage.
CATALOGUE: list[dict[str, Any]] = [
    {
        "slug": "ct-logs", "name": "Certificate Transparency",
        "name_ar": "سجلات شفافية الشهادات", "category": "collection",
        "dependency": "New-certificate detection stops; look-alike domains are "
                      "only found on the daily zone-file pass.",
        "dependency_ar": "يتوقف رصد الشهادات الجديدة ويبقى الاعتماد على الملف اليومي.",
        "auth_kind": "none", "milestone": "M1",
    },
    {
        "slug": "nrd-feed", "name": "Newly registered domains",
        "name_ar": "النطاقات المسجَّلة حديثاً", "category": "collection",
        "dependency": "Daily registration sweep stops; detection falls back to "
                      "Certificate Transparency only.",
        "dependency_ar": "يتوقف الفحص اليومي للنطاقات الجديدة.",
        "auth_kind": "none", "milestone": "M1",
    },
    {
        "slug": "rdap", "name": "RDAP / WHOIS", "name_ar": "خدمة بيانات التسجيل",
        "category": "enrichment",
        "dependency": "Registration age and registrar are unavailable, so two "
                      "of the strongest scoring factors stop contributing.",
        "dependency_ar": "تتوقف بيانات عمر التسجيل والمُسجّل، وهي من أقوى عوامل التقييم.",
        "auth_kind": "none", "milestone": "M1",
    },
    {
        "slug": "dns", "name": "DNS resolution", "name_ar": "تحليل أسماء النطاقات",
        "category": "enrichment",
        "dependency": "Hosting state cannot be determined; candidates cannot be "
                      "classified as live.",
        "dependency_ar": "لا يمكن تحديد حالة الاستضافة أو تصنيف النطاق كنشط.",
        "auth_kind": "none", "milestone": "M1",
    },
    {
        "slug": "capture", "name": "Page capture", "name_ar": "التقاط الصفحات",
        "category": "collection",
        "dependency": "No screenshots, DOM or HAR evidence. Findings are still "
                      "raised from registration data, with no visual scoring.",
        "dependency_ar": "لا توجد لقطات أو أدلة بنية الصفحة؛ تبقى النتائج من بيانات التسجيل.",
        "auth_kind": "none", "milestone": "M1",
    },
    {
        "slug": "llm-gateway", "name": "Model gateway", "name_ar": "بوابة النموذج",
        "category": "ai",
        "dependency": "Agent enrichment pauses. Detection, scoring, case "
                      "creation and reporting continue unaffected.",
        "dependency_ar": "يتوقف إثراء الوكيل. الرصد والتقييم والتقارير تعمل بشكل طبيعي.",
        "auth_kind": "api_key", "milestone": "M2",
    },
    {
        "slug": "mail", "name": "Operator mailboxes", "name_ar": "صناديق بريد المشغّل",
        "category": "mail",
        "dependency": "Takedowns cannot be submitted by email and provider "
                      "replies are not read. Drafts queue safely.",
        "dependency_ar": "لا يمكن إرسال طلبات الإزالة أو قراءة الردود؛ تبقى المسودات في الانتظار.",
        "auth_kind": "service_account", "milestone": "M1",
    },
    {
        "slug": "meta-graph", "name": "Meta Graph API", "name_ar": "واجهة ميتا",
        "category": "social",
        "dependency": "Social impersonation detection stops. Domain detection "
                      "is unaffected.",
        "dependency_ar": "يتوقف رصد انتحال الهوية على الشبكات الاجتماعية.",
        "auth_kind": "oauth_app", "milestone": "M2",
    },
    {
        "slug": "youtube-data", "name": "YouTube Data API", "name_ar": "واجهة يوتيوب",
        "category": "social",
        "dependency": "Channel impersonation is no longer searched for. Every "
                      "other channel is unaffected.",
        "dependency_ar": "يتوقف البحث عن القنوات المنتحلة دون تأثير على بقية القنوات.",
        "auth_kind": "api_key", "milestone": "M2",
    },
    {
        "slug": "app-store", "name": "Apple App Store search", "name_ar": "بحث متجر أبل",
        "category": "social",
        "dependency": "Cloned and trojanised application listings are no longer "
                      "searched for.",
        "dependency_ar": "يتوقف البحث عن التطبيقات المنتحلة.",
        # The only connector here that needs no credential at all.
        "auth_kind": "none", "milestone": "M2",
    },
    {
        "slug": "web-search", "name": "Scoped web search", "name_ar": "بحث الويب المُوجَّه",
        "category": "social",
        "dependency": "Facebook, TikTok, LinkedIn and Google Play lose their "
                      "only collection route — none of the four offers a public "
                      "search of its own. Instagram falls back to handle "
                      "lookup, which needs Meta access.",
        "dependency_ar": "تفقد فيسبوك وتيك توك ولينكد إن وجوجل بلاي مسار الرصد الوحيد المتاح لها.",
        "auth_kind": "api_key", "milestone": "M2",
    },
    {
        "slug": "reputation", "name": "URL reputation", "name_ar": "سمعة الروابط",
        "category": "enrichment",
        "dependency": "Two scoring factors stop contributing; everything else "
                      "is unchanged.",
        "dependency_ar": "يتوقف عاملان من عوامل التقييم فقط.",
        "auth_kind": "api_key", "milestone": "M2",
    },
    {
        "slug": "webhooks", "name": "Outbound webhooks", "name_ar": "نقاط الاستقبال",
        "category": "outbound",
        "dependency": "Client SIEM integrations stop receiving events. Nothing "
                      "inside the platform is affected.",
        "dependency_ar": "تتوقف التكاملات مع أنظمة العميل دون تأثير داخلي.",
        "auth_kind": "none", "milestone": "M3", "per_tenant": True,
    },
    {
        "slug": "cef-syslog", "name": "CEF syslog", "name_ar": "سجل CEF",
        "category": "outbound",
        "dependency": "SIEM log forwarding stops.",
        "dependency_ar": "يتوقف إرسال السجلات إلى نظام العميل.",
        "auth_kind": "none", "milestone": "M3", "per_tenant": True,
    },
    {
        "slug": "oidc", "name": "OIDC federation", "name_ar": "الهوية الموحدة",
        "category": "identity",
        "dependency": "Federated sign-in stops; local accounts continue to work.",
        "dependency_ar": "يتوقف الدخول الموحد؛ الحسابات المحلية تعمل.",
        "auth_kind": "oidc", "milestone": "M3",
    },
]


def seed_integrations() -> int:
    """Install the connector catalogue. Idempotent."""
    created = 0
    for entry in CATALOGUE:
        _, made = Integration.objects.get_or_create(
            slug=entry["slug"],
            defaults={
                "name": entry["name"],
                "name_ar": entry["name_ar"],
                "category": entry["category"],
                "dependency": entry["dependency"],
                "dependency_ar": entry["dependency_ar"],
                "auth_kind": entry["auth_kind"],
                "milestone": entry["milestone"],
                "per_tenant": entry.get("per_tenant", False),
                "status": Integration.Status.NOT_CONFIGURED,
            },
        )
        created += int(made)
    return created


#: Which adapter backs which catalogue entry, so health reflects reality.
#: Which adapter reports each connector's health.
#:
#: A slug absent from this map is skipped by :func:`refresh_health` and keeps
#: its creation default of ``not_configured`` for ever — which was the right
#: answer for ``meta-graph`` while nothing was built behind it, and is the wrong
#: one now. The four social slugs all read the same adapter because they are
#: four sources inside one provider; the per-platform breakdown is in its
#: capability matrix (FR-SOC-08), which the social health screen reads instead.
_ADAPTER_FOR_SLUG = {
    "ct-logs": "feeds", "nrd-feed": "feeds", "rdap": "feeds",
    "dns": "feeds", "reputation": "feeds",
    "capture": "capture", "llm-gateway": "llm", "mail": "mail",
    "meta-graph": "social", "youtube-data": "social",
    "app-store": "social", "web-search": "social",
}


def refresh_health() -> list[Integration]:
    """Update each connector's health from its adapter.

    The adapter's own ``synthetic`` flag is what keeps the screen honest: a
    mock reports ``degraded`` with "no live feed is configured", never
    ``available``, so a green dashboard cannot imply an integration that does
    not exist yet.
    """
    from adapters.base import all_adapters

    adapters = all_adapters()
    health = {name: adapter.health() for name, adapter in adapters.items()}
    updated: list[Integration] = []

    for integration in Integration.objects.all():
        adapter_name = _ADAPTER_FOR_SLUG.get(integration.slug)
        if adapter_name is None:
            updated.append(integration)
            continue

        state = health[adapter_name]
        integration.status = state.status
        integration.last_success_at = state.last_success_at
        integration.last_error_at = state.last_error_at
        integration.last_error = state.last_error or state.detail
        integration.last_error_ar = state.detail_ar
        integration.rate_limit_used = state.rate_limit_used
        integration.rate_limit_total = state.rate_limit_total
        integration.rate_limit_window = state.rate_limit_window
        integration.adapter_path = type(adapters[adapter_name]).__module__ + "." + type(
            adapters[adapter_name]
        ).__name__
        integration.save(
            update_fields=[
                "status", "last_success_at", "last_error_at", "last_error",
                "last_error_ar", "rate_limit_used", "rate_limit_total",
                "rate_limit_window", "adapter_path", "updated_at",
            ]
        )
        updated.append(integration)

    return updated


def health_summary() -> dict[str, Any]:
    """Counts for the integrations header strip.

    ``notConfigured`` is counted separately from ``unavailable`` on purpose:
    an M3 connector nobody has set up is not an outage.
    """
    rows = list(Integration.objects.all())

    def count(status: str) -> int:
        return sum(1 for row in rows if row.status == status)

    return {
        "total": len(rows),
        "available": count(Integration.Status.AVAILABLE),
        "degraded": count(Integration.Status.DEGRADED),
        "unavailable": count(Integration.Status.UNAVAILABLE),
        "notConfigured": count(Integration.Status.NOT_CONFIGURED),
        "retries24h": sum(row.retries_24h for row in rows),
    }


def list_integrations() -> list[Integration]:
    return list(Integration.objects.all())


def get_integration(slug_or_id: str) -> Integration:
    integration = Integration.objects.filter(slug=slug_or_id).first()
    if integration is None:
        try:
            integration = Integration.objects.filter(pk=slug_or_id).first()
        except (ValueError, TypeError):
            integration = None
    if integration is None:
        raise NotFound(f"No integration {slug_or_id}")
    return integration
