"""The hold timer — AC-M3-07, and the resolution of RISK-01.

RISK-01 is a direct contradiction between the SOW and the Proposal on whether
the platform may act automatically. D-08 settles it: configurable per tenant,
defaulting to ``hold_indefinitely``. AC-M3-07 is the test of that settlement,
and it has three parts:

* with the default policy, hold-window expiry leaves the case pending and
  takes **no** automatic action;
* with ``auto_proceed`` enabled, expiry executes the action and logs it as
  ``acted_on_timeout``, visibly distinct from a human approval;
* both paths are fully logged.

Each is a test below. The first is the one that matters most: it is the half
the SOW requires, and the half that is easiest to break by accident.
"""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.common.context import system_context, tenant_context
from apps.common.enums import EscalationOutcome, TimeoutPolicy

pytestmark = pytest.mark.django_db


@pytest.fixture
def contacts(tenant_a, mailboxes):
    from apps.escalation.services import upsert_contact

    with system_context("test"), tenant_context(str(tenant_a.pk)):
        return [
            upsert_contact(
                tenant_a,
                name="Primary responder",
                email="primary@operator.example",
                tier="primary",
            ),
            upsert_contact(
                tenant_a,
                name="Secondary responder",
                email="secondary@operator.example",
                tier="secondary",
            ),
        ]


@pytest.fixture
def escalation(tenant_a, case_a, contacts):
    from apps.escalation.services import raise_escalation

    with system_context("test"), tenant_context(str(tenant_a.pk)):
        return raise_escalation(case_a).escalation


def _expire(escalation):
    """Move the hold window into the past, without touching the policy."""
    from apps.escalation.models import Escalation

    Escalation.unsafe.filter(pk=escalation.pk).update(
        raised_at=timezone.now() - timedelta(hours=2),
        hold_expires_at=timezone.now() - timedelta(minutes=5),
        secondary_due_at=timezone.now() - timedelta(minutes=35),
    )
    escalation.refresh_from_db()
    return escalation


# ── Raising (FR-ESC-01 … 03) ──────────────────────────────────────────────


def test_raising_captures_the_policy_in_force(tenant_a, case_a, contacts):
    """The escalation records the rule it was created under.

    The tenant's policy can change while a timer is running, and the only
    honest answer to "what rule was this escalation created under?" is the
    one recorded at the time.
    """
    from apps.escalation.services import raise_escalation

    with system_context("test"), tenant_context(str(tenant_a.pk)):
        result = raise_escalation(case_a)

    assert result.escalation.timeout_policy_at_creation == tenant_a.timeout_policy
    assert result.escalation.timeout_policy_at_creation == TimeoutPolicy.HOLD_INDEFINITELY


def test_policy_change_does_not_affect_a_running_timer(
    tenant_a, case_a, contacts, super_admin, acting
):
    from apps.escalation.services import expire_due, raise_escalation, set_timeout_policy

    with system_context("test"), tenant_context(str(tenant_a.pk)):
        escalation = raise_escalation(case_a).escalation

    # The operator switches the tenant to auto_proceed *after* the timer
    # started. The running escalation must still be held.
    with acting(super_admin, tenant_a):
        set_timeout_policy(tenant_a, policy=TimeoutPolicy.AUTO_PROCEED, reason="test")

    _expire(escalation)
    result = expire_due()

    assert result["held"] == 1
    assert result["proceeded"] == 0
    escalation.refresh_from_db()
    assert escalation.outcome == EscalationOutcome.STILL_PENDING


def test_notification_states_the_proposed_action(escalation, tenant_a):
    """FR-ESC-01 — the proposed action is stated explicitly.

    In the body, not merely linked to: a responder reading this on a phone
    has to be able to see what they are approving without opening anything.
    """
    from adapters.base import mail_transport

    sent = mail_transport().outbox.messages
    assert sent, "no escalation notice was sent"
    body = sent[-1].mail.body

    assert escalation.proposed_action in body
    assert "PROPOSED ACTION" in body
    assert str(escalation.hold_minutes) in body
    # And it says what happens if nobody answers.
    assert "no action will be taken" in body


def test_one_open_escalation_per_case(tenant_a, case_a, contacts):
    """A second notice would restart a timer that is already running."""
    from apps.escalation.services import raise_escalation

    with system_context("test"), tenant_context(str(tenant_a.pk)):
        first = raise_escalation(case_a).escalation
        second = raise_escalation(case_a).escalation

    assert first.pk == second.pk


def test_remaining_minutes_goes_negative_when_overdue(escalation):
    """Negative rather than clamped: the review queue shows how long an
    escalation has been sitting past its deadline, and that is the number an
    operator needs."""
    _expire(escalation)
    assert escalation.remaining_minutes < 0
    assert escalation.expired


# ── Expiry under the default policy (AC-M3-07, first half) ────────────────


def test_default_policy_takes_no_action_on_expiry(escalation, tenant_a, case_a):
    """The half the SOW requires. Nothing happens.

    The case stays pending a human decision, the outcome stays
    ``still_pending`` so it remains in the review queue, and no takedown is
    created.
    """
    from apps.escalation.services import expire_due

    before_state = case_a.state
    _expire(escalation)

    result = expire_due()

    assert result["held"] == 1
    assert result["proceeded"] == 0

    escalation.refresh_from_db()
    case_a.refresh_from_db()

    assert escalation.outcome == EscalationOutcome.STILL_PENDING
    assert escalation.resolved_at is None
    assert case_a.state == before_state
    assert not case_a.takedowns.exists()


def test_expiry_under_default_policy_is_logged(escalation, tenant_a):
    """AC-M3-07 — "both paths are fully logged"."""
    from apps.audit.models import AuditEvent
    from apps.escalation.services import expire_due

    _expire(escalation)
    expire_due()

    row = AuditEvent.objects.filter(
        action="escalation.hold_window_expired"
    ).first()
    assert row is not None
    assert "no automatic action" in row.after
    assert row.detail["policy"] == TimeoutPolicy.HOLD_INDEFINITELY
    # Not recorded as any kind of decision, because nobody decided.
    assert row.decision == ""


def test_expiry_is_recorded_once_not_once_per_sweep(escalation):
    """The sweep runs repeatedly; the audit trail must not fill with ticks."""
    from apps.audit.models import AuditEvent
    from apps.escalation.services import expire_due

    _expire(escalation)
    expire_due()
    expire_due()
    expire_due()

    assert (
        AuditEvent.objects.filter(action="escalation.hold_window_expired").count()
        == 1
    )


def test_a_decision_after_expiry_is_still_accepted(escalation, approver, acting, tenant_a):
    """``hold_indefinitely`` means the case waits however long it takes.

    Refusing a late decision would leave it waiting forever, which is the
    opposite of what the policy is for.
    """
    from apps.escalation.services import decide, expire_due

    _expire(escalation)
    expire_due()

    with acting(approver, tenant_a):
        decision = decide(escalation, outcome=EscalationOutcome.CANCELLED, note="late")

    assert decision.outcome == EscalationOutcome.CANCELLED
    assert decision.was_human
    escalation.refresh_from_db()
    assert escalation.outcome == EscalationOutcome.CANCELLED


# ── Expiry under auto_proceed (AC-M3-07, second half) ─────────────────────


def test_auto_proceed_acts_and_logs_it_as_a_timeout(
    tenant_a, case_a, contacts, playbook, scoring_rules
):
    """FR-ESC-06 — executed, and logged as ``acted_on_timeout``.

    Never as a human approval. The decision row has a null actor, which is
    the honest record of "nobody decided this".
    """
    from apps.audit.models import AuditEvent
    from apps.escalation.models import EscalationDecision
    from apps.escalation.services import expire_due, raise_escalation

    with system_context("test"):
        tenant_a.timeout_policy = TimeoutPolicy.AUTO_PROCEED
        tenant_a.save(update_fields=["timeout_policy"])

        with tenant_context(str(tenant_a.pk)):
            escalation = raise_escalation(case_a).escalation

    assert escalation.timeout_policy_at_creation == TimeoutPolicy.AUTO_PROCEED

    _expire(escalation)
    result = expire_due()

    assert result["proceeded"] == 1
    assert result["held"] == 0

    escalation.refresh_from_db()
    assert escalation.outcome == EscalationOutcome.ACTED_ON_TIMEOUT
    assert escalation.resolved_at is not None

    decision = EscalationDecision.unsafe.get(
        escalation=escalation, outcome=EscalationOutcome.ACTED_ON_TIMEOUT
    )
    assert decision.decided_by_id is None
    assert not decision.was_human

    row = AuditEvent.objects.get(action="escalation.acted_on_timeout")
    assert row.decision == "acted_on_timeout"
    assert row.decision != "human_approved"


def test_auto_proceed_still_stops_at_a_draft(
    tenant_a, case_a, contacts, playbook, mailboxes, scoring_rules
):
    """Even an automatic escalation does not send anything.

    FR-AI-04 and FR-TKD both require a takedown to be approved before it
    leaves the platform. The escalation policy governs how fast we reach the
    approval queue, not whether the queue exists.
    """
    from apps.cases.services import transition
    from apps.escalation.services import expire_due, raise_escalation

    with system_context("test"):
        tenant_a.timeout_policy = TimeoutPolicy.AUTO_PROCEED
        tenant_a.save(update_fields=["timeout_policy"])

        with tenant_context(str(tenant_a.pk)):
            transition(case_a, "triaged", skip_permission_check=True)
            transition(case_a, "investigating", skip_permission_check=True)
            transition(case_a, "confirmed", skip_permission_check=True)
            escalation = raise_escalation(case_a).escalation

    _expire(escalation)
    expire_due()

    with tenant_context(str(tenant_a.pk)):
        case_a.refresh_from_db()
        takedowns = list(case_a.takedowns.all())

    assert takedowns, "auto_proceed should have produced a draft"
    assert all(t.state in {"drafted", "pending_approval"} for t in takedowns)
    assert all(t.submitted_at is None for t in takedowns)
    assert all(t.approved_by_id is None for t in takedowns)


# ── Human decisions (FR-ESC-04) ───────────────────────────────────────────


def test_approver_may_decide(escalation, approver, acting, tenant_a):
    from apps.escalation.services import decide

    with acting(approver, tenant_a):
        decision = decide(escalation, outcome=EscalationOutcome.APPROVED)

    assert decision.outcome == EscalationOutcome.APPROVED
    # As a string: the id comes from the principal, which carries it as one.
    assert str(decision.decided_by_id) == str(approver.pk)
    assert decision.was_human


def test_analyst_may_not_decide(escalation, analyst, acting, tenant_a):
    """§3.3 marks escalation.decide with a hard ❌ for analyst."""
    from apps.common.errors import PermissionDenied
    from apps.escalation.services import decide

    with acting(analyst, tenant_a), pytest.raises(PermissionDenied):
        decide(escalation, outcome=EscalationOutcome.APPROVED)


def test_modified_decision_requires_the_modification(escalation, approver, acting, tenant_a):
    from apps.common.errors import ValidationFailed
    from apps.escalation.services import decide

    with acting(approver, tenant_a), pytest.raises(ValidationFailed):
        decide(escalation, outcome=EscalationOutcome.MODIFIED, modification="")


def test_a_decided_escalation_cannot_be_decided_again(
    escalation, approver, other_approver, acting, tenant_a
):
    from apps.common.errors import Conflict
    from apps.escalation.services import decide

    with acting(approver, tenant_a):
        decide(escalation, outcome=EscalationOutcome.CANCELLED)

    with acting(other_approver, tenant_a), pytest.raises(Conflict):
        decide(escalation, outcome=EscalationOutcome.APPROVED)


# ── Signed decision links (FR-ESC-02) ─────────────────────────────────────


def test_decision_link_is_single_use(escalation, tenant_a):
    from apps.common.errors import Conflict
    from apps.escalation.services import (
        decide,
        issue_decision_link,
        resolve_decision_link,
    )

    with system_context("test"), tenant_context(str(tenant_a.pk)):
        link, token = issue_decision_link(escalation)

        resolved, resolved_link = resolve_decision_link(token)
        assert resolved.pk == escalation.pk

        decide(
            resolved,
            outcome=EscalationOutcome.APPROVED,
            channel="signed_link",
            link=resolved_link,
        )

        # The second use is refused.
        with pytest.raises(Conflict, match="already been used"):
            resolve_decision_link(token)


def test_decision_link_rejects_a_tampered_token(escalation, tenant_a):
    from apps.common.errors import NotFound
    from apps.escalation.services import issue_decision_link, resolve_decision_link

    with system_context("test"), tenant_context(str(tenant_a.pk)):
        _, token = issue_decision_link(escalation)

        body, signature = token.rsplit(".", 1)
        forged = f"{body}.{'0' * len(signature)}"

        with pytest.raises(NotFound):
            resolve_decision_link(forged)


def test_decision_link_rejects_an_unsigned_token(escalation, tenant_a):
    from apps.common.errors import NotFound
    from apps.escalation.services import resolve_decision_link

    with system_context("test"), tenant_context(str(tenant_a.pk)), pytest.raises(NotFound):
        resolve_decision_link("not-even-signed")


def test_decision_link_expires(escalation, tenant_a):
    from apps.common.errors import Conflict
    from apps.escalation.models import DecisionLink
    from apps.escalation.services import issue_decision_link, resolve_decision_link

    with system_context("test"), tenant_context(str(tenant_a.pk)):
        link, token = issue_decision_link(escalation)
        DecisionLink.unsafe.filter(pk=link.pk).update(
            expires_at=timezone.now() - timedelta(minutes=1)
        )

        with pytest.raises(Conflict, match="expired"):
            resolve_decision_link(token)


# ── The secondary ladder (FR-ESC-08) ──────────────────────────────────────


def test_secondary_contacts_are_notified_at_the_fraction(escalation, tenant_a, contacts):
    """An escalation nobody sees is the failure the hold timer exists to
    prevent, so the ladder fires well before the window closes."""
    from apps.escalation.services import notify_secondary_due

    assert escalation.secondary_notified_at is None
    _expire(escalation)

    assert notify_secondary_due() == 1

    escalation.refresh_from_db()
    assert escalation.secondary_notified_at is not None
    assert "secondary@operator.example" in escalation.notified_contacts


def test_secondary_is_notified_once(escalation, tenant_a, contacts):
    from apps.escalation.services import notify_secondary_due

    _expire(escalation)
    assert notify_secondary_due() == 1
    assert notify_secondary_due() == 0


# ── Scope (§5.11) ─────────────────────────────────────────────────────────


def test_qualifies_requires_both_severity_and_exploitation(tenant_a, scoring_rules):
    """A critical case that is merely a registered look-alike is serious and
    is not active identity exploitation.

    Escalating it would train the response contacts to ignore the emails,
    which is the real failure mode here.
    """
    from apps.cases.services import identity_key, open_or_update_case
    from apps.escalation.services import qualifies

    with system_context("test"), tenant_context(str(tenant_a.pk)):
        live_form = open_or_update_case(
            tenant=tenant_a,
            identity=identity_key(asset_type="domain", normalised_identifier="live.com"),
            identifier="live.com",
            severity="critical",
            abuse_type="cloned_login",
            hosting_state="live_login_form",
            source="nrd",
        ).case

        parked = open_or_update_case(
            tenant=tenant_a,
            identity=identity_key(asset_type="domain", normalised_identifier="parked.com"),
            identifier="parked.com",
            severity="critical",
            abuse_type="typosquat",
            hosting_state="parked",
            source="nrd",
        ).case

        low_severity = open_or_update_case(
            tenant=tenant_a,
            identity=identity_key(asset_type="domain", normalised_identifier="low.com"),
            identifier="low.com",
            severity="low",
            abuse_type="cloned_login",
            hosting_state="live_login_form",
            source="nrd",
        ).case

    assert qualifies(live_form)
    assert not qualifies(parked)
    assert not qualifies(low_severity)
