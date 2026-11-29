"""Inviting somebody, and what it takes for that to mean anything.

Three things were missing, and each of them made the invite control on the
admin screen a dead end:

* An invitation created a token and no person, so an invited colleague did
  not appear on the user list. The administrator who sent it had no way to
  see that it was outstanding, to resend it, or to notice it was never taken
  up — and the seeded demo data disagreed with the code, because it created
  ``invited`` user rows that the invite path never would have.
* ``accept_invitation`` existed in the service layer and was reachable from
  nowhere: no endpoint referenced it. An invitation could be issued and
  never accepted.
* Accepting one set a password without applying the password policy, which
  is the same gap ``test_password_policy`` closes on the other two paths.

These tests pin the behaviour that replaced it.
"""

from __future__ import annotations

import pytest
from django.test import Client

from apps.accounts import services
from apps.accounts.models import Invitation, User, UserStatus
from apps.common.enums import Role
from apps.common.errors import Conflict, NotFound, ValidationFailed

PASSWORD = "TestPassword!2026"
CHOSEN = "Chosen-By-Them!2026"


# ── An invitation produces a person ───────────────────────────────────────


@pytest.mark.django_db
def test_an_invitation_creates_a_visible_account(operator_admin):
    invitation, token = services.invite_user(
        email="New.Analyst@operator.example",
        name="New Analyst",
        role=Role.ANALYST,
        scope="operator",
        tenant_id=None,
        invited_by=operator_admin,
    )

    user = User.objects.get(email="new.analyst@operator.example")
    assert user.status == UserStatus.INVITED
    assert user.role == Role.ANALYST
    assert invitation.email == user.email
    assert token

    # Visible, and unusable until accepted: an account somebody could sign
    # in to before choosing a password would be the whole point missed.
    assert not user.has_usable_password()


@pytest.mark.django_db
def test_an_invited_account_cannot_sign_in(operator_admin, client):
    services.invite_user(
        email="pending@operator.example",
        name="Pending",
        role=Role.ANALYST,
        scope="operator",
        tenant_id=None,
        invited_by=operator_admin,
    )

    response = client.post(
        "/api/v1/auth/sign-in",
        data={"email": "pending@operator.example", "password": PASSWORD},
        content_type="application/json",
    )
    assert response.status_code == 401


@pytest.mark.django_db
def test_re_inviting_resends_rather_than_refusing(operator_admin):
    """What the "Resend invite" control on the user list does.

    The row already exists after the first invitation, so a naive duplicate
    check would refuse the second one — leaving an administrator with an
    outstanding invitation they cannot reissue and cannot clear.
    """
    _, first = services.invite_user(
        email="slow@operator.example",
        name="Slow Starter",
        role=Role.ANALYST,
        scope="operator",
        tenant_id=None,
        invited_by=operator_admin,
    )
    _, second = services.invite_user(
        email="slow@operator.example",
        name="Slow Starter",
        role=Role.APPROVER,
        scope="operator",
        tenant_id=None,
        invited_by=operator_admin,
    )

    assert first != second
    assert User.objects.filter(email="slow@operator.example").count() == 1

    # The role sent the second time is the one that holds, and only one
    # invitation is live: the superseded token must stop working.
    user = User.objects.get(email="slow@operator.example")
    assert user.role == Role.APPROVER
    assert Invitation.objects.filter(email=user.email, accepted_at__isnull=True).count() == 1

    with pytest.raises(NotFound):
        services.accept_invitation(first, password=CHOSEN)


@pytest.mark.django_db
def test_an_active_account_is_still_refused(analyst, operator_admin):
    with pytest.raises(Conflict):
        services.invite_user(
            email=analyst.email,
            name="Impostor",
            role=Role.SUPER_ADMIN,
            scope="operator",
            tenant_id=None,
            invited_by=operator_admin,
        )


# ── Accepting one ─────────────────────────────────────────────────────────


@pytest.mark.django_db
def test_accepting_activates_the_same_row(operator_admin, tenant_a):
    _, token = services.invite_user(
        email="joiner@alnoor.example",
        name="Joiner",
        role=Role.CLIENT_VIEWER,
        scope="tenant",
        tenant_id=str(tenant_a.pk),
        invited_by=operator_admin,
    )
    before = User.objects.get(email="joiner@alnoor.example").pk

    user = services.accept_invitation(token, password=CHOSEN)

    assert user.pk == before, "accepting must not create a second account"
    assert user.status == UserStatus.ACTIVE
    assert user.check_password(CHOSEN)
    assert User.objects.filter(email="joiner@alnoor.example").count() == 1


@pytest.mark.django_db
def test_the_invitation_decides_the_role_not_the_request(operator_admin):
    """Accepting must not be a way to choose your own role."""
    _, token = services.invite_user(
        email="modest@operator.example",
        name="Modest",
        role=Role.ANALYST,
        scope="operator",
        tenant_id=None,
        invited_by=operator_admin,
    )

    user = services.accept_invitation(token, password=CHOSEN)
    assert user.role == Role.ANALYST
    assert not user.is_staff


@pytest.mark.django_db
def test_accepting_applies_the_password_policy(operator_admin):
    _, token = services.invite_user(
        email="weak@operator.example",
        name="Weak",
        role=Role.ANALYST,
        scope="operator",
        tenant_id=None,
        invited_by=operator_admin,
    )

    with pytest.raises(ValidationFailed):
        services.accept_invitation(token, password="short")

    # Refused and still invited, so the link can be used again.
    assert User.objects.get(email="weak@operator.example").status == UserStatus.INVITED
    services.accept_invitation(token, password=CHOSEN)
    assert User.objects.get(email="weak@operator.example").status == UserStatus.ACTIVE


@pytest.mark.django_db
def test_an_invitation_cannot_be_spent_twice(operator_admin):
    _, token = services.invite_user(
        email="once@operator.example",
        name="Once",
        role=Role.ANALYST,
        scope="operator",
        tenant_id=None,
        invited_by=operator_admin,
    )
    services.accept_invitation(token, password=CHOSEN)

    with pytest.raises(NotFound):
        services.accept_invitation(token, password="Another-One-Entirely!2026")


# ── Over the wire ─────────────────────────────────────────────────────────


@pytest.mark.django_db
def test_the_endpoint_signs_a_tenant_user_straight_in(operator_admin, tenant_a, client):
    """A portal user is not compelled to hold a second factor by default.

    So accepting lands them authenticated, on the portal — the landing page
    is the server's decision, not the client's.
    """
    _, token = services.invite_user(
        email="client.joiner@alnoor.example",
        name="Client Joiner",
        role=Role.CLIENT_VIEWER,
        scope="tenant",
        tenant_id=str(tenant_a.pk),
        invited_by=operator_admin,
    )

    response = client.post(
        "/api/v1/auth/accept-invitation",
        data={"token": token, "password": CHOSEN},
        content_type="application/json",
    )

    assert response.status_code == 200, response.content
    body = response.json()
    assert body["status"] == "authenticated"
    assert body["next"] == "/portal"


@pytest.mark.django_db
def test_an_operator_is_routed_to_enrolment_not_a_session(operator_admin, client):
    """NFR-SEC-04 is not waived because the door was an invitation.

    This is the reason accepting goes through the same `start_session` the
    password path uses: an invitation path with its own copy of the routing
    is the copy that hands an operator a full session.
    """
    _, token = services.invite_user(
        email="operator.joiner@operator.example",
        name="Operator Joiner",
        role=Role.ANALYST,
        scope="operator",
        tenant_id=None,
        invited_by=operator_admin,
    )

    response = client.post(
        "/api/v1/auth/accept-invitation",
        data={"token": token, "password": CHOSEN},
        content_type="application/json",
    )

    assert response.status_code == 200, response.content
    body = response.json()
    assert body["status"] == "mfa_enrolment_required"
    assert body["next"] == "/login/mfa/enroll"


@pytest.mark.django_db
def test_a_spent_token_answers_404(operator_admin, client):
    _, token = services.invite_user(
        email="spent@operator.example",
        name="Spent",
        role=Role.ANALYST,
        scope="operator",
        tenant_id=None,
        invited_by=operator_admin,
    )
    services.accept_invitation(token, password=CHOSEN)

    response = client.post(
        "/api/v1/auth/accept-invitation",
        data={"token": token, "password": "Yet-Another-One!2026"},
        content_type="application/json",
    )
    assert response.status_code == 404


# ── Who may invite whom ───────────────────────────────────────────────────


@pytest.mark.django_db
def test_a_client_admin_cannot_invite_an_operator(client_admin_a, client):
    """The payload is the thing being checked, so it is not trusted.

    A client_admin's invitation is forced into their own tenant with a
    client role regardless of what it asked for; asking for an operator
    role is refused outright rather than quietly downgraded.
    """
    signed_in = Client()
    signed_in.post(
        "/api/v1/auth/sign-in",
        data={"email": client_admin_a.email, "password": PASSWORD},
        content_type="application/json",
    )

    response = signed_in.post(
        "/api/v1/users",
        data={
            "email": "sneaky@alnoor.example",
            "name": "Sneaky",
            "role": Role.OPERATOR_ADMIN,
            "scope": "operator",
        },
        content_type="application/json",
    )

    assert response.status_code == 403
    assert not User.objects.filter(email="sneaky@alnoor.example").exists()


@pytest.mark.django_db
def test_a_client_admin_invites_into_their_own_tenant(client_admin_a, tenant_a):
    """Even when the payload names somebody else's.

    The endpoint overrides scope and tenant from the signed-in actor rather
    than reading them from the request, because the request is the thing
    being checked.
    """
    signed_in = Client()
    signed_in.post(
        "/api/v1/auth/sign-in",
        data={"email": client_admin_a.email, "password": PASSWORD},
        content_type="application/json",
    )

    response = signed_in.post(
        "/api/v1/users",
        data={
            "email": "colleague@alnoor.example",
            "name": "Colleague",
            "role": Role.CLIENT_VIEWER,
            "scope": "operator",
            "tenantId": None,
        },
        content_type="application/json",
    )

    assert response.status_code == 200, response.content
    invited = User.objects.get(email="colleague@alnoor.example")
    assert invited.scope == "tenant"
    assert str(invited.tenant_id) == str(client_admin_a.tenant_id)
    assert invited.status == UserStatus.INVITED
