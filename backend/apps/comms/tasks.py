"""Mail polling and delivery tasks."""

from __future__ import annotations

from celery import shared_task


@shared_task(name="comms.poll_mailboxes")
def poll_mailboxes_task() -> dict[str, int]:
    """Read replies and thread them onto their submissions (AC-M3-04)."""
    from .services import poll_mailboxes

    result = poll_mailboxes()
    return {
        "received": result.received,
        "threaded": result.threaded,
        "acted": result.acted,
        "needsReview": result.needs_review,
        "unmatched": result.unmatched,
    }


@shared_task(name="comms.verify_mailboxes")
def verify_mailboxes_task() -> dict[str, int]:
    from apps.common.context import system_context

    from .services import verify_mailboxes

    with system_context("mailbox verification"):
        return {"checked": len(verify_mailboxes())}
