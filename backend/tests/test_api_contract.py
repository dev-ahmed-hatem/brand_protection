"""HTTP-level tests for the API's contract with the frontend.

Every other module here tests the service layer, which is where the rules
live. This one tests the layer above it — what actually comes back over the
wire — because two things can only go wrong there:

* **Casing.** The schemas carry a camelCase alias generator, and django-ninja
  decides per operation whether to serialise with aliases, defaulting to no.
  Get that wrong and every field the frontend reads is ``undefined`` while
  every service-layer test still passes.
* **Routing.** "Where does this account belong after signing in" is a server
  answer, and a tenant user sent to the operator console sees a wall of
  refusals.

Both of those shipped once. Hence this file.
"""

from __future__ import annotations

import re

import pyotp
import pytest
from django.test import Client

from apps.common import crypto

PASSWORD = "TestPassword!2026"


# ── Helpers ───────────────────────────────────────────────────────────────


def enrol(user) -> str:
    """Give a user a confirmed TOTP device and return its secret."""
    from apps.accounts import services

    client = Client()
    enrolment = services.begin_totp_enrolment(user)
    request = client.request().wsgi_request
    services.confirm_totp_enrolment(
        request,
        user,
        device_id=enrolment.device_id,
        code=pyotp.TOTP(enrolment.secret).now(),
    )
    return enrolment.secret


def secret_of(user) -> str:
    device = user.mfa_devices.filter(confirmed_at__isnull=False).first()
    assert device is not None
    return crypto.decrypt_with_master(device.secret_encrypted)


def sign_in(client: Client, email: str, password: str = PASSWORD) -> dict:
    response = client.post(
        "/api/v1/auth/sign-in",
        data={"email": email, "password": password},
        content_type="application/json",
    )
    return {"status": response.status_code, "body": response.json()}


def complete(client: Client, user) -> dict:
    """Pass the second factor for a user part-way through signing in."""
    response = client.post(
        "/api/v1/auth/mfa/verify",
        data={"code": pyotp.TOTP(secret_of(user)).now()},
        content_type="application/json",
    )
    return {"status": response.status_code, "body": response.json()}


def signed_in(user) -> Client:
    """A client with a complete session for this user."""
    client = Client()
    first = sign_in(client, user.email)
    assert first["status"] == 200, first
    if first["body"]["status"] == "mfa_required":
        second = complete(client, user)
        assert second["status"] == 200, second
    return client


# ── Serialisation casing ──────────────────────────────────────────────────

CAMEL = re.compile(r"^[a-z][A-Za-z0-9]*$")


def assert_camel(payload, path="") -> None:
    """Every key in a response is camelCase, recursively.

    An underscore in a key means the alias was not applied, which means the
    frontend is reading a field that does not exist.
    """
    if isinstance(payload, dict):
        for key, value in payload.items():
            # Keys that are data rather than field names are exempt: a
            # capability name, a limit name, a redaction counter.
            if CAMEL.match(key) is None and "_" in key:
                raise AssertionError(f"non-camelCase key {path}{key!r}")
            assert_camel(value, f"{path}{key}.")
    elif isinstance(payload, list):
        for item in payload:
            assert_camel(item, path)


@pytest.mark.django_db
def test_me_is_camel_case(approver):
    """The field names the console reads are the field names it is sent."""
    enrol(approver)
    client = signed_in(approver)

    body = client.get("/api/v1/me").json()

    # The specific fields that regressed, named so a failure says what broke.
    assert "nameAr" in body["user"]
    assert "mfaEnrolled" in body["user"]
    assert "tenantId" in body["user"]
    assert "name_ar" not in body["user"]
    assert "recoveryCodesRemaining" in body


@pytest.mark.django_db
def test_schema_responses_are_camel_case(approver, tenant_a, mailboxes, scoring_rules):
    """Not just /me: every schema-backed endpoint on the console's path."""
    enrol(approver)
    client = signed_in(approver)

    for path in (
        "/api/v1/me",
        "/api/v1/me/sessions",
        "/api/v1/me/mfa-devices",
        "/api/v1/tenants",
        "/api/v1/platform/packages",
        "/api/v1/platform/settings",
    ):
        response = client.get(path)
        assert response.status_code == 200, (path, response.status_code)
        assert_camel(response.json(), f"{path}: ")


@pytest.mark.django_db
def test_error_envelope_is_camel_case():
    """Including the failures: the console reads `messageAr` off a refusal."""
    response = Client().get("/api/v1/me")

    assert response.status_code == 401
    body = response.json()
    assert body["code"] == "authentication_required"
    assert body["messageAr"]
    assert "message_ar" not in body


# ── Where an account belongs ──────────────────────────────────────────────


@pytest.mark.django_db
def test_operator_lands_in_the_console(approver):
    enrol(approver)
    client = Client()

    first = sign_in(client, approver.email)
    assert first["body"] == {
        "status": "mfa_required",
        "methods": ["totp"],
        "next": "/login/mfa",
    }

    second = complete(client, approver)
    assert second["body"]["next"] == "/console"


@pytest.mark.django_db
def test_tenant_user_lands_in_the_portal(client_admin_a):
    """A tenant user has no console, and the server says so.

    Sending them to one would mean a page of refusals — every console screen
    is cross-tenant by construction.
    """
    result = sign_in(Client(), client_admin_a.email)

    assert result["body"]["status"] == "authenticated"
    assert result["body"]["next"] == "/portal"


@pytest.mark.django_db
def test_enrolment_required_before_a_session_exists(approver):
    """A mandatory first enrolment grants no session until it is finished."""
    client = Client()

    result = sign_in(client, approver.email)
    assert result["body"]["next"] == "/login/mfa/enroll"

    # No session yet.
    assert client.get("/api/v1/me").status_code == 401


# ── The pending sign-in ───────────────────────────────────────────────────


@pytest.mark.django_db
def test_pending_names_the_account_being_signed_in(approver):
    enrol(approver)
    client = Client()
    sign_in(client, approver.email)

    body = client.get("/api/v1/auth/pending").json()

    assert body["email"] == approver.email
    assert body["initials"] == approver.initials
    assert body["mfaEnrolled"] is True


@pytest.mark.django_db
def test_pending_refuses_a_caller_with_no_sign_in_in_progress():
    """Otherwise the second-factor screen is reachable by anyone."""
    response = Client().get("/api/v1/auth/pending")

    assert response.status_code == 401
    assert response.json()["code"] == "authentication_required"


@pytest.mark.django_db
def test_enrolment_resumes_rather_than_reissuing(approver):
    """Reloading the enrolment screen must not invalidate the scanned code.

    A new secret per call would also leave an unconfirmed device behind on
    every reload.
    """
    client = Client()
    sign_in(client, approver.email)

    first = client.post("/api/v1/auth/mfa/enrol/start").json()
    second = client.post("/api/v1/auth/mfa/enrol/start").json()

    assert first["secret"] == second["secret"]
    assert first["deviceId"] == second["deviceId"]
    assert approver.mfa_devices.count() == 1


@pytest.mark.django_db
def test_first_enrolment_returns_codes_and_a_destination(client_admin_a, settings):
    """Enrolment completes a sign-in, so it answers where to go next too."""
    settings.MFA_TENANT_REQUIRED = True
    client = Client()

    first = sign_in(client, client_admin_a.email)
    assert first["body"]["next"] == "/login/mfa/enroll"

    started = client.post("/api/v1/auth/mfa/enrol/start").json()
    confirmed = client.post(
        "/api/v1/auth/mfa/enrol/confirm",
        data={
            "deviceId": started["deviceId"],
            "code": pyotp.TOTP(started["secret"]).now(),
        },
        content_type="application/json",
    ).json()

    assert len(confirmed["recoveryCodes"]) > 0
    assert confirmed["next"] == "/portal"


# ── CSRF ──────────────────────────────────────────────────────────────────


@pytest.mark.django_db
def test_cookie_authenticated_writes_require_a_csrf_token(approver, tenant_a):
    """The session auth class turns CSRF back on; this is that, tested.

    django-ninja exempts its views by default, which is right for a bearer
    token and wrong for a cookie. A regression here is invisible until
    somebody else's page is posting as your user.
    """
    enrol(approver)
    client = signed_in(approver)

    strict = Client(enforce_csrf_checks=True)
    strict.cookies = client.cookies

    path = "/api/v1/me/notification-preferences/case_critical"

    refused = strict.patch(path, data={"email": False}, content_type="application/json")
    assert refused.status_code == 403

    token = client.cookies["bp_csrftoken"].value
    allowed = strict.patch(
        path,
        data={"email": False},
        content_type="application/json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert allowed.status_code == 200


# ── Four-eyes, as the console sees it ─────────────────────────────────────


@pytest.mark.django_db
def test_can_approve_travels_with_a_serialised_takedown(
    case_a, analyst, approver, acting, tenant_a, playbook, mailboxes
):
    """The console disables a button it knows will be refused.

    Computed per principal: an analyst holds no approve capability at all,
    and an approver cannot approve their own draft where the tenant requires
    four eyes. The server re-checks on the call itself — this is only what
    decides whether the screen draws an enabled button.
    """
    from apps.cases.serializers import takedown_out
    from apps.cases.services import transition
    from apps.takedown.services import draft, request_approval

    with acting(analyst, tenant_a):
        transition(case_a, "triaged")
        transition(case_a, "investigating")
        transition(case_a, "confirmed")
        takedown = draft(case_a, use_agent=False, subject="s", body="b").takedown
        request_approval(takedown)

        drafter_view = takedown_out(takedown)

    with acting(approver, tenant_a):
        approver_view = takedown_out(takedown)

    assert drafter_view["canApprove"] is False
    assert approver_view["canApprove"] is True


# ── Routing ───────────────────────────────────────────────────────────────


@pytest.mark.django_db
def test_no_literal_path_is_shadowed_by_a_parameterised_one():
    """Every declared route is actually reachable.

    django-ninja emits URL patterns in declaration order and Django resolves
    on first match, so ``/{case_id}`` declared above ``/search`` swallows it:
    the literal path is read as an id, and the request answers 404 — or 405
    where the methods differ. Seventeen endpoints were unreachable that way
    at once, and nothing else in this suite could see it, because the service
    behind each one worked perfectly.

    CamelRouter orders literal paths first. This is the check that it did.
    """
    import re

    import config.urls  # noqa: F401  - importing the URLconf mounts the routers
    from config.api import api

    def shape(path: str) -> list[str]:
        return [segment for segment in path.strip("/").split("/") if segment]

    is_param = re.compile(r"\{[^}]+\}")
    shadowed: list[str] = []

    for prefix, router in api._routers:
        operations = [
            (path, tuple(operation.methods))
            for path, view in router.path_operations.items()
            for operation in view.operations
        ]

        for index, (path, methods) in enumerate(operations):
            if not is_param.search(path):
                continue
            pattern = shape(path)

            for later_path, later_methods in operations[index + 1 :]:
                if is_param.search(later_path):
                    continue
                literal = shape(later_path)
                if len(literal) != len(pattern):
                    continue
                if all(
                    is_param.fullmatch(ours) or ours == theirs
                    for ours, theirs in zip(pattern, literal, strict=True)
                ):
                    shadowed.append(
                        f"{prefix}{path} {methods} hides {prefix}{later_path} {later_methods}"
                    )

    assert shadowed == []


# ── The portal's own write path for asset classification ─────────────────


def _discovered(tenant, host: str = "vpn.alpha-holdings.com"):
    """One discovered host, recorded the way the EASM sweep records it."""
    from apps.assets.services import record_discovered
    from apps.common.context import system_context, tenant_context

    with system_context("test fixture"), tenant_context(str(tenant.pk)):
        asset, _ = record_discovered(tenant, host=host, source="ct", ip="203.0.113.9")
        return asset


@pytest.mark.django_db
def test_a_client_admin_can_classify_their_own_discovered_asset(client_admin_a, tenant_a):
    """FR-POR-06 — and it is the portal route that allows it, not the operator one.

    The operator endpoint requires ``asset.configure``, which no tenant user
    holds. A client_admin pressing "confirm as ours" on their own portal must
    not be refused, so the portal carries its own narrower capability.
    """
    discovered = _discovered(tenant_a)
    client = signed_in(client_admin_a)

    response = client.post(
        f"/api/v1/portal/assets/discovered/{discovered.pk}/classify",
        data={"classification": "owned_confirmed"},
        content_type="application/json",
    )

    assert response.status_code == 200, response.content
    assert response.json()["classification"] == "owned_confirmed"

    # AC-M2-05: confirming is the moment the inventory feeds the allowlist.
    # Read inside a tenant context: the scoped manager yields nothing to an
    # unbound principal, which is the isolation layer working, not a miss.
    from apps.assets.models import AllowlistEntry
    from apps.common.context import system_context, tenant_context

    with system_context("test assertion"), tenant_context(str(tenant_a.pk)):
        assert AllowlistEntry.objects.filter(
            pattern=discovered.host, source="easm"
        ).exists()


@pytest.mark.django_db
def test_a_client_viewer_may_not_classify(client_viewer_a, tenant_a):
    """Reading the inventory and changing it are different rights.

    Mirrors the matrix's treatment of remediation confirmation, where
    client_admin holds it and client_viewer does not.
    """
    discovered = _discovered(tenant_a, "mail.alpha-holdings.com")
    client = signed_in(client_viewer_a)

    response = client.post(
        f"/api/v1/portal/assets/discovered/{discovered.pk}/classify",
        data={"classification": "not_ours"},
        content_type="application/json",
    )

    assert response.status_code == 403, response.content


@pytest.mark.django_db
def test_another_tenants_discovered_asset_is_not_found_rather_than_refused(
    client_admin_b, tenant_a, tenant_b
):
    """A 404, not a 403. A refusal would confirm the row exists."""
    discovered = _discovered(tenant_a, "intranet.alpha-holdings.com")
    client = signed_in(client_admin_b)

    response = client.post(
        f"/api/v1/portal/assets/discovered/{discovered.pk}/classify",
        data={"classification": "owned_confirmed"},
        content_type="application/json",
    )

    assert response.status_code == 404, response.content

    discovered.refresh_from_db()
    assert discovered.classification == "owned_unconfirmed"


@pytest.mark.django_db
def test_an_unknown_classification_is_rejected_by_the_schema(client_admin_a, tenant_a):
    """The four names are a Literal, so a typo never reaches the service."""
    discovered = _discovered(tenant_a, "cdn.alpha-holdings.com")
    client = signed_in(client_admin_a)

    response = client.post(
        f"/api/v1/portal/assets/discovered/{discovered.pk}/classify",
        data={"classification": "ours_probably"},
        content_type="application/json",
    )

    assert response.status_code == 422, response.content
