"""Takedown escalation and effectiveness tasks."""

from __future__ import annotations

from celery import shared_task

from apps.common.context import system_context, tenant_context


@shared_task(name="takedown.escalate_overdue")
def escalate_overdue() -> dict[str, int]:
    """Escalate submissions a provider has not acted on in time.

    Work is never dropped: a provider that goes silent produces an escalation
    through the playbook's path rather than a takedown that quietly ages out.
    """
    from .services import due_for_escalation, escalate

    escalated = 0
    with system_context("takedown escalation sweep"):
        for takedown in due_for_escalation():
            with tenant_context(str(takedown.tenant_id)):
                escalate(
                    takedown,
                    reason=(
                        f"No response within {takedown.escalate_after_days} day(s) "
                        "of submission"
                    ),
                )
                escalated += 1
    return {"escalated": escalated}


@shared_task(name="takedown.recompute_outcomes")
def recompute_playbook_outcomes() -> dict[str, int]:
    from .services import recompute_outcomes

    with system_context("playbook effectiveness"):
        return {"playbooks": recompute_outcomes()}
