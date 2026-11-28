"""Case identity, deduplication and the state machine.

The two acceptance criteria here are both about *not* creating a second case:

* AC-M1-05 — "a second detection of the same domain in a later scan updates
  the same case rather than creating a duplicate";
* FR-CASE-07 — "a closed case that is detected again live is automatically
  ``reopened`` with a new detection entry, not duplicated".

Both are enforced by a unique constraint on ``(tenant, identity_key)``, so
the tests check the constraint exists as well as the service honouring it: a
service that happened to look up correctly is one bug away from a duplicate,
where a constraint is not.
"""

from __future__ import annotations

import pytest
from django.db import IntegrityError, transaction

from apps.cases.models import Case, CaseComment
from apps.cases.services import (
    TRANSITIONS,
    CaseFilters,
    add_comment,
    case_counts,
    identity_key,
    list_cases,
    mark_false_positive,
    open_or_update_case,
    review_queue,
    severity_mix,
    transition,
)
from apps.common.context import system_context, tenant_context
from apps.common.enums import SEVERITY_ORDER, CaseState
from apps.common.errors import IllegalTransition, ValidationFailed

pytestmark = pytest.mark.django_db


def _detect(tenant, host="look-alike.com", **overrides):
    defaults = {
        "identity": identity_key(asset_type="domain", normalised_identifier=host),
        "identifier": host,
        "severity": "high",
        "abuse_type": "cloned_login",
        "hosting_state": "live_login_form",
        "source": "nrd",
        "score": 70,
    }
    defaults.update(overrides)
    return open_or_update_case(tenant=tenant, **defaults)


# ── Deduplication (AC-M1-05, FR-CASE-01) ──────────────────────────────────


def test_second_detection_updates_the_same_case(tenant_a, scoring_rules):
    """AC-M1-05, verbatim."""
    with system_context("test"), tenant_context(str(tenant_a.pk)):
        first = _detect(tenant_a)
        second = _detect(tenant_a)

        assert first.created
        assert not second.created
        assert first.case.pk == second.case.pk

        second.case.refresh_from_db()
        assert second.case.detections == 2
        assert Case.objects.count() == 1


def test_detection_history_is_recorded(tenant_a, scoring_rules):
    """FR-CASE-04 — the case holds every scan that observed it."""
    with system_context("test"), tenant_context(str(tenant_a.pk)):
        outcome = _detect(tenant_a)
        _detect(tenant_a)
        _detect(tenant_a)

        events = list(outcome.case.events.order_by("occurred_at"))

    actions = [e.action for e in events]
    assert actions.count("Detected again") == 2
    assert "Case opened" in actions


def test_identity_is_unique_per_tenant_at_the_database_level(tenant_a, scoring_rules):
    """The constraint, not the lookup, is what makes a duplicate impossible."""
    with system_context("test"), tenant_context(str(tenant_a.pk)):
        outcome = _detect(tenant_a)

        with pytest.raises(IntegrityError), transaction.atomic():
            Case.objects.create(
                tenant=tenant_a,
                ref="BP-2026-9998",
                identity_key=outcome.case.identity_key,
                identifier="look-alike.com",
                severity="low",
                abuse_type="typosquat",
                hosting_state="parked",
                source="manual",
            )


def test_the_same_identity_in_two_tenants_is_two_cases(
    tenant_a, tenant_b, scoring_rules
):
    """Two clients can both be targeted by the same look-alike."""
    with system_context("test"):
        with tenant_context(str(tenant_a.pk)):
            a = _detect(tenant_a, host="shared-lookalike.com")
        with tenant_context(str(tenant_b.pk)):
            b = _detect(tenant_b, host="shared-lookalike.com")

    assert a.case.pk != b.case.pk
    assert a.case.identity_key == b.case.identity_key


def test_references_are_sequential_per_tenant(tenant_a, scoring_rules):
    with system_context("test"), tenant_context(str(tenant_a.pk)):
        first = _detect(tenant_a, host="one.com").case
        second = _detect(tenant_a, host="two.com").case

    assert first.ref.endswith("0001")
    assert second.ref.endswith("0002")


# ── Reopening (FR-CASE-07) ────────────────────────────────────────────────


def test_closed_case_reopens_on_re_detection(tenant_a, scoring_rules):
    """FR-CASE-07 — reopened with a new detection entry, not duplicated."""
    with system_context("test"), tenant_context(str(tenant_a.pk)):
        case = _detect(tenant_a).case
        transition(case, CaseState.TRIAGED)
        transition(
            case,
            CaseState.CLOSED_NO_ACTION,
            reason="Registered but never used",
        )
        assert case.state == CaseState.CLOSED_NO_ACTION
        assert case.closed_at is not None

        again = _detect(tenant_a)

        assert not again.created
        assert again.reopened
        again.case.refresh_from_db()
        assert again.case.state == CaseState.REOPENED
        assert again.case.reopen_count == 1
        assert again.case.closed_at is None
        assert Case.objects.count() == 1


def test_a_manual_severity_override_survives_the_next_scan(
    tenant_a, scoring_rules, approver, acting
):
    """FR-SCORE-06 — an analyst's judgement is not undone by a re-scan."""
    from apps.scoring.services import override_severity

    with system_context("test"), tenant_context(str(tenant_a.pk)):
        case = _detect(tenant_a, severity="medium").case

    with acting(approver, tenant_a):
        override_severity(
            case,
            severity="critical",
            reason="Confirmed credential harvesting against our own customers",
        )

    with system_context("test"), tenant_context(str(tenant_a.pk)):
        _detect(tenant_a, severity="medium")
        case.refresh_from_db()

    assert case.severity == "critical"
    assert case.severity_overridden_by_id is not None


# ── The state machine (FR-CASE-02, FR-CASE-03) ────────────────────────────


def test_legal_transition_is_recorded(tenant_a, case_a, analyst, acting):
    with acting(analyst, tenant_a):
        transition(case_a, CaseState.TRIAGED, reason="Morning queue")

        # Read inside the context: a reverse related manager is tenant-scoped
        # as well, so an unbound read returns nothing.
        event = case_a.events.order_by("-occurred_at").first()

    assert event.from_state == CaseState.NEW
    assert event.to_state == CaseState.TRIAGED
    assert event.reason == "Morning queue"
    assert event.actor == analyst.name
    assert event.actor_kind == "user"


def test_illegal_transition_is_refused_and_names_the_alternatives(
    tenant_a, case_a, analyst, acting
):
    with acting(analyst, tenant_a), pytest.raises(IllegalTransition) as caught:
        transition(case_a, CaseState.RESOLVED_REMOVED)

    assert "cannot move from new to resolved_removed" in caught.value.message
    assert CaseState.TRIAGED in caught.value.detail["allowed"]


def test_terminal_states_only_leave_by_reopening(tenant_a, case_a, analyst, acting):
    with acting(analyst, tenant_a):
        transition(case_a, CaseState.TRIAGED)
        transition(case_a, CaseState.CLOSED_NO_ACTION, reason="Nothing to do")

        with pytest.raises(IllegalTransition):
            transition(case_a, CaseState.INVESTIGATING)

        transition(case_a, CaseState.REOPENED)
        transition(case_a, CaseState.INVESTIGATING)

    assert case_a.state == CaseState.INVESTIGATING


def test_closing_requires_a_reason(tenant_a, case_a, analyst, acting):
    """A case closed with no explanation is useless to the next person."""
    with acting(analyst, tenant_a):
        transition(case_a, CaseState.TRIAGED)
        with pytest.raises(ValidationFailed, match="reason"):
            transition(case_a, CaseState.CLOSED_NO_ACTION)


def test_permitted_transitions_are_the_table_not_a_guess(
    tenant_a, case_a, analyst, acting
):
    """What the case screen draws its state control from.

    The screen has no copy of ``TRANSITIONS``; it renders whatever this
    returns. So the thing worth pinning is that the two agree — if they ever
    diverge, the console offers a move the service will refuse, and the user
    finds out by being refused.
    """
    from apps.cases.services import TRANSITIONS, permitted_transitions

    with acting(analyst, tenant_a):
        options = permitted_transitions(case_a)

    assert {option["state"] for option in options} == TRANSITIONS[CaseState.NEW]
    # Ordered, because an unordered set would reshuffle the buttons between
    # two renders of the same screen.
    assert [option["state"] for option in options] == sorted(
        option["state"] for option in options
    )


def test_permitted_transitions_carry_what_a_control_needs(
    tenant_a, case_a, analyst, acting
):
    """A reason the form must demand, and a capability it must check."""
    from apps.cases.services import permitted_transitions

    with acting(analyst, tenant_a):
        options = {o["state"]: o for o in permitted_transitions(case_a)}

    # Closing demands an explanation, and is guarded by more than case.work.
    assert options[CaseState.CLOSED_FALSE_POSITIVE]["reasonRequired"] is True
    assert options[CaseState.CLOSED_FALSE_POSITIVE]["capability"] == (
        "case.false_positive"
    )

    # Ordinary forward progress asks for neither.
    assert options[CaseState.TRIAGED]["reasonRequired"] is False
    assert options[CaseState.TRIAGED]["capability"] == "case.work"


def test_a_terminal_case_offers_only_reopening(tenant_a, case_a, analyst, acting):
    """FR-CASE-07 — the one way out of a closed case."""
    from apps.cases.services import permitted_transitions

    with acting(analyst, tenant_a):
        transition(case_a, CaseState.TRIAGED)
        transition(case_a, CaseState.CLOSED_NO_ACTION, reason="Nothing to do")

        assert [o["state"] for o in permitted_transitions(case_a)] == [
            CaseState.REOPENED
        ]


def test_case_detail_carries_the_state_options(tenant_a, case_a, analyst, acting):
    from apps.cases.serializers import case_detail_out

    with acting(analyst, tenant_a):
        detail = case_detail_out(case_a)

    assert [o["state"] for o in detail["stateOptions"]] == sorted(
        TRANSITIONS[CaseState.NEW]
    )


def test_the_portal_is_offered_no_state_options(
    tenant_a, case_a, client_admin_a, acting
):
    """A client confirms remediation and comments; they do not run the
    workflow (FR-POR-07, FR-POR-08)."""
    from apps.cases.serializers import portal_case_detail_out

    with acting(client_admin_a, tenant_a):
        assert portal_case_detail_out(case_a)["stateOptions"] == []


def test_case_events_are_append_only(tenant_a, case_a, analyst, acting):
    """FR-CASE-03 — transitions are append-only."""
    with acting(analyst, tenant_a):
        transition(case_a, CaseState.TRIAGED)
        event = case_a.events.first()

        # Asserted inside the bound context: CaseEvent is both tenant-scoped
        # and append-only, and the scoping guard runs first — so an unbound
        # attempt would be refused for the wrong reason and prove nothing
        # about append-only.
        event.reason = "rewritten"
        with pytest.raises(PermissionError, match="append-only"):
            event.save()
        with pytest.raises(PermissionError, match="append-only"):
            event.delete()


def test_false_positive_creates_a_suppression(tenant_a, case_a, analyst, acting):
    """FR-AST-04 — a false positive that is not suppressed comes straight back."""
    from apps.assets.models import Suppression

    with acting(analyst, tenant_a):
        mark_false_positive(
            case_a,
            reason="Legitimate reseller page",
            reason_ar="صفحة وكيل معتمد",
            suppress_days=90,
        )

    with tenant_context(str(tenant_a.pk)):
        suppression = Suppression.objects.get(identity_key=case_a.identity_key)

    assert case_a.state == CaseState.CLOSED_FALSE_POSITIVE
    assert suppression.active
    assert suppression.case_ref == case_a.ref
    assert suppression.re_raise_on_change


def test_suppression_silences_a_re_detection(tenant_a, scoring_rules, analyst, acting):
    from apps.assets.services import check_suppressed

    with system_context("test"), tenant_context(str(tenant_a.pk)):
        case = _detect(tenant_a).case

    with acting(analyst, tenant_a):
        mark_false_positive(case, reason="Not abuse")

    with tenant_context(str(tenant_a.pk)):
        verdict = check_suppressed(str(tenant_a.pk), case.identity_key)

    assert verdict.suppressed


def test_suppression_lifts_when_the_subject_materially_changes(
    tenant_a, scoring_rules, analyst, acting
):
    """FR-AST-04 — re-raised only if materially changed.

    A parked domain that later serves a login form is exactly the case this
    exists for: the suppression lifts itself rather than keeping the finding
    quiet for the full 180 days.
    """
    from apps.assets.services import check_suppressed, suppress, suppression_fingerprint

    parked = suppression_fingerprint(
        hosting_state="parked", has_login_form=False, ip="203.0.113.1", cert_issuer=""
    )
    live = suppression_fingerprint(
        hosting_state="live_login_form",
        has_login_form=True,
        ip="203.0.113.1",
        cert_issuer="Let's Encrypt",
    )

    with system_context("test"), tenant_context(str(tenant_a.pk)):
        suppress(
            tenant_a,
            identity_key="domain:changed.com",
            value="changed.com",
            reason="Parked, nothing served",
            fingerprint=parked,
        )

        # Same facts: still silenced.
        assert check_suppressed(
            str(tenant_a.pk), "domain:changed.com", fingerprint=parked
        ).suppressed

        # Materially changed: raised again, and the suppression is lifted so
        # the audit trail shows why it came back.
        verdict = check_suppressed(
            str(tenant_a.pk), "domain:changed.com", fingerprint=live
        )
        assert not verdict.suppressed
        assert "materially changed" in verdict.reason
        assert verdict.entry.lifted_at is not None


# ── Comments (FR-CASE-05, FR-POR-07) ──────────────────────────────────────


def test_internal_comments_are_hidden_from_the_portal(
    tenant_a, case_a, analyst, client_admin_a, acting
):
    from apps.cases.serializers import portal_case_detail_out

    with acting(analyst, tenant_a):
        add_comment(case_a, body="Internal: registrant looks like a known actor")
        add_comment(
            case_a,
            body="We have submitted a takedown request",
            visibility=CaseComment.Visibility.CLIENT_VISIBLE,
        )

    with acting(client_admin_a):
        detail = portal_case_detail_out(case_a)

    bodies = [c["body"] for c in detail["comments"]]
    assert "We have submitted a takedown request" in bodies
    assert all("Internal:" not in body for body in bodies)


def test_a_client_comment_is_always_client_visible(tenant_a, case_a, client_admin_a, acting):
    """An "internal" note written by a client would be invisible to them and
    misfiled for everyone else."""
    with acting(client_admin_a):
        comment = add_comment(case_a, body="We have taken this to our legal team",
                              visibility="internal")

    assert comment.visibility == CaseComment.Visibility.CLIENT_VISIBLE


def test_portal_detail_strips_agent_internals(tenant_a, case_a, client_admin_a, acting):
    """FR-POR-07 — a client has no use for prompt templates or token counts,
    and the raw output may quote collected content."""
    from apps.cases.serializers import portal_case_detail_out

    with acting(client_admin_a):
        detail = portal_case_detail_out(case_a)

    assert detail["agentRuns"] == []
    assert all(item["payload"] is None for item in detail["evidence"])


# ── Filters and aggregates ────────────────────────────────────────────────


def test_severity_sort_is_by_rank_not_alphabetical(tenant_a, scoring_rules):
    """The database sorts the stored string alphabetically, which puts
    "critical" after "high". The annotation is what fixes that."""
    with system_context("test"), tenant_context(str(tenant_a.pk)):
        for host, severity in (
            ("low.com", "low"),
            ("crit.com", "critical"),
            ("med.com", "medium"),
            ("high.com", "high"),
        ):
            _detect(tenant_a, host=host, severity=severity)

        ordered = [c.severity for c in list_cases(CaseFilters(tenant_id=str(tenant_a.pk)))]

    assert ordered == ["critical", "high", "medium", "low"]


def test_free_text_search_covers_the_declared_fields(tenant_a, scoring_rules):
    """``lib/data.ts`` searches identifier, reference, abuse type and punycode,
    and calls that the contract the API must satisfy."""
    with system_context("test"), tenant_context(str(tenant_a.pk)):
        case = _detect(tenant_a, host="searchable-target.com").case

        by_identifier = list_cases(CaseFilters(tenant_id=str(tenant_a.pk), q="searchable"))
        by_ref = list_cases(CaseFilters(tenant_id=str(tenant_a.pk), q=case.ref))
        by_abuse = list_cases(CaseFilters(tenant_id=str(tenant_a.pk), q="cloned_login"))

    assert case in by_identifier
    assert case in by_ref
    assert case in by_abuse


def test_severity_mix_includes_zero_counts(tenant_a, scoring_rules):
    """A distribution chart with a missing bar reads as missing data, not as
    an absence."""
    with system_context("test"), tenant_context(str(tenant_a.pk)):
        _detect(tenant_a, severity="critical")
        mix = severity_mix(str(tenant_a.pk))

    assert [row["severity"] for row in mix] == SEVERITY_ORDER
    assert len(mix) == 5
    assert next(r["count"] for r in mix if r["severity"] == "critical") == 1
    assert next(r["count"] for r in mix if r["severity"] == "low") == 0


def test_case_counts_agree_with_each_other(tenant_a, scoring_rules, analyst, acting):
    with system_context("test"), tenant_context(str(tenant_a.pk)):
        _detect(tenant_a, host="open.com")
        closing = _detect(tenant_a, host="fp.com").case

    with acting(analyst, tenant_a):
        mark_false_positive(closing, reason="Not abuse")

    with system_context("test"), tenant_context(str(tenant_a.pk)):
        counts = case_counts(str(tenant_a.pk))

    assert counts["total"] == 2
    assert counts["open"] == 1
    assert counts["falsePositives"] == 1
    assert counts["open"] + counts["falsePositives"] <= counts["total"]


def test_review_queue_surfaces_stale_cases(tenant_a, scoring_rules, mailboxes):
    """FR-CASE-10 — the bucket nobody filled.

    "Stale" is the category that otherwise goes unnoticed: cases nobody has
    touched, which is exactly why the queue includes them.
    """
    from datetime import timedelta

    from django.utils import timezone

    with system_context("test"), tenant_context(str(tenant_a.pk)):
        case = _detect(tenant_a, host="forgotten.com").case
        Case.objects.filter(pk=case.pk).update(
            last_seen=timezone.now() - timedelta(days=30)
        )

        queue = review_queue(str(tenant_a.pk))

    assert any(c.pk == case.pk for c in queue["stale"])
    assert queue["total"] >= 1


def test_bulk_action_reports_partial_success(tenant_a, scoring_rules, analyst, acting):
    """FR-CASE-08 — closing nine of ten is the useful outcome, and the
    refusals come back named."""
    from apps.cases.services import bulk_action

    with system_context("test"), tenant_context(str(tenant_a.pk)):
        closable = _detect(tenant_a, host="closable.com").case

        # A submitted case cannot be closed as no-action: the request is with
        # a provider, so the state machine forbids it.
        submitted = _detect(tenant_a, host="submitted.com").case
        for state in (
            CaseState.TRIAGED,
            CaseState.INVESTIGATING,
            CaseState.CONFIRMED,
            CaseState.TAKEDOWN_DRAFTED,
            CaseState.PENDING_APPROVAL,
            CaseState.SUBMITTED,
        ):
            transition(submitted, state, skip_permission_check=True)

    with acting(analyst, tenant_a):
        result = bulk_action(
            [str(closable.pk), str(submitted.pk)],
            action="close_no_action",
            reason="Bulk cleanup",
        )

    assert str(closable.pk) in result["applied"]
    assert any(r["id"] == str(submitted.pk) for r in result["refused"])
    assert result["total"] == 2


def test_campaign_links_are_recorded_both_ways(tenant_a, scoring_rules):
    """FR-CASE-06 — either case screen can show the link without a union."""
    from apps.cases.services import link_cases, relations_for

    with system_context("test"), tenant_context(str(tenant_a.pk)):
        one = _detect(tenant_a, host="one-of-two.com").case
        two = _detect(tenant_a, host="two-of-two.com").case

        link_cases(
            one, two, attribute="nameserver", shared_value="ns1.example", confidence=0.8
        )

        assert [r.related_case_id for r in relations_for(str(one.pk))] == [two.pk]
        assert [r.related_case_id for r in relations_for(str(two.pk))] == [one.pk]


def test_cases_from_different_tenants_cannot_be_linked(
    tenant_a, tenant_b, case_a, case_b
):
    """A relation readable from either side would show one client a reference
    belonging to another."""
    from apps.cases.services import link_cases

    with system_context("test"), pytest.raises(ValidationFailed):
        link_cases(case_a, case_b, attribute="ip")
