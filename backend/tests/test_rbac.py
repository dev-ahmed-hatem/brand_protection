"""The role permission matrix, and separation of duties.

Two acceptance criteria live here:

* AC-M3-02 — "The draft is submitted only after an Approver accepts it. An
  ``analyst`` attempting to submit is refused server-side."
* AC-M3-03 — "Four-eyes enforcement demonstrated: the drafting user cannot
  approve their own draft."

Both are tested against the service layer rather than through HTTP, because
that is where the refusal has to live: a check that only existed in the
router would be absent from a management command, a bulk action and a Celery
task.
"""

from __future__ import annotations

import pytest

from apps.accounts.permissions import MATRIX, capabilities_for, has, require
from apps.common.context import system_context, tenant_context
from apps.common.enums import Role
from apps.common.errors import PermissionDenied, SeparationOfDutiesViolation

pytestmark = pytest.mark.django_db


# ── The matrix ────────────────────────────────────────────────────────────


def test_analyst_may_draft_but_not_approve(analyst, acting):
    """The ❌ cells in §3.3, which are the whole point of the approver role."""
    with acting(analyst):
        assert has("takedown.draft")
        assert not has("takedown.approve")
        assert not has("takedown.submit")
        assert not has("escalation.decide")


def test_approver_may_approve(approver, acting):
    with acting(approver):
        assert has("takedown.approve")
        assert has("takedown.submit")
        assert has("escalation.decide")


def test_operator_admin_configures_but_does_not_work_cases(operator_admin, acting):
    """§3.2 — operator_admin owns configuration, not the case queue."""
    with acting(operator_admin):
        assert has("tenant.manage")
        assert has("quota.override")
        assert has("report_template.edit")
        assert not has("case.work")
        assert not has("takedown.approve")
        # And cannot change platform-wide system config.
        assert not has("platform.configure")


def test_only_super_admin_configures_the_platform(super_admin, operator_admin, acting):
    with acting(super_admin):
        assert has("platform.configure")
        assert has("tenant_key.destroy")
    with acting(operator_admin):
        assert not has("platform.configure")
        assert not has("tenant_key.destroy")


def test_client_viewer_is_read_only(client_viewer_a, acting):
    with acting(client_viewer_a):
        assert has("findings.view_own_tenant")
        assert has("report.download")
        assert not has("remediation.confirm")
        assert not has("findings.export")
        assert not has("case.work")
        assert not has("users.manage")
        assert not has("asset.classify_own")


def test_client_admin_may_confirm_and_export(client_admin_a, acting):
    """§3.3 gives client_admin remediation confirmation and export; the
    viewer gets neither."""
    with acting(client_admin_a):
        assert has("remediation.confirm")
        assert has("findings.export")
        assert has("users.manage")
        assert not has("takedown.draft")


def test_a_client_classifies_its_own_assets_but_configures_none(client_admin_a, acting):
    """The two asset capabilities are not the same right.

    ``asset.configure`` is the operator's — what we monitor and how often.
    ``asset.classify_own`` is FR-EASM-03/FR-POR-06: a client saying whether a
    host *we* discovered is theirs. Collapsing them would either refuse the
    portal control the specification asks for, or hand a client the cadence
    and quota controls with it.
    """
    with acting(client_admin_a):
        assert has("asset.classify_own")
        assert not has("asset.configure")


def test_an_operator_admin_holds_both_asset_capabilities(operator_admin, acting):
    """An operator classifying on a client's behalf during onboarding is
    ordinary; the narrower capability must not lock them out of it."""
    with acting(operator_admin):
        assert has("asset.configure")
        assert has("asset.classify_own")


def test_client_roles_never_see_other_tenants(client_admin_a, acting):
    with acting(client_admin_a):
        assert not has("findings.view_all_tenants")


def test_agents_hold_nothing(tenant_a):
    """FR-AI — agents are reasoning-only.

    An agent that could authorise an action would be a design error, so the
    matrix returns False for every capability rather than for a chosen few.
    """
    from apps.common.context import agent_context

    with agent_context(str(tenant_a.pk), "triage_agent"):
        for capability in MATRIX:
            assert not has(capability), f"agent unexpectedly holds {capability}"


def test_system_principal_holds_everything():
    """Scheduled work is internal code, not a person, and never reaches here
    from a request."""
    with system_context("test"):
        for capability in MATRIX:
            assert has(capability)


def test_unknown_capability_is_a_programming_error(analyst, acting):
    with acting(analyst), pytest.raises(KeyError):
        has("capability.that.does.not.exist")


def test_require_raises_for_unauthenticated():
    from apps.common.errors import AuthenticationRequired

    with pytest.raises(AuthenticationRequired):
        require("case.work")


def test_capabilities_for_is_a_subset_of_the_matrix(analyst, acting):
    with acting(analyst):
        held = set(capabilities_for())
    assert held <= set(MATRIX)
    assert "takedown.approve" not in held


@pytest.mark.parametrize(
    "capability",
    ["takedown.approve", "takedown.submit", "escalation.decide"],
)
def test_approval_capabilities_exclude_analyst(capability):
    """The three cells the specification marks with a hard ❌."""
    assert Role.ANALYST not in MATRIX[capability]
    assert Role.APPROVER in MATRIX[capability]
    assert Role.SUPER_ADMIN in MATRIX[capability]


# ── Four-eyes (FR-RBAC-01, AC-M3-03) ─────────────────────────────────────


@pytest.fixture
def confirmed_case(case_a, analyst, acting, tenant_a):
    from apps.cases.services import transition

    with acting(analyst, tenant_a):
        transition(case_a, "triaged")
        transition(case_a, "investigating")
        transition(case_a, "confirmed")
    case_a.refresh_from_db()
    return case_a


def test_drafter_cannot_approve_own_draft(
    confirmed_case, analyst, approver, acting, tenant_a, playbook, mailboxes
):
    """AC-M3-03, in the shape it actually occurs.

    The approver here is the same person who drafted, which is the case the
    rule exists for. The refusal is raised by the service, so it holds for
    any caller.
    """
    # A user who holds both capabilities: a super_admin can draft and approve,
    # which is exactly why the four-eyes check is about identity rather than
    # about role.
    from apps.accounts.models import User, UserStatus
    from apps.takedown.services import approve, draft, request_approval

    both = User.objects.create_user(
        email="both@operator.example",
        password="x",
        name="Dual Role",
        role=Role.SUPER_ADMIN,
        scope="operator",
        status=UserStatus.ACTIVE,
    )

    with acting(both, tenant_a):
        takedown = draft(confirmed_case, use_agent=False, subject="s", body="b").takedown
        request_approval(takedown)

        with pytest.raises(SeparationOfDutiesViolation):
            approve(takedown)


def test_second_approver_may_approve(
    confirmed_case, analyst, approver, acting, tenant_a, playbook, mailboxes
):
    from apps.takedown.services import approve, draft, request_approval

    with acting(analyst, tenant_a):
        takedown = draft(confirmed_case, use_agent=False, subject="s", body="b").takedown
        request_approval(takedown)

    with acting(approver, tenant_a):
        approved = approve(takedown)

    assert approved.state == "approved"
    # Compared as strings: the id is set from the principal, which carries it
    # as a string, so the in-memory attribute is not yet a UUID.
    assert str(approved.approved_by_id) == str(approver.pk)
    assert str(approved.drafted_by_id) == str(analyst.pk)


def test_analyst_cannot_approve(
    confirmed_case, analyst, other_analyst, acting, tenant_a, playbook, mailboxes
):
    """AC-M3-02 — refused on role, before four-eyes is even considered."""
    from apps.takedown.services import approve, draft, request_approval

    with acting(analyst, tenant_a):
        takedown = draft(confirmed_case, use_agent=False, subject="s", body="b").takedown
        request_approval(takedown)

    with acting(other_analyst, tenant_a), pytest.raises(PermissionDenied) as caught:
        approve(takedown)

    # Specifically a role refusal, not a four-eyes one: the second analyst is
    # a different person, so only the role can be the reason.
    assert not isinstance(caught.value, SeparationOfDutiesViolation)


def test_analyst_cannot_submit(
    confirmed_case, analyst, approver, acting, tenant_a, playbook, mailboxes
):
    """AC-M3-02, the submission half."""
    from apps.takedown.services import approve, draft, request_approval, submit

    with acting(analyst, tenant_a):
        takedown = draft(confirmed_case, use_agent=False, subject="s", body="b").takedown
        request_approval(takedown)

    with acting(approver, tenant_a):
        approve(takedown)

    with acting(analyst, tenant_a), pytest.raises(PermissionDenied):
        submit(takedown)


def test_editor_cannot_approve_either(
    confirmed_case, analyst, approver, other_approver, acting, tenant_a, playbook, mailboxes
):
    """The subtler route past four-eyes, closed.

    An approver who rewrites a colleague's draft into their own words has
    technically not drafted it. ``last_edited_by`` is what stops them
    approving it.
    """
    from apps.takedown.services import approve, draft, edit_draft, request_approval

    with acting(analyst, tenant_a):
        takedown = draft(confirmed_case, use_agent=False, subject="s", body="b").takedown

    with acting(approver, tenant_a):
        edit_draft(takedown, body="Rewritten by the approver")
        request_approval(takedown)

        with pytest.raises(SeparationOfDutiesViolation):
            approve(takedown)

    # A third person is still able to approve it.
    with acting(other_approver, tenant_a):
        assert approve(takedown).state == "approved"


def test_four_eyes_can_be_disabled_per_tenant(
    confirmed_case, acting, tenant_a, playbook, mailboxes, super_admin
):
    """FR-RBAC-01 — configurable per tenant, default on.

    Disabling it is an audited configuration change, and with it off the
    same person may approve their own draft. The test exists to prove the
    flag is actually consulted rather than being decorative.
    """
    from apps.takedown.services import approve, draft, request_approval

    with system_context("test"):
        tenant_a.four_eyes_required = False
        tenant_a.save(update_fields=["four_eyes_required"])

    with acting(super_admin, tenant_a):
        takedown = draft(confirmed_case, use_agent=False, subject="s", body="b").takedown
        request_approval(takedown)
        assert approve(takedown).state == "approved"


def test_submission_blocked_without_brand_seed(
    basic_tenant, acting, analyst, approver, playbook, mailboxes, scoring_rules
):
    """FR-TEN-06 — no valid authorisation, no submission.

    ``basic_tenant`` is created without a brand authorisation, which is the
    same situation Saafi Capital is in in the demo data.
    """
    from apps.cases.services import identity_key, open_or_update_case, transition
    from apps.common.errors import Conflict
    from apps.takedown.services import approve, draft, request_approval, submit
    from apps.tenancy.models import BrandAuthorisation

    BrandAuthorisation.objects.filter(tenant=basic_tenant).delete()

    with system_context("test"), tenant_context(str(basic_tenant.pk)):
        case = open_or_update_case(
            tenant=basic_tenant,
            identity=identity_key(asset_type="domain", normalised_identifier="g-login.com"),
            identifier="g-login.com",
            severity="high",
            abuse_type="cloned_login",
            hosting_state="live_login_form",
            source="nrd",
        ).case

    with acting(analyst, basic_tenant):
        transition(case, "triaged")
        transition(case, "investigating")
        transition(case, "confirmed")
        takedown = draft(case, use_agent=False, subject="s", body="b").takedown
        request_approval(takedown)

    with acting(approver, basic_tenant):
        approve(takedown)
        with pytest.raises(Conflict, match="brand-seed"):
            submit(takedown)

    # The takedown stays approved and visible rather than being discarded.
    takedown.refresh_from_db()
    assert takedown.state == "approved"
