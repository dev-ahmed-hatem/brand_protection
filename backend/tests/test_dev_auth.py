"""The demonstration sign-in door, and the lock that keeps it out of production.

``services.dev_sign_in`` mints a session for a seeded account with no password
and no second factor, so that walking a demonstration environment does not
mean a password and a TOTP code at every identity switch. That is a real hole
in the authentication story, and the only thing that makes it acceptable is
that it cannot be opened by configuration alone.

So the first two tests here are the ones that matter: with ``DEBUG`` off the
door is refused *even when* ``DEV_AUTH_BYPASS`` is explicitly set. A
production deployment runs with ``DEBUG = False``, which means setting the
bypass in its environment achieves nothing. The rest of the file pins down
that when the door is open it behaves like a real sign-in rather than a
special case: a tracked, revocable session, an audit record saying no
credential was presented, and the same refusals for accounts that should not
get one.
"""

from __future__ import annotations

import pytest
from django.test import Client

from apps.accounts import services
from apps.common.errors import AuthenticationRequired, ValidationFailed

ENDPOINT = "/api/v1/auth/dev-sign-in"


# ── The lock ──────────────────────────────────────────────────────────────


def test_refused_when_debug_is_off(db, approver, settings):
    """The default test configuration: DEBUG off, bypass off."""
    settings.DEBUG = False
    settings.DEV_AUTH_BYPASS = False

    client = Client()
    with pytest.raises(AuthenticationRequired):
        services.dev_sign_in(client.request().wsgi_request, who=approver.email)


def test_bypass_flag_alone_is_not_enough(db, approver, settings):
    """The test that earns the feature.

    Someone sets DEV_AUTH_BYPASS=1 in a production environment — by mistake,
    by a copied .env, or deliberately. With DEBUG off it still refuses, and
    the refusal is the same one any unauthenticated caller gets rather than
    one that confirms the door is there.
    """
    settings.DEBUG = False
    settings.DEV_AUTH_BYPASS = True

    client = Client()
    with pytest.raises(AuthenticationRequired):
        services.dev_sign_in(client.request().wsgi_request, who=approver.email)


def test_debug_alone_is_not_enough(db, approver, settings):
    settings.DEBUG = True
    settings.DEV_AUTH_BYPASS = False

    client = Client()
    with pytest.raises(AuthenticationRequired):
        services.dev_sign_in(client.request().wsgi_request, who=approver.email)


def test_endpoint_is_not_in_the_published_schema(db):
    """It is not part of the API contract, so it is not in the OpenAPI document."""
    schema = Client().get("/api/v1/openapi.json").json()
    assert ENDPOINT not in schema["paths"]


# ── The door, when it is open ─────────────────────────────────────────────


@pytest.fixture
def bypass_on(settings):
    settings.DEBUG = True
    settings.DEV_AUTH_BYPASS = True
    return settings


def test_signs_in_an_operator_without_password_or_second_factor(
    db, approver, bypass_on
):
    """The point of the thing.

    ``approver`` is an operator with ``mfa_enrolled`` set, so the ordinary
    path would return ``mfa_required`` and grant no session at all.
    """
    client = Client()
    response = client.get(ENDPOINT, {"as": approver.email})

    assert response.status_code == 302
    assert response.headers["Location"] == "/en/console"
    assert client.get("/api/v1/me").json()["user"]["email"] == approver.email


def test_tenant_user_lands_in_the_portal(db, client_admin_a, bypass_on):
    """Scope decides the destination, exactly as the real sign-in does."""
    client = Client()
    response = client.get(ENDPOINT, {"as": client_admin_a.email})

    assert response.headers["Location"] == "/en/portal"

    me = client.get("/api/v1/me").json()
    assert me["user"]["scope"] == "tenant"
    assert me["tenant"]["shortName"] == "Alpha"


def test_locale_can_be_asked_for(db, client_admin_a, bypass_on):
    client = Client()
    assert (
        client.get(ENDPOINT, {"as": client_admin_a.email, "locale": "ar"}).headers[
            "Location"
        ]
        == "/ar/portal"
    )


def test_unrecognised_locale_falls_back_to_english(db, approver, bypass_on):
    client = Client()
    assert (
        client.get(ENDPOINT, {"as": approver.email, "locale": "fr"}).headers["Location"]
        == "/en/console"
    )


def test_session_is_tracked_and_revocable(db, approver, bypass_on):
    """Not a special session: it appears on the security screen like any other.

    A session the user cannot see is a session the user cannot revoke, which
    would make this a genuine back door rather than a shortcut.
    """
    client = Client()
    client.get(ENDPOINT, {"as": approver.email})

    sessions = client.get("/api/v1/me/sessions").json()
    assert len(sessions) == 1
    assert sessions[0]["current"] is True


def test_audit_records_that_no_credential_was_presented(db, approver, bypass_on):
    from apps.audit.models import AuditEvent
    from apps.common.context import cross_tenant_read, system_context

    Client().get(ENDPOINT, {"as": approver.email})

    with system_context("test"), cross_tenant_read("test"):
        event = AuditEvent.objects.filter(action="auth.dev_sign_in").first()

    assert event is not None, "a credential-free sign-in must be auditable"
    assert event.detail["credential"] == "none"


# ── Refusals that survive the bypass ──────────────────────────────────────


def test_unknown_identity_is_refused(db, bypass_on):
    client = Client()
    with pytest.raises(ValidationFailed):
        services.dev_sign_in(client.request().wsgi_request, who="nobody@example.com")


def test_inactive_account_is_refused(db, tenant_a, bypass_on):
    """An invited-but-not-activated account has no session in the real product.

    Handing one out here would hide a lifecycle state the demonstration is
    meant to show.
    """
    from apps.accounts.models import User, UserStatus

    invited = User.objects.create_user(
        email="invited@alpha.example",
        password="TestPassword!2026",
        name="Invited Person",
        role="client_viewer",
        scope="tenant",
        tenant=tenant_a,
        status=UserStatus.INVITED,
    )

    client = Client()
    with pytest.raises(ValidationFailed):
        services.dev_sign_in(client.request().wsgi_request, who=invited.email)


def test_short_names_resolve_to_seeded_addresses():
    """The bookmark-friendly aliases point at the accounts ``seed_demo`` creates."""
    assert services.DEV_IDENTITIES["layla"] == "l.alharbi@sentinel-mssp.example"
    assert services.DEV_IDENTITIES["hessa"] == "h.almutairi@alnoor.example"
    assert all("@" in address for address in services.DEV_IDENTITIES.values())


# ── Treating an unauthenticated request as somebody ──────────────────────
#
# DevAutoSignInMiddleware is installed by dev.py only, so the test settings do
# not carry it. These tests add it to the stack explicitly, which also pins
# down the position it needs: after the session policy, before the principal.


@pytest.fixture
def auto_sign_in(settings):
    """The middleware installed the way dev.py installs it."""
    settings.DEBUG = True
    settings.DEV_AUTH_BYPASS = True
    settings.DEV_AUTH_USER = "layla"

    stack = list(settings.MIDDLEWARE)
    stack.insert(
        stack.index("apps.accounts.middleware.SessionPolicyMiddleware") + 1,
        "apps.accounts.middleware.DevAutoSignInMiddleware",
    )
    settings.MIDDLEWARE = stack
    return settings


@pytest.fixture
def layla(db):
    """The seeded default identity, under the address dev.py resolves."""
    from apps.accounts.models import User, UserStatus

    return User.objects.create_user(
        email="l.alharbi@sentinel-mssp.example",
        password="TestPassword!2026",
        name="Layla Al-Harbi",
        role="approver",
        scope="operator",
        status=UserStatus.ACTIVE,
        mfa_enrolled=True,
    )


def test_unauthenticated_request_is_answered_as_the_default_user(
    db, layla, auto_sign_in
):
    """The whole point: no cookie, no credential, and the API still answers."""
    assert Client().get("/api/v1/me").json()["user"]["email"] == layla.email


def test_no_session_or_audit_row_is_created(db, layla, auto_sign_in):
    """Browsing must not bury the seeded audit trail under synthetic sign-ins.

    This is what makes the middleware usable for a demonstration: the audit
    screen is one of the things being demonstrated, and a few hundred page
    views would otherwise swamp it.
    """
    from django.contrib.sessions.models import Session

    from apps.accounts.models import UserSession
    from apps.audit.models import AuditEvent
    from apps.common.context import cross_tenant_read, system_context

    client = Client()
    for _ in range(5):
        client.get("/api/v1/me")

    with system_context("test"), cross_tenant_read("test"):
        assert Session.objects.count() == 0
        assert UserSession.objects.count() == 0
        assert AuditEvent.objects.filter(category="auth").count() == 0


def test_a_real_session_wins_over_the_default(db, layla, client_admin_a, auto_sign_in):
    """What makes switching identity work.

    The bypass endpoint mints a real session; from then on the cookie decides,
    not DEV_AUTH_USER. Without this, clicking through to the portal as a
    client would silently keep answering as the operator.
    """
    client = Client()
    client.get(ENDPOINT, {"as": client_admin_a.email})

    me = client.get("/api/v1/me").json()
    assert me["user"]["email"] == client_admin_a.email, "the held session must win"
    assert me["user"]["scope"] == "tenant"


def test_tenant_default_binds_that_tenant(db, client_admin_a, auto_sign_in):
    """DEV_AUTH_USER may be a client, which makes the portal the default surface."""
    auto_sign_in.DEV_AUTH_USER = client_admin_a.email

    me = Client().get("/api/v1/me").json()
    assert me["tenant"]["shortName"] == "Alpha"


def test_disabled_when_debug_is_off(db, layla, auto_sign_in):
    """Installed but inert: the request stays anonymous and the API refuses."""
    auto_sign_in.DEBUG = False

    assert Client().get("/api/v1/me").status_code == 401


def test_disabled_when_bypass_is_off(db, layla, auto_sign_in):
    auto_sign_in.DEV_AUTH_BYPASS = False

    assert Client().get("/api/v1/me").status_code == 401


def test_unknown_default_user_leaves_the_request_anonymous(db, layla, auto_sign_in):
    """A typo in DEV_AUTH_USER produces the ordinary refusal, not a 500."""
    auto_sign_in.DEV_AUTH_USER = "nobody@example.com"

    assert Client().get("/api/v1/me").status_code == 401


def test_inactive_default_user_leaves_the_request_anonymous(
    db, tenant_a, auto_sign_in
):
    from apps.accounts.models import User, UserStatus

    invited = User.objects.create_user(
        email="invited@alpha.example",
        password="TestPassword!2026",
        name="Invited Person",
        role="client_viewer",
        scope="tenant",
        tenant=tenant_a,
        status=UserStatus.INVITED,
    )
    auto_sign_in.DEV_AUTH_USER = invited.email

    assert Client().get("/api/v1/me").status_code == 401


def test_tenant_isolation_still_holds_for_the_fabricated_user(
    db, client_admin_a, client_admin_b, tenant_b, auto_sign_in
):
    """The bypass hands out an identity, never extra reach.

    A client admin answered by the middleware is still pinned to their own
    tenant by PrincipalContextMiddleware, so the portal cannot be pointed at
    somebody else's data.
    """
    auto_sign_in.DEV_AUTH_USER = client_admin_a.email

    me = Client().get("/api/v1/me").json()
    assert me["tenant"]["shortName"] == "Alpha"
    assert me["tenant"]["id"] != str(tenant_b.pk)


# ── Posting, not just reading ────────────────────────────────────
#
# ``session_auth`` carries ``csrf = True``, and the token comes from a cookie
# that only ``login()`` ever used to set. The bypass logs nobody in, so every
# screen was readable and every form refused — which reads as a broken
# product rather than as a missing cookie. These pin the fix without
# weakening the check: the header must still match the cookie.


def test_the_fabricated_identity_is_given_a_csrf_cookie(db, layla, auto_sign_in):
    """Otherwise nothing in the product can be submitted while bypassing."""
    from django.conf import settings as dj

    response = Client().get("/api/v1/me")

    assert dj.CSRF_COOKIE_NAME in response.cookies
    assert response.cookies[dj.CSRF_COOKIE_NAME].value


def test_a_write_succeeds_with_that_cookie_echoed_back(db, layla, auto_sign_in):
    """The whole path: read a page, keep the cookie, post with the header.

    This is what the frontend does — ``lib/api.ts`` reads the CSRF cookie off
    the incoming request and echoes it as ``X-CSRFToken`` — so a pass here is
    the thing a form on a screen actually depends on.
    """
    from django.conf import settings as dj

    # Strict: the default test client sets a flag that makes every CSRF check
    # pass, so a lenient one would prove nothing either way.
    client = Client(enforce_csrf_checks=True)
    client.get("/api/v1/me")
    token = client.cookies[dj.CSRF_COOKIE_NAME].value

    response = client.patch(
        "/api/v1/me/notification-preferences/case_critical",
        data={"email": False},
        content_type="application/json",
        HTTP_X_CSRFTOKEN=token,
    )

    assert response.status_code == 200, response.content


def test_a_write_without_the_header_is_still_refused(db, layla, auto_sign_in):
    """The cookie is supplied; the check is not skipped.

    A bypass that also turned CSRF off would be a different and much worse
    thing, and this is the line between the two.
    """
    client = Client(enforce_csrf_checks=True)
    client.get("/api/v1/me")

    response = client.patch(
        "/api/v1/me/notification-preferences/case_critical",
        data={"email": False},
        content_type="application/json",
    )

    assert response.status_code == 403, response.content


def test_no_csrf_cookie_when_the_bypass_is_off(db, layla, auto_sign_in):
    """Nothing is issued to an anonymous request in a real deployment."""
    from django.conf import settings as dj

    auto_sign_in.DEV_AUTH_BYPASS = False

    response = Client().get("/api/v1/me")

    assert response.status_code == 401
    assert dj.CSRF_COOKIE_NAME not in response.cookies
