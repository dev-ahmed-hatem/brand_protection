"""Hold-timer tasks (FR-ESC-03, FR-ESC-05, FR-ESC-08)."""

from __future__ import annotations

from celery import shared_task


@shared_task(name="escalation.expire_due")
def expire_due_escalations() -> dict[str, int]:
    """Process hold windows that have passed.

    Under the default policy this takes no action beyond recording that the
    window passed, which is the point: hold_indefinitely means a person
    decides, however long that takes (D-08, AC-M3-07).
    """
    from .services import expire_due

    return expire_due()


@shared_task(name="escalation.notify_secondary")
def notify_secondary() -> dict[str, int]:
    from .services import notify_secondary_due

    return {"notified": notify_secondary_due()}
