"""Celery application (ADR-004).

Queues are per tenant (``scan.t.<tenant_id>``) and consumed round-robin, so a
tenant with a hundred assets cannot starve one with five (FR-SCH-05). The
routing helper lives here because every producer needs it and none of them
should be constructing queue names by hand.

In development, ``CELERY_TASK_ALWAYS_EAGER`` runs tasks inline, so a checkout
needs no broker. The call sites are identical either way.
"""

from __future__ import annotations

import os

from celery import Celery
from celery.signals import task_prerun

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

app = Celery("brand_protection")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()


def tenant_queue(prefix: str, tenant_id: str) -> str:
    """Name of the per-tenant queue for a work class."""
    return f"{prefix}.t.{tenant_id}"


@task_prerun.connect
def reset_principal(**kwargs: object) -> None:
    """Start every task with no principal bound.

    A worker process is long-lived and reuses its interpreter, so a task that
    forgot to bind its own tenant context would otherwise inherit whatever the
    previous task left behind. Resetting means the failure mode of a task that
    forgets is zero rows, matching the request path.
    """
    from apps.common.context import ANONYMOUS, _principal

    _principal.set(ANONYMOUS)


@app.task(bind=True, name="debug.ping")
def ping(self) -> str:  # type: ignore[no-untyped-def]
    return "pong"
