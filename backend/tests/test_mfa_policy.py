"""The second-factor policy: a floor somebody else sets, plus the user's choice.

The rule this file pins down is the split between two questions that used to
be one:

* ``policy_requires_mfa`` — is this account COMPELLED to hold a second
  factor? Operators always are (NFR-SEC-04). Tenant users are when the
  deployment says so, or when their own client has raised its floor.
* ``mfa_required_for`` — does THIS sign-in have to clear one? The floor, or
  the user's own standing choice, because enrolling a factor is the choice.

Conflating them is what made the control all-or-nothing by deploy-time
settings: ``MFA_TENANT_REQUIRED`` defaults to False, so a portal user had no
way to turn a second factor on for themselves. The tests below are mostly
about the four corners of that grid, plus the two refusals that keep the
floor a floor.
"""

from __future__ import annotations

import pyotp
import pytest
from django.test import Client

from apps.accounts import services
from apps.common.errors import Conflict, ValidationFailed

PASSWORD = "TestPassword!2026"


# ── Helpers ───────────────────────────────────────────────────────────────


def enrol(user) -> str:
    """Give a user a confirmed TOTP device. Returns the secret."""
    client = Client()
    enrolment = services.begin_totp_enrolment(user)
    services.confirm_totp_enrolment(
        client.request().wsgi_request,
        user,
        device_id=enrolment.device_id,
        code=pyotp.TOTP(enrolment.secret).now(),
    )
    user.refresh_from_db()
    return enrolment.secret


def sign_in(client: Client, email: str) -> dict:
    return client.post(
        "/api/v1/auth/sign-in",
        data={"email": email, "password": PASSWORD},
        content_type="application/json",
    ).json()


# ── The floor ─────────────────────────────────────────────────────────────


@pytest.mark.django_db
def test_operator_is_always_compelled(analyst):
    assert services.policy_requires_mfa(analyst) is True
    assert services.mfa_enforced_by(analyst) == "role"


@pytest.mark.django_db
def test_tenant_user_is_not_compelled_by_default(client_admin_a, settings):
    """The gap this work closes: nothing compelled them, and nothing let them
    choose either."""
    settings.MFA_TENANT_REQUIRED = False

    assert services.policy_requires_mfa(client_admin_a) is False
    assert services.mfa_enforced_by(client_admin_a) is None


@pytest.mark.django_db
def test_deployment_floor_compels_every_tenant_user(client_admin_a, settings):
    settings.MFA_TENANT_REQUIRED = True

    assert services.policy_requires_mfa(client_admin_a) is True
    assert services.mfa_enforced_by(client_admin_a) == "deployment"


@pytest.mark.django_db
def test_tenant_floor_compels_only_its_own_tenant(
    client_admin_a, client_admin_b, tenant_a, settings
):
    settings.MFA_TENANT_REQUIRED = False
    tenant_a.mfa_required = True
    tenant_a.save(update_fields=["mfa_required"])
    client_admin_a.refresh_from_db()

    assert services.policy_requires_mfa(client_admin_a) is True
    assert services.mfa_enforced_by(client_admin_a) == "tenant"
    assert services.policy_requires_mfa(client_admin_b) is False


# ── The choice ────────────────────────────────────────────────────────────


@pytest.mark.django_db
def test_enrolling_is_the_opt_in(client_admin_a, settings):
    """Nobody compels them, so the factor is theirs to add — and once added,
    it is challenged for."""
    settings.MFA_TENANT_REQUIRED = False

    assert services.mfa_required_for(client_admin_a) is False
    enrol(client_admin_a)
    assert services.mfa_required_for(client_admin_a) is True
    # Still not COMPELLED: they may change their mind.
    assert services.policy_requires_mfa(client_admin_a) is False


@pytest.mark.django_db
def test_opted_in_user_is_challenged_at_sign_in(client_admin_a, settings):
    settings.MFA_TENANT_REQUIRED = False
    client = Client()

    assert sign_in(client, client_admin_a.email)["status"] == "authenticated"

    enrol(client_admin_a)

    body = sign_in(Client(), client_admin_a.email)
    assert body["status"] == "mfa_required"
    assert body["next"] == "/login/mfa"


@pytest.mark.django_db
def test_compelled_user_without_a_factor_is_sent_to_enrol(client_admin_a, settings):
    settings.MFA_TENANT_REQUIRED = True

    body = sign_in(Client(), client_admin_a.email)
    assert body["status"] == "mfa_enrolment_required"
    assert body["next"] == "/login/mfa/enroll"


# ── Turning it off ────────────────────────────────────────────────────────


@pytest.mark.django_db
def test_disable_removes_the_factor_and_the_recovery_codes(client_admin_a, settings):
    settings.MFA_TENANT_REQUIRED = False
    enrol(client_admin_a)
    assert client_admin_a.recovery_codes.count() > 0

    services.disable_mfa(
        Client().request().wsgi_request, client_admin_a, password=PASSWORD
    )
    client_admin_a.refresh_from_db()

    assert client_admin_a.mfa_enrolled is False
    assert client_admin_a.mfa_devices.count() == 0
    # A disabled factor that leaves a usable code behind is not disabled.
    assert client_admin_a.recovery_codes.count() == 0
    assert services.mfa_required_for(client_admin_a) is False


@pytest.mark.django_db
def test_disable_needs_the_current_password(client_admin_a, settings):
    settings.MFA_TENANT_REQUIRED = False
    enrol(client_admin_a)

    # ValidationFailed, not AuthenticationRequired: the session is still
    # good, it is the re-authentication that failed, and a 401 would read as
    # "your session expired" to every client that checks the status code.
    with pytest.raises(ValidationFailed):
        services.disable_mfa(
            Client().request().wsgi_request, client_admin_a, password="not-it"
        )

    client_admin_a.refresh_from_db()
    assert client_admin_a.mfa_enrolled is True


@pytest.mark.django_db
def test_an_operator_cannot_disable_their_own_factor(approver):
    """NFR-SEC-04 is a requirement, not a default. A control a user can switch
    off is a recommendation."""
    enrol(approver)

    with pytest.raises(ValidationFailed):
        services.disable_mfa(
            Client().request().wsgi_request, approver, password=PASSWORD
        )

    approver.refresh_from_db()
    assert approver.mfa_enrolled is True


@pytest.mark.django_db
def test_a_tenant_floor_takes_the_choice_away(client_admin_a, tenant_a, settings):
    settings.MFA_TENANT_REQUIRED = False
    enrol(client_admin_a)

    tenant_a.mfa_required = True
    tenant_a.save(update_fields=["mfa_required"])
    client_admin_a.refresh_from_db()

    with pytest.raises(ValidationFailed):
        services.disable_mfa(
            Client().request().wsgi_request, client_admin_a, password=PASSWORD
        )


@pytest.mark.django_db
def test_disabling_twice_is_a_conflict(client_admin_a, settings):
    settings.MFA_TENANT_REQUIRED = False

    with pytest.raises(Conflict):
        services.disable_mfa(
            Client().request().wsgi_request, client_admin_a, password=PASSWORD
        )


@pytest.mark.django_db
def test_lowering_the_floor_disables_nobody(client_admin_a, tenant_a, settings):
    """A client that stops compelling a factor has not turned anyone's off —
    it has returned the choice to them."""
    settings.MFA_TENANT_REQUIRED = False
    tenant_a.mfa_required = True
    tenant_a.save(update_fields=["mfa_required"])
    enrol(client_admin_a)

    tenant_a.mfa_required = False
    tenant_a.save(update_fields=["mfa_required"])
    client_admin_a.refresh_from_db()

    assert client_admin_a.mfa_enrolled is True
    assert services.mfa_required_for(client_admin_a) is True
    assert services.policy_requires_mfa(client_admin_a) is False


# ── Over the wire ─────────────────────────────────────────────────────────


def signed_in(user) -> Client:
    client = Client()
    body = sign_in(client, user.email)
    if body["status"] == "mfa_required":
        device = user.mfa_devices.filter(confirmed_at__isnull=False).first()
        from apps.common import crypto

        secret = crypto.decrypt_with_master(device.secret_encrypted)
        client.post(
            "/api/v1/auth/mfa/verify",
            data={"code": pyotp.TOTP(secret).now()},
            content_type="application/json",
        )
    return client


@pytest.mark.django_db
def test_me_reports_the_policy_that_applies_to_this_account(client_admin_a, settings):
    settings.MFA_TENANT_REQUIRED = False
    enrol(client_admin_a)

    mfa = signed_in(client_admin_a).get("/api/v1/me").json()["mfa"]

    assert mfa == {
        "available": True,
        "enrolled": True,
        "required": False,
        "enforcedBy": None,
        "canDisable": True,
    }


@pytest.mark.django_db
def test_me_names_the_rule_that_locks_the_control(client_admin_a, tenant_a, settings):
    """A row that says "on, and your organisation requires it" is a different
    message from one that will not say why it is greyed out."""
    settings.MFA_TENANT_REQUIRED = False
    tenant_a.mfa_required = True
    tenant_a.save(update_fields=["mfa_required"])
    enrol(client_admin_a)

    mfa = signed_in(client_admin_a).get("/api/v1/me").json()["mfa"]

    assert mfa["enforcedBy"] == "tenant"
    assert mfa["canDisable"] is False


@pytest.mark.django_db
def test_disable_endpoint_refuses_a_compelled_account(approver):
    enrol(approver)
    client = signed_in(approver)

    response = client.post(
        "/api/v1/me/mfa/disable",
        data={"password": PASSWORD},
        content_type="application/json",
    )

    assert response.status_code == 422
    approver.refresh_from_db()
    assert approver.mfa_enrolled is True


@pytest.mark.django_db
def test_last_device_is_removable_when_nothing_compels_it(client_admin_a, settings):
    """The counterpart refusal: asking the challenge question here instead of
    the floor question would make the last device unremovable for everybody
    who ever added one."""
    settings.MFA_TENANT_REQUIRED = False
    enrol(client_admin_a)
    client = signed_in(client_admin_a)

    device = client_admin_a.mfa_devices.first()
    response = client.delete(f"/api/v1/me/mfa-devices/{device.pk}")

    assert response.status_code == 200
    client_admin_a.refresh_from_db()
    assert client_admin_a.mfa_enrolled is False


@pytest.mark.django_db
def test_last_device_is_not_removable_when_policy_compels_it(approver):
    enrol(approver)
    client = signed_in(approver)

    device = approver.mfa_devices.first()
    response = client.delete(f"/api/v1/me/mfa-devices/{device.pk}")

    assert response.status_code == 422
    approver.refresh_from_db()
    assert approver.mfa_enrolled is True


# ── Who may raise a client's floor ────────────────────────────────────────


@pytest.mark.django_db
def test_client_admin_raises_their_own_floor(client_admin_a, tenant_a, settings):
    settings.MFA_TENANT_REQUIRED = False
    client = signed_in(client_admin_a)

    response = client.post(
        f"/api/v1/tenants/{tenant_a.pk}/mfa-policy",
        data={"required": True},
        content_type="application/json",
    )

    assert response.status_code == 200
    tenant_a.refresh_from_db()
    assert tenant_a.mfa_required is True


@pytest.mark.django_db
def test_client_viewer_may_not(client_viewer_a, tenant_a, settings):
    """Same authority as inviting and suspending colleagues — which a viewer
    does not hold."""
    settings.MFA_TENANT_REQUIRED = False
    client = signed_in(client_viewer_a)

    response = client.post(
        f"/api/v1/tenants/{tenant_a.pk}/mfa-policy",
        data={"required": True},
        content_type="application/json",
    )

    assert response.status_code == 403
    tenant_a.refresh_from_db()
    assert tenant_a.mfa_required is False


@pytest.mark.django_db
def test_a_client_admin_cannot_reach_another_tenant(
    client_admin_b, tenant_a, settings
):
    settings.MFA_TENANT_REQUIRED = False
    client = signed_in(client_admin_b)

    response = client.post(
        f"/api/v1/tenants/{tenant_a.pk}/mfa-policy",
        data={"required": True},
        content_type="application/json",
    )

    assert response.status_code == 404
    tenant_a.refresh_from_db()
    assert tenant_a.mfa_required is False


# ── Keeping a factor usable ───────────────────────────────────────────────


@pytest.mark.django_db
def test_recovery_codes_can_be_reissued(analyst):
    """Codes get spent, and an operator cannot stand the control down to
    replace them.

    Eight codes, each good once. Without a way to issue more, an operator
    who has used most of them has to disable MFA and enrol again — and
    NFR-SEC-04 says they may not disable it at all, so the honest reading is
    that they had no route. This is that route.
    """
    enrol(analyst)
    client = Client()
    first = set(services.reissue_recovery_codes(client.request().wsgi_request, analyst))

    assert len(first) == 8
    assert analyst.recovery_codes.filter(used_at__isnull=True).count() == 8

    second = set(services.reissue_recovery_codes(client.request().wsgi_request, analyst))

    # A fresh set, and only one set live: a sheet somebody has lost
    # confidence in stops working when its replacement is issued.
    assert not (first & second)
    assert analyst.recovery_codes.filter(used_at__isnull=True).count() == 8


@pytest.mark.django_db
def test_reissue_is_refused_without_a_second_factor(client_admin_a):
    """There is nothing to recover from yet.

    A portal user who has not enrolled has no factor to lose, so a set of
    recovery codes would be a second password rather than a backup.
    """
    with pytest.raises(Conflict):
        services.reissue_recovery_codes(Client().request().wsgi_request, client_admin_a)


# ── Switched off for a phase (settings.MFA_ENABLED) ───────────────────────

# A third question above the two floors: is a second factor on offer at all.
# These are the cases that make it worth being a separate flag rather than
# two floors lowered, because lowering the floors alone leaves two holes.


@pytest.mark.django_db
def test_nobody_is_challenged_when_the_factor_is_switched_off(approver, settings):
    """The first hole: a user who already enrolled.

    ``mfa_required_for`` is policy OR the user's own standing opt-in, and a
    confirmed device IS that opt-in. Lowering the floors alone would leave
    everybody who had already enrolled still being asked for a code — on a
    platform asking nobody else for one.
    """
    from apps.accounts import services

    enrol(approver)
    assert approver.mfa_enrolled

    settings.MFA_ENABLED = False

    assert services.mfa_required_for(approver) is False
    assert services.policy_requires_mfa(approver) is False
    assert services.mfa_enforced_by(approver) is None


@pytest.mark.django_db
def test_an_operator_signs_in_with_a_password_alone(approver, settings):
    """NFR-SEC-04 compels a second factor for operators; this suspends it.

    The whole point of the switch: one step, no code, a usable session at
    the end of it.
    """
    settings.MFA_ENABLED = False
    settings.MFA_OPERATOR_REQUIRED = True

    body = sign_in(Client(), approver.email)

    # One step. No pending state, no code, and a destination to go to.
    assert body["status"] == "authenticated", body
    assert body["next"] == "/console"


@pytest.mark.django_db
def test_enrolment_is_refused_rather_than_merely_hidden(client_admin_a, settings):
    """The profile screen stops offering it. This is the control.

    Opting in while nothing challenges anyone else leaves one account
    needing an authenticator nobody was told to set up (FR-RBAC-02).
    """
    from apps.accounts import services
    from apps.common.errors import Conflict

    settings.MFA_ENABLED = False

    with pytest.raises(Conflict, match="switched off"):
        services.begin_totp_enrolment(client_admin_a)


@pytest.mark.django_db
def test_the_screen_is_told_so_it_can_say_why(client_admin_a, settings):
    """`available` is on the payload so the row reads as a statement about
    the deployment rather than an enrolment control that does nothing."""
    settings.MFA_ENABLED = False

    mfa = signed_in(client_admin_a).get("/api/v1/me").json()["mfa"]

    assert mfa["available"] is False
    assert mfa["required"] is False
    assert mfa["canDisable"] is False


@pytest.mark.django_db
def test_devices_survive_the_switch(approver, settings):
    """Turning it back on restores the factors people already had.

    Deliberate: a phase without a second factor should not cost everybody
    their enrolment when the phase ends.
    """
    from apps.accounts import services

    enrol(approver)
    settings.MFA_ENABLED = False
    assert services.mfa_required_for(approver) is False

    settings.MFA_ENABLED = True
    assert approver.mfa_devices.filter(confirmed_at__isnull=False).exists()
    assert services.mfa_required_for(approver) is True
