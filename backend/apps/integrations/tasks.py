"""Webhook delivery tasks.

Delivery is a task rather than an inline HTTP call for one reason: a slow or
hanging endpoint must not hold a request open. The web tier queues and
returns; the notify worker waits.
"""

from __future__ import annotations

import logging

from celery import shared_task

from apps.common.context import system_context, tenant_context

logger = logging.getLogger(__name__)


@shared_task(name="integrations.deliver_webhook", bind=True, max_retries=0)
def deliver_webhook(self, delivery_id: str) -> dict[str, object]:  # type: ignore[no-untyped-def]
    """Deliver one webhook.

    Retries are handled by :func:`retry_pending_deliveries` reading
    ``next_retry_at`` rather than by Celery's own retry mechanism. That keeps
    the backoff state in the database where the operations screen can show it
    — a Celery retry is invisible to the person asking why an endpoint is
    failing.
    """
    from .models import WebhookDelivery
    from .services import attempt_delivery

    delivery = WebhookDelivery.unsafe.filter(pk=delivery_id).first()
    if delivery is None:
        return {"delivered": False, "reason": "delivery row not found"}

    with system_context("webhook delivery"), tenant_context(str(delivery.tenant_id)):
        result = attempt_delivery(delivery_id)
        return {
            "delivered": result.outcome == WebhookDelivery.Outcome.DELIVERED,
            "status": result.http_status,
            "outcome": result.outcome,
        }


@shared_task(name="integrations.retry_webhooks")
def retry_webhooks() -> dict[str, int]:
    from .services import retry_pending_deliveries

    return {"attempted": retry_pending_deliveries()}


@shared_task(name="integrations.refresh_health")
def refresh_integration_health() -> dict[str, int]:
    from .services import refresh_health

    with system_context("integration health refresh"):
        return {"refreshed": len(refresh_health())}


@shared_task(name="integrations.roll_counters")
def roll_24h_counters() -> dict[str, int]:
    """Reset the rolling 24-hour webhook counters.

    Reset rather than computed from the delivery table: the deliveries table
    is high volume and partitioned, and a daily reset of two integers is
    cheaper and accurate enough for a health indicator.
    """
    from .models import WebhookEndpoint

    with system_context("counter roll"):
        return {
            "endpoints": WebhookEndpoint.unsafe.update(
                delivered_24h=0, failed_24h=0
            )
        }
