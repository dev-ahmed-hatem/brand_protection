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
from celery.signals import task_postrun, task_prerun

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

app = Celery("brand_protection")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()


def tenant_queue(prefix: str, tenant_id: str) -> str:
    """Name of the per-tenant queue for a work class."""
    return f"{prefix}.t.{tenant_id}"


#: Context tokens to undo on the way out, keyed by task id.
#:
#: Needed because the two signals are separate functions and the token has to
#: survive between them. Keyed by task id rather than kept in a single slot
#: because eager tasks nest: a task that enqueues another runs it inline,
#: inside its own pre/post pair.
_PRINCIPAL_TOKENS: dict[str, object] = {}


@task_prerun.connect
def reset_principal(task_id: str | None = None, **kwargs: object) -> None:
    """Start every task with no principal bound.

    A worker process is long-lived and reuses its interpreter, so a task that
    forgot to bind its own tenant context would otherwise inherit whatever the
    previous task left behind. Resetting means the failure mode of a task that
    forgets is zero rows, matching the request path.

    The token is kept so ``restore_principal`` can put back what was there.
    """
    from apps.common.context import ANONYMOUS, _principal

    token = _principal.set(ANONYMOUS)
    if task_id is not None:
        _PRINCIPAL_TOKENS[task_id] = token


@task_postrun.connect
def restore_principal(task_id: str | None = None, **kwargs: object) -> None:
    """Put back whatever was bound before the task ran.

    In a worker this changes nothing worth noticing: the previous value was
    already the unbound default, and the next task would reset it anyway.

    Under ``CELERY_TASK_ALWAYS_EAGER`` it is the difference between working
    and not. Eager tasks run inline on the caller's stack, so the reset above
    lands in the *caller's* context — and a signal handler firing a delivery
    task halfway through a scan would leave the rest of that scan unbound,
    with every remaining write refused for having no tenant context. That is
    a confusing failure a long way from its cause, and it is why the seed
    command could not finish.

    Resetting rather than re-setting, so a nested eager task restores to its
    own caller instead of to a value guessed from somewhere else.
    """
    from apps.common.context import _principal

    token = _PRINCIPAL_TOKENS.pop(task_id, None) if task_id is not None else None
    if token is not None:
        _principal.reset(token)  # type: ignore[arg-type]


@app.task(bind=True, name="debug.ping")
def ping(self) -> str:  # type: ignore[no-untyped-def]
    return "pong"
