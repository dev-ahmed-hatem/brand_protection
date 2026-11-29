"""The password policy is enforced, not merely configured.

``AUTH_PASSWORD_VALIDATORS`` in settings declares a twelve-character minimum,
a common-password list and a refusal of all-numeric passwords. Django applies
those where something calls ``validate_password`` — in a normal project, a
form. This project has no forms: every password arrives as JSON at an
endpoint and goes to ``set_password``, which hashes whatever it is given and
validates nothing.

So the settings block was an assurance that governed nothing. These tests are
the ones that would have been failing: they exercise the two paths a password
can actually be set through, and they check the refusal says which rule was
broken, because "invalid password" sends a user back to guess.
"""

from __future__ import annotations

import pytest
from django.test import Client

from apps.accounts import services
from apps.common.errors import ValidationFailed

PASSWORD = "TestPassword!2026"
GOOD = "Quite-Long-Enough!2026"


def _request(client: Client):
    """A request object with a session, which `change_password` needs.

    It revokes the user's other sessions and spares the current one, so it
    reads ``request.session.session_key``.
    """
    request = client.request().wsgi_request
    request.session.save()
    return request


# ── Changing your own password ────────────────────────────────────────────


@pytest.mark.django_db
def test_a_short_password_is_refused_with_the_rule_named(analyst, client):
    with pytest.raises(ValidationFailed) as refused:
        services.change_password(
            analyst, current=PASSWORD, new="Short!1", request=_request(client)
        )

    # The validator's own wording, not a generic one: it names the minimum,
    # which is the only part that tells the user what to type next.
    assert "12 characters" in str(refused.value)
    assert refused.value.field == "newPassword"

    analyst.refresh_from_db()
    assert analyst.check_password(PASSWORD), "the old password must still work"


@pytest.mark.django_db
def test_an_all_numeric_password_is_refused(analyst, client):
    with pytest.raises(ValidationFailed):
        services.change_password(
            analyst, current=PASSWORD, new="90210902109021", request=_request(client)
        )


@pytest.mark.django_db
def test_a_common_password_is_refused(analyst, client):
    """Length alone is not strength: the common-password list still applies.

    `playstation3` clears the twelve-character minimum and is on Django's
    list of the twenty thousand most common passwords, which is exactly the
    case a length rule on its own waves through.
    """
    with pytest.raises(ValidationFailed):
        services.change_password(
            analyst, current=PASSWORD, new="playstation3", request=_request(client)
        )


@pytest.mark.django_db
def test_a_password_like_your_own_email_is_refused(analyst, client):
    """UserAttributeSimilarityValidator, which needs the user passed in.

    Worth pinning because it is the one validator that does nothing unless
    ``validate_password`` is given a ``user`` — an easy argument to omit, and
    omitting it fails silently rather than loudly.
    """
    with pytest.raises(ValidationFailed):
        services.change_password(
            analyst,
            current=PASSWORD,
            new="analyst@operator.example",
            request=_request(client),
        )


@pytest.mark.django_db
def test_a_policy_abiding_password_is_accepted(analyst, client):
    services.change_password(analyst, current=PASSWORD, new=GOOD, request=_request(client))

    analyst.refresh_from_db()
    assert analyst.check_password(GOOD)


@pytest.mark.django_db
def test_the_current_password_is_checked_before_the_policy(analyst, client):
    """Order matters for what the message gives away.

    Someone who does not know the current password should be told that, and
    not handed a critique of the new one — which would confirm the account
    exists and reveal the policy to a caller who has not authenticated.
    """
    with pytest.raises(ValidationFailed) as refused:
        services.change_password(
            analyst, current="not-the-password", new="x", request=_request(client)
        )

    assert refused.value.field == "currentPassword"


# ── Resetting a forgotten one ─────────────────────────────────────────────


@pytest.mark.django_db
def test_a_reset_cannot_set_a_weak_password(analyst, client):
    """The same floor on the path that does not require the old password.

    This is the one that matters most: a reset link is the route a user takes
    when they have forgotten the password, so it is the route most likely to
    end in "password1".
    """
    token = services.request_password_reset(analyst.email, request=None)
    assert token

    with pytest.raises(ValidationFailed):
        services.reset_password(token, password="short")

    analyst.refresh_from_db()
    assert analyst.check_password(PASSWORD)

    # And the token survived the refusal, so the user can try again rather
    # than request a second link.
    services.reset_password(token, password=GOOD)
    analyst.refresh_from_db()
    assert analyst.check_password(GOOD)


# ── Over the wire ─────────────────────────────────────────────────────────


@pytest.mark.django_db
def test_the_endpoint_answers_422_with_both_languages(client_admin_a, client):
    """What the profile screen actually receives.

    The frontend renders the backend's own message, in the locale the form
    was submitted in, so both have to be present or the Arabic screen falls
    back to a generic sentence.
    """
    client.post(
        "/api/v1/auth/sign-in",
        data={"email": client_admin_a.email, "password": PASSWORD},
        content_type="application/json",
    )
    response = client.post(
        "/api/v1/me/change-password",
        data={"currentPassword": PASSWORD, "newPassword": "tiny"},
        content_type="application/json",
    )

    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "validation_failed"
    assert "12 characters" in body["message"]
    assert body["messageAr"]
    assert body["field"] == "newPassword"
