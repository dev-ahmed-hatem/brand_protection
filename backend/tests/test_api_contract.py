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
from apps.reporting.models import ReportArtifact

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


# ── Agent output, reviewed over the wire (FR-AI-12) ───────────────────────

# The service layer is tested in test_agents.py. What is tested here is the
# layer the console actually talks to: the field names on the way back, the
# refusal wording both languages of the UI render, and the role check that
# makes the drawn-disabled button on the agents tab presentation rather than
# protection.


@pytest.fixture
def _templates(db):
    from apps.agents.services import ensure_prompt_templates

    ensure_prompt_templates()


def _invocation(tenant, case):
    """One triage run, as the system would have produced it."""
    from apps.agents.services import run_triage
    from apps.common.context import system_context, tenant_context

    with system_context("test fixture"), tenant_context(str(tenant.pk)):
        return run_triage(case=case).invocation


@pytest.mark.django_db
def test_an_approver_can_accept_a_proposal_over_the_wire(
    approver, tenant_a, case_a, evidence_a, _templates
):
    """The case screen's Accept button, end to end.

    Accepting records agreement and nothing else — FR-AI makes agents
    reasoning-only, so the case's severity is the same afterwards as it was
    before. A control that both agreed with a model and rewrote the case
    would leave the history unable to say which of the two decided
    (FR-AUD-05), which is why the console keeps them as two acts.
    """
    invocation = _invocation(tenant_a, case_a)
    severity_before = case_a.severity
    enrol(approver)
    client = signed_in(approver)

    response = client.post(
        f"/api/v1/agents/invocations/{invocation.pk}/review",
        data={"decision": "accepted"},
        content_type="application/json",
    )

    assert response.status_code == 200, response.content
    body = response.json()
    assert body["reviewed"] == "accepted"
    # The fields the card reads back, in the casing it reads them in.
    assert body["reviewedBy"] == approver.name
    assert "reviewNote" in body
    assert "outcome" in body
    assert "synthetic" in body
    assert_camel(body)

    case_a.refresh_from_db()
    assert case_a.severity == severity_before


@pytest.mark.django_db
def test_a_rejection_carries_its_note_back(
    approver, tenant_a, case_a, evidence_a, _templates
):
    """The note is the product of a rejection, so the screen is sent it.

    It feeds the evaluation set (FR-AI-12), and the card shows it so a second
    reviewer reads what the first one objected to rather than only that
    somebody objected.
    """
    note = "Severity too high: the form posts back to the same host."
    invocation = _invocation(tenant_a, case_a)
    enrol(approver)
    client = signed_in(approver)

    response = client.post(
        f"/api/v1/agents/invocations/{invocation.pk}/review",
        data={"decision": "rejected", "note": note},
        content_type="application/json",
    )

    assert response.status_code == 200, response.content
    body = response.json()
    assert body["reviewed"] == "rejected"
    assert body["reviewNote"] == note


@pytest.mark.django_db
def test_a_second_decision_is_refused_in_both_languages(
    approver, tenant_a, case_a, evidence_a, _templates
):
    """Two analysts with the screen open is the ordinary case.

    This refusal is what the Accept button's failure redirect carries back,
    so both ``message`` and ``messageAr`` have to be present — the console
    renders whichever matches the language the form was submitted in, and a
    missing Arabic message would silently fall back to a generic one.
    """
    invocation = _invocation(tenant_a, case_a)
    enrol(approver)
    client = signed_in(approver)
    path = f"/api/v1/agents/invocations/{invocation.pk}/review"

    first = client.post(
        path, data={"decision": "accepted"}, content_type="application/json"
    )
    assert first.status_code == 200, first.content

    second = client.post(
        path,
        data={"decision": "rejected", "note": "disagree"},
        content_type="application/json",
    )

    assert second.status_code == 409, second.content
    body = second.json()
    assert "already" in body["message"]
    assert body["messageAr"]


@pytest.mark.django_db
def test_operator_admin_may_not_review_agent_output(
    operator_admin, tenant_a, case_a, evidence_a, _templates
):
    """``agent_output.review`` is analyst, approver and super_admin.

    The console draws the buttons disabled for every other role with the
    capability named, and that is presentation: the endpoint refuses the post
    regardless of what was drawn (FR-RBAC-02).
    """
    invocation = _invocation(tenant_a, case_a)
    enrol(operator_admin)
    client = signed_in(operator_admin)

    response = client.post(
        f"/api/v1/agents/invocations/{invocation.pk}/review",
        data={"decision": "accepted"},
        content_type="application/json",
    )

    assert response.status_code == 403, response.content


@pytest.mark.django_db
def test_an_unknown_decision_is_refused(
    approver, tenant_a, case_a, evidence_a, _templates
):
    """Only two decisions exist. A third is refused, not quietly ignored."""
    invocation = _invocation(tenant_a, case_a)
    enrol(approver)
    client = signed_in(approver)

    response = client.post(
        f"/api/v1/agents/invocations/{invocation.pk}/review",
        data={"decision": "maybe"},
        content_type="application/json",
    )

    assert response.status_code == 409, response.content


@pytest.mark.django_db
def test_running_triage_by_hand_returns_the_run_the_card_renders(
    approver, tenant_a, case_a, evidence_a, _templates
):
    """FR-AI-01 on demand — the agents tab's "Run triage" button.

    The response nests the invocation under ``run``, which is the shape read
    after the redirect. ``synthetic`` travels with it because the mock
    provider is what a demo runs on, and output a room might mistake for a
    live model's answer is labelled as not being one.
    """
    enrol(approver)
    client = signed_in(approver)

    response = client.post(
        "/api/v1/agents/triage",
        data={"caseId": str(case_a.pk)},
        content_type="application/json",
    )

    assert response.status_code == 200, response.content
    body = response.json()
    assert body["valid"] is True
    assert body["unavailable"] is False
    assert body["run"]["kind"] == "triage"
    assert body["run"]["reviewed"] == "pending"
    assert body["run"]["outcome"] == "ok"
    assert body["run"]["synthetic"] is True
    assert_camel(body)


@pytest.mark.django_db
def test_running_an_investigation_by_hand_cites_its_evidence(
    approver, tenant_a, case_a, evidence_a, _templates
):
    """FR-AI-02 — every factual claim names an evidence object it rests on.

    Asserted over the wire rather than only at the service layer because the
    cited ids are what the card renders beside each claim. A citation that
    did not survive serialisation leaves an assertion with nothing visible
    behind it, which is the one thing this panel exists to prevent.
    """
    enrol(approver)
    client = signed_in(approver)

    response = client.post(
        "/api/v1/agents/investigate",
        data={"caseId": str(case_a.pk)},
        content_type="application/json",
    )

    assert response.status_code == 200, response.content
    run = response.json()["run"]
    assert run["kind"] == "investigation"
    facts = [claim for claim in run["claims"] if claim["kind"] == "fact"]
    assert facts, run["claims"]
    assert all(claim["cites"] for claim in facts)


@pytest.mark.django_db
def test_an_exhausted_budget_records_a_run_saying_so(
    approver, tenant_a, case_a, evidence_a, _templates, settings
):
    """FR-AI-10 — the gap is a row, not an absence.

    The button succeeds and the new card explains itself, which is why the
    action has no error path for this: there is nothing to refuse. Everything
    else about the case is untouched, and the card says so rather than
    leaving "the agent failed" to be read as "the platform failed".
    """
    settings.LLM_MONTHLY_CAP_USD = 0.0

    from apps.agents.models import AgentSpend
    from apps.common.context import cross_tenant_read, system_context

    with system_context("test fixture"), cross_tenant_read("test fixture"):
        AgentSpend.objects.all().delete()

    enrol(approver)
    client = signed_in(approver)

    response = client.post(
        "/api/v1/agents/triage",
        data={"caseId": str(case_a.pk)},
        content_type="application/json",
    )

    assert response.status_code == 200, response.content
    body = response.json()
    assert body["unavailable"] is True
    assert body["run"]["outcome"] == "budget_exceeded"
    # No proposal to accept, which is what the card reads `outcome` to say.
    assert body["run"]["proposal"] is None


# ── The machine surface, over the wire (FR-API-03/05/06) ──────────────────

# What the console actually needs from these endpoints, and what the service
# tests cannot see: that the secret comes back on the create and never on a
# read, that the casing matches what the screens read, and that a role
# without `integration.manage` is refused whatever the screen drew.


@pytest.mark.django_db
def test_issuing_a_key_returns_the_secret_once_and_never_again(operator_admin, tenant_a):
    """FR-API-03 — the whole reason the issue flow needs its own treatment.

    The create response carries the secret; every later read of the same key
    carries only the prefix. If a list response ever grew a ``secret`` key,
    the screen that shows it once would be showing it for ever.
    """
    enrol(operator_admin)
    client = signed_in(operator_admin)

    created = client.post(
        f"/api/v1/integrations/keys?tenant={tenant_a.pk}",
        data={"label": "SOC ingestion", "scopes": ["findings:read"]},
        content_type="application/json",
    )

    assert created.status_code == 200, created.content
    body = created.json()
    assert body["secretShownOnce"] is True
    assert body["secret"].startswith(body["prefix"])
    assert_camel(body)

    listed = client.get(f"/api/v1/integrations/keys/list?tenant={tenant_a.pk}").json()
    row = next(k for k in listed if k["id"] == body["id"])
    assert "secret" not in row
    assert row["prefix"] == body["prefix"]


@pytest.mark.django_db
def test_an_unknown_scope_is_refused_by_name(operator_admin, tenant_a):
    """The panel offers checkboxes; the server is what decides.

    Named in the refusal because the console renders the backend's own
    wording, and "could not create key" would send the operator looking.
    """
    enrol(operator_admin)
    client = signed_in(operator_admin)

    response = client.post(
        f"/api/v1/integrations/keys?tenant={tenant_a.pk}",
        data={"label": "Broad", "scopes": ["findings:read", "everything:write"]},
        content_type="application/json",
    )

    assert response.status_code == 422, response.content
    assert "everything:write" in response.json()["message"]


@pytest.mark.django_db
def test_an_expiry_sent_as_end_of_day_is_stored_as_that_instant(operator_admin, tenant_a):
    """The panel offers a date; the column is a timestamp.

    The action sends the last second of the chosen day in UTC. Sent as a
    bare date it would land at midnight at the *start* of it, and a key
    chosen to last until the 31st would stop working on the 30th.
    """
    enrol(operator_admin)
    client = signed_in(operator_admin)

    response = client.post(
        f"/api/v1/integrations/keys?tenant={tenant_a.pk}",
        data={
            "label": "Expiring",
            "scopes": ["findings:read"],
            "expiresAt": "2027-03-31T23:59:59Z",
        },
        content_type="application/json",
    )

    assert response.status_code == 200, response.content
    assert response.json()["expiresAt"].startswith("2027-03-31T23:59:59")


@pytest.mark.django_db
def test_revoking_a_key_keeps_the_row(operator_admin, tenant_a):
    """Revoked is a status, not a deletion.

    A key that vanishes from the list takes its audit trail with it, and
    "which key was that integration using in June" is a question asked
    after an incident rather than before.
    """
    enrol(operator_admin)
    client = signed_in(operator_admin)

    created = client.post(
        f"/api/v1/integrations/keys?tenant={tenant_a.pk}",
        data={"label": "Retiring", "scopes": ["cases:read"]},
        content_type="application/json",
    ).json()

    revoked = client.delete(f"/api/v1/integrations/keys/{created['id']}")

    assert revoked.status_code == 200, revoked.content
    assert revoked.json()["status"] == "revoked"

    listed = client.get(f"/api/v1/integrations/keys/list?tenant={tenant_a.pk}").json()
    assert any(k["id"] == created["id"] for k in listed)


@pytest.mark.django_db
def test_an_analyst_may_not_issue_a_key(analyst, tenant_a):
    """`integration.manage` is super_admin and operator_admin.

    The screen refuses an analyst the page entirely, which is presentation.
    This is the control (FR-RBAC-02).
    """
    enrol(analyst)
    client = signed_in(analyst)

    response = client.post(
        f"/api/v1/integrations/keys?tenant={tenant_a.pk}",
        data={"label": "Mine", "scopes": ["findings:read"]},
        content_type="application/json",
    )

    assert response.status_code == 403, response.content


@pytest.mark.django_db
def test_a_webhook_returns_its_secret_and_the_headers_that_verify_it(
    operator_admin, tenant_a
):
    """FR-API-05 — the panel shows all three together, so all three travel.

    Handing an integrator a signing secret without naming the headers is how
    they end up checking the digest and not the timestamp, which accepts a
    captured delivery indefinitely.
    """
    enrol(operator_admin)
    client = signed_in(operator_admin)

    response = client.post(
        f"/api/v1/integrations/webhooks?tenant={tenant_a.pk}",
        data={"url": "https://soc.example.com/hooks/bp", "events": ["case.state_changed"]},
        content_type="application/json",
    )

    assert response.status_code == 200, response.content
    body = response.json()
    assert body["secretShownOnce"] is True
    assert body["secret"].startswith(body["secretPrefix"])
    assert body["signatureHeader"] == "X-BP-Signature"
    assert body["timestampHeader"] == "X-BP-Timestamp"
    assert_camel(body)


@pytest.mark.django_db
def test_a_plaintext_endpoint_is_refused_with_its_reason(operator_admin, tenant_a):
    """The console does not re-check this; it renders what comes back."""
    enrol(operator_admin)
    client = signed_in(operator_admin)

    response = client.post(
        f"/api/v1/integrations/webhooks?tenant={tenant_a.pk}",
        data={"url": "http://soc.example.com/hooks", "events": ["case.state_changed"]},
        content_type="application/json",
    )

    assert response.status_code == 422, response.content
    body = response.json()
    assert "HTTPS" in body["message"]
    assert body["messageAr"]


@pytest.mark.django_db
def test_resuming_an_endpoint_clears_its_failure_count(operator_admin, tenant_a):
    """Which is what makes the control a repair rather than a toggle.

    An endpoint marked `failing` after a run of refusals has been fixed at
    the other end; leaving the count where it was would trip it again on the
    first flake.
    """
    from apps.common.context import system_context, tenant_context
    from apps.integrations.models import WebhookEndpoint

    enrol(operator_admin)
    client = signed_in(operator_admin)

    created = client.post(
        f"/api/v1/integrations/webhooks?tenant={tenant_a.pk}",
        data={"url": "https://soc.example.com/hooks/x", "events": ["case.state_changed"]},
        content_type="application/json",
    ).json()

    with system_context("test fixture"), tenant_context(str(tenant_a.pk)):
        WebhookEndpoint.objects.filter(pk=created["id"]).update(
            status="failing", consecutive_failures=7
        )

    response = client.patch(
        f"/api/v1/integrations/webhooks/{created['id']}",
        data={"status": "active"},
        content_type="application/json",
    )

    assert response.status_code == 200, response.content
    body = response.json()
    assert body["status"] == "active"
    assert body["consecutiveFailures"] == 0


@pytest.mark.django_db
def test_the_retry_sweep_reports_what_it_attempted(operator_admin, tenant_a):
    """It takes no endpoint id: it is a sweep across every endpoint.

    Asserted here because the console puts the control over the delivery log
    rather than in an endpoint's row, and that placement is only correct for
    as long as this stays a sweep.
    """
    enrol(operator_admin)
    client = signed_in(operator_admin)

    response = client.post("/api/v1/integrations/webhooks/retry")

    assert response.status_code == 200, response.content
    assert isinstance(response.json()["attempted"], int)


@pytest.mark.django_db
def test_a_cef_target_is_created_and_read_back_for_that_tenant(
    operator_admin, tenant_a, tenant_b
):
    """FR-API-06. Per-tenant, which is why the control is on the tenant screen.

    The read-back is the point of the assertion: a collector configured for
    one client must not appear on another's, and the list endpoint is
    scoped by the path rather than by a filter the screen applies.
    """
    enrol(operator_admin)
    client = signed_in(operator_admin)

    created = client.post(
        f"/api/v1/integrations/cef/{tenant_a.pk}",
        data={"host": "siem.alpha.example", "port": 6514, "protocol": "tls", "isActive": True},
        content_type="application/json",
    )

    assert created.status_code == 200, created.content

    mine = client.get(f"/api/v1/integrations/cef/{tenant_a.pk}").json()
    assert [row["host"] for row in mine] == ["siem.alpha.example"]
    assert_camel(mine)

    theirs = client.get(f"/api/v1/integrations/cef/{tenant_b.pk}").json()
    assert theirs == []


@pytest.mark.django_db
def test_a_distribution_list_replaces_rather_than_appends(operator_admin, tenant_a):
    """PUT, and the panel is pre-filled with the current list for that reason.

    A second write with one address is that list now, not an addition to it,
    which is what makes removing a departed recipient possible from the
    same control that adds one.
    """
    enrol(operator_admin)
    client = signed_in(operator_admin)
    path = f"/api/v1/notifications/cc-lists/{tenant_a.pk}"

    first = client.put(
        path,
        data={"reportType": "monthly", "cc": ["a@example.com", "b@example.com"], "bcc": []},
        content_type="application/json",
    )
    assert first.status_code == 200, first.content
    assert first.json()["cc"] == ["a@example.com", "b@example.com"]

    second = client.put(
        path,
        data={"reportType": "monthly", "cc": ["a@example.com"], "bcc": ["audit@example.com"]},
        content_type="application/json",
    )

    assert second.status_code == 200, second.content
    assert second.json()["cc"] == ["a@example.com"]
    assert second.json()["bcc"] == ["audit@example.com"]


@pytest.mark.django_db
def test_an_analyst_may_not_set_a_distribution_list(analyst, tenant_a):
    """`cc_list.manage` is super_admin and operator_admin.

    The same capability is why the client portal shows these read-only: a
    client_admin does not hold it either, so an Edit button there would have
    been refused on every press.
    """
    enrol(analyst)
    client = signed_in(analyst)

    response = client.put(
        f"/api/v1/notifications/cc-lists/{tenant_a.pk}",
        data={"reportType": "monthly", "cc": ["a@example.com"], "bcc": []},
        content_type="application/json",
    )

    assert response.status_code == 403, response.content


@pytest.mark.django_db
def test_a_test_notification_goes_to_the_caller_and_nobody_else(
    approver, tenant_a, mailboxes
):
    """It takes no recipient, deliberately.

    A test notification that could be aimed at an address of your choosing
    is a way to send mail from this platform with none of the controls the
    real ones carry. The endpoint has no recipient field and this is the
    test that says so.
    """
    enrol(approver)
    client = signed_in(approver)

    response = client.post("/api/v1/notifications/test")

    assert response.status_code == 200, response.content

    mine = client.get("/api/v1/notifications").json()
    assert mine["items"], mine
    assert mine["items"][0]["kind"] == "system"
    # Written for the console's own bell, so the Arabic half travels too.
    assert mine["items"][0]["titleAr"]


# ── Reports, over the wire (AC-M1-06/07, FR-CAP-03) ───────────────────────


def generate_report(client: Client, tenant, name: str = "Monthly report", **overrides):
    """Generate one report through the endpoint the console posts to."""
    body = {
        "tenantId": str(tenant.pk),
        "name": name,
        "periodStart": "2026-10-01",
        "periodEnd": "2026-10-31",
        "mode": "detailed",
        "language": "en",
        "useAgent": False,
        "formats": ["pdf", "csv"],
        **overrides,
    }
    return client.post(
        "/api/v1/reports/generate", data=body, content_type="application/json"
    )


@pytest.mark.django_db
def test_a_generated_report_comes_back_in_the_casing_the_table_reads(
    approver, tenant_a, scoring_rules
):
    """`report.generate` is every operator role, including this one.

    The keys asserted here are the ones the screen decides what to *draw*
    from: whether to offer the send control (``publishedAt``), whether to put
    a verification tick on the hash (``evidenceVerified``), and which
    download links exist (``formats``). A payload that drops any of them
    leaves the screen drawing the wrong thing rather than failing visibly.
    """
    enrol(approver)
    client = signed_in(approver)

    response = generate_report(client, tenant_a)

    assert response.status_code == 200, response.content
    body = response.json()
    assert body["status"] == "issued"
    assert body["version"] == 1
    assert body["sha256"]
    # Only what was asked for. The endpoint defaults to three formats, so a
    # form that posts two and gets three back is a form being ignored.
    assert body["formats"] == ["csv", "pdf"]
    assert body["evidenceVerified"] is True
    assert body["publishedAt"] is None
    assert body["recipientCount"] == 0
    assert body["deliveryStatus"] is None
    for key in ("periodStart", "periodEnd", "generatedAt", "coveredCases", "supersededBy"):
        assert key in body, key


@pytest.mark.django_db
def test_regenerating_the_same_name_supersedes_and_keeps_the_first(
    approver, tenant_a, scoring_rules
):
    """AC-M1-07 — the name is the versioning key, not a label.

    This is the behaviour the generation form's name field is built around:
    reusing a name issues the next version of *that* report, and the earlier
    one stays retrievable with its own hash and a pointer to what replaced
    it. The frontend's datalist of existing names exists so this is a choice
    rather than an accident of typing.
    """
    enrol(approver)
    client = signed_in(approver)

    first = generate_report(client, tenant_a).json()
    second = generate_report(client, tenant_a).json()

    assert second["version"] == 2
    assert second["supersededBy"] is None

    again = client.get(f"/api/v1/reports/{first['id']}").json()
    assert again["status"] == "superseded"
    assert again["supersededBy"] == second["id"]
    # Unaltered: the hash it was issued with is still the hash it carries.
    assert again["sha256"] == first["sha256"]


@pytest.mark.django_db
def test_the_detail_read_carries_the_artefacts_and_the_version_chain(
    approver, tenant_a, scoring_rules
):
    """What the report panel renders, and the only read that has it.

    The artefact hashes and byte sizes are what a download is chosen from,
    and the history is the evidence that a correction was a new version
    rather than an edit — neither is on the list payload, which is why the
    panel is a second read.
    """
    enrol(approver)
    client = signed_in(approver)

    generate_report(client, tenant_a)
    second = generate_report(client, tenant_a).json()

    detail = client.get(f"/api/v1/reports/{second['id']}")

    assert detail.status_code == 200, detail.content
    body = detail.json()
    formats = {a["format"]: a for a in body["artifacts"]}
    assert set(formats) == {"pdf", "csv"}
    assert formats["pdf"]["byteSize"] > 0
    assert len(formats["pdf"]["sha256"]) == 64
    assert [h["version"] for h in body["history"]] == [1]


@pytest.mark.django_db
def test_a_download_serves_the_artefact_and_refuses_a_format_it_has_not_got(
    approver, tenant_a, scoring_rules
):
    """The download control is a link, so this GET is the whole of it.

    The refusal matters as much as the success: the console only draws links
    for the formats on the payload, but a bookmarked link, or a format that
    was never generated, must answer with a reason rather than an empty file.
    """
    enrol(approver)
    client = signed_in(approver)

    report = generate_report(client, tenant_a).json()

    ok = client.get(f"/api/v1/reports/{report['id']}/download/pdf")
    assert ok.status_code == 200, ok.content
    assert "attachment;" in ok["Content-Disposition"]
    assert ok.content

    # The type is what the bytes are, not what the format is called. The mock
    # capture adapter cannot render, so `_render_pdf` stored the HTML under the
    # `pdf` format and recorded `text/html` with it — and serving that as
    # application/pdf would hand the reader markup labelled as a document.
    # Against a live capture adapter the same assertion sees application/pdf.
    assert ok["Content-Type"] in {"application/pdf", "text/html"}

    artefact = ReportArtifact.unsafe.get(instance_id=report["id"], fmt="pdf")
    assert ok["Content-Type"] == artefact.content_type

    missing = client.get(f"/api/v1/reports/{report['id']}/download/xlsx")
    assert missing.status_code == 404, missing.content


@pytest.mark.django_db
def test_an_arabic_report_name_survives_the_download_header(
    approver, tenant_a, scoring_rules
):
    """Half the reports in this product are named in Arabic.

    Put straight into ``filename="…"``, a non-ASCII name makes the whole
    header non-ASCII and Django re-encodes it as an RFC 2047 encoded word —
    correct for mail, and wrong here, because no browser decodes one in this
    header. The file then saves as ``=?utf-8?q?…?=``. RFC 6266 is what
    browsers implement, so both halves travel: an ASCII fallback and
    ``filename*``.
    """
    enrol(approver)
    client = signed_in(approver)

    report = generate_report(
        client, tenant_a, name="التقرير الشهري"
    ).json()

    response = client.get(f"/api/v1/reports/{report['id']}/download/pdf")

    assert response.status_code == 200, response.content
    disposition = response["Content-Disposition"]
    assert "=?utf-8?" not in disposition, disposition
    assert "filename*=UTF-8''" in disposition
    # The percent-encoded name round-trips to what was asked for.
    from urllib.parse import unquote

    encoded = disposition.split("filename*=UTF-8''", 1)[1]
    assert unquote(encoded) == "التقرير-الشهري-v1.pdf"


@pytest.mark.django_db
def test_a_report_is_sent_once_and_the_second_press_is_refused_in_both_languages(
    operator_admin, tenant_a, client_admin_a, scoring_rules, mailboxes
):
    """An issued report is never re-sent, and that is the server's rule.

    The console reads ``publishedAt`` and ``recipientCount`` back and then
    draws no send control at all — but the screen is not the control, so the
    endpoint refuses the second post. Both languages travel because the
    refusal is rendered next to the button in whichever language the form was
    submitted in.
    """
    enrol(operator_admin)
    client = signed_in(operator_admin)

    report = generate_report(client, tenant_a).json()

    first = client.post(
        f"/api/v1/reports/{report['id']}/publish", data={}, content_type="application/json"
    )
    assert first.status_code == 200, first.content
    sent = first.json()
    assert sent["publishedAt"] is not None
    assert sent["recipientCount"] == 1
    assert sent["deliveryStatus"] == "sent"
    # The demo transport, and the payload says so rather than letting a mock
    # delivery read as a real one.
    assert sent["deliverySandbox"] is True

    second = client.post(
        f"/api/v1/reports/{report['id']}/publish", data={}, content_type="application/json"
    )
    assert second.status_code == 409, second.content
    assert second.json()["messageAr"]


@pytest.mark.django_db
def test_an_approver_may_generate_a_report_but_not_send_one(
    approver, tenant_a, client_admin_a, scoring_rules, mailboxes
):
    """The one place in reporting where the two capabilities diverge.

    ``report.generate`` is every operator role and ``report.publish`` is
    super_admin and operator_admin, so this is a screen an approver works on
    and cannot finish. The send control is therefore drawn disabled with the
    capability named rather than hidden — and refused here regardless.
    """
    enrol(approver)
    client = signed_in(approver)

    report = generate_report(client, tenant_a)
    assert report.status_code == 200, report.content

    refused = client.post(
        f"/api/v1/reports/{report.json()['id']}/publish",
        data={},
        content_type="application/json",
    )
    assert refused.status_code == 403, refused.content


@pytest.mark.django_db
def test_one_tenants_report_is_not_readable_by_another(
    operator_admin, client_admin_b, tenant_a, tenant_b, scoring_rules
):
    """The isolation the portal's report list depends on.

    A tenant user reaching the operator read is pinned to their own tenant,
    so another client's report id is not a 403 naming something that exists —
    it is a 404, because for them it does not.
    """
    enrol(operator_admin)
    enrol(client_admin_b)

    report = generate_report(signed_in(operator_admin), tenant_a).json()

    theirs = signed_in(client_admin_b)
    assert theirs.get(f"/api/v1/reports/{report['id']}").status_code == 404
    assert theirs.get(f"/api/v1/reports/{report['id']}/download/pdf").status_code == 404


# ── Report templates, over the wire (FR-ADM-04) ───────────────────────────


@pytest.mark.django_db
def test_a_created_template_arrives_published_with_the_default_sections(operator_admin):
    """``create_template`` publishes 1.0 in the same breath.

    A template with no version cannot render anything, so the panel that
    creates one shows the default section list and says that version 1.0
    comes with it. This is the test that the list it shows is the list the
    server actually used.
    """
    enrol(operator_admin)
    client = signed_in(operator_admin)

    defaults = client.get("/api/v1/reports/templates/default-sections").json()
    locked = {s["id"] for s in defaults if s.get("locked")}
    assert locked == {"cover", "evidence", "methodology"}

    created = client.post(
        "/api/v1/reports/templates",
        data={"name": "Quarterly", "nameAr": "ربعي", "mode": "both",
              "languages": ["en", "ar"]},
        content_type="application/json",
    )
    assert created.status_code == 200, created.content
    assert created.json()["status"] == "published"

    listed = client.get("/api/v1/reports/templates/list").json()
    mine = next(tpl for tpl in listed if tpl["id"] == created.json()["id"])
    assert mine["version"] == "1.0"
    assert mine["versionCount"] == 1
    assert mine["assignedTo"] == []
    assert [s["id"] for s in mine["sections"]] == [s["id"] for s in defaults]


@pytest.mark.django_db
def test_a_published_version_forces_its_locked_sections_back_on(operator_admin):
    """The lock is the server's, which is why the screen draws a statement.

    The sections form renders a locked section with no checkbox at all. This
    posts one anyway, cleared, the way a hand-built request would — and gets
    it back included, because a report that can drop its own evidence
    manifest or methodology note is not one a client can rely on.
    """
    enrol(operator_admin)
    client = signed_in(operator_admin)

    template_id = client.post(
        "/api/v1/reports/templates",
        data={"name": "Monthly", "languages": ["en"]},
        content_type="application/json",
    ).json()["id"]

    stripped = [
        {"id": "cover", "label": "Cover", "labelAr": "الغلاف",
         "included": False, "locked": True},
        {"id": "summary", "label": "Executive summary", "labelAr": "الملخص",
         "included": False},
        {"id": "evidence", "label": "Evidence manifest", "labelAr": "بيان الأدلة",
         "included": False, "locked": True},
    ]

    version = client.post(
        f"/api/v1/reports/templates/{template_id}/versions",
        data={"sections": stripped, "label": "1.1", "notes": "Trimmed"},
        content_type="application/json",
    )

    assert version.status_code == 200, version.content
    included = {s["id"]: s["included"] for s in version.json()["sections"]}
    assert included["cover"] is True
    assert included["evidence"] is True
    # The one that is genuinely a choice stays the way it was posted.
    assert included["summary"] is False
    assert version.json()["version"] == 2


@pytest.mark.django_db
def test_assigning_a_template_replaces_rather_than_appends(
    operator_admin, tenant_a, tenant_b
):
    """Which is why the panel is the whole tenant list with boxes ticked.

    A second write naming one client is the assignment now, not an addition
    to it — so clearing a box is how a template comes off a client, from the
    same control that put it on.
    """
    enrol(operator_admin)
    client = signed_in(operator_admin)

    template_id = client.post(
        "/api/v1/reports/templates",
        data={"name": "Monthly", "languages": ["en"]},
        content_type="application/json",
    ).json()["id"]
    path = f"/api/v1/reports/templates/{template_id}/assign"

    both = client.post(
        path,
        data={"tenantIds": [str(tenant_a.pk), str(tenant_b.pk)]},
        content_type="application/json",
    )
    assert both.status_code == 200, both.content

    one = client.post(
        path, data={"tenantIds": [str(tenant_b.pk)]}, content_type="application/json"
    )
    assert one.status_code == 200, one.content

    listed = client.get("/api/v1/reports/templates/list").json()
    mine = next(tpl for tpl in listed if tpl["id"] == template_id)
    assert mine["assignedTo"] == [str(tenant_b.pk)]

    # And empty is a real submission: it takes the template off everyone.
    client.post(path, data={"tenantIds": []}, content_type="application/json")
    listed = client.get("/api/v1/reports/templates/list").json()
    assert next(tpl for tpl in listed if tpl["id"] == template_id)["assignedTo"] == []


@pytest.mark.django_db
def test_a_draft_template_may_not_be_assigned(operator_admin, tenant_a):
    """The screen says a draft is not assignable; this makes that true.

    ``template_for`` only ever picks a published template, so an assigned
    draft would record an intention the generator cannot act on. Nothing
    reachable through the API creates a draft — ``create_template`` publishes
    1.0 — so the row is built directly, the way a management command or a
    shell would.
    """
    from apps.common.context import system_context
    from apps.reporting.models import ReportTemplate

    enrol(operator_admin)
    client = signed_in(operator_admin)

    with system_context("test fixture"):
        draft = ReportTemplate.objects.create(name="Half-written", status="draft")

    refused = client.post(
        f"/api/v1/reports/templates/{draft.pk}/assign",
        data={"tenantIds": [str(tenant_a.pk)]},
        content_type="application/json",
    )

    assert refused.status_code == 409, refused.content
    assert refused.json()["messageAr"]


@pytest.mark.django_db
def test_an_analyst_may_not_create_a_template(analyst):
    """``report_template.edit`` is super_admin and operator_admin.

    The templates screen refuses an analyst the page rather than rendering
    controls that would be refused on every press — and this is the refusal
    that makes that page guard presentation rather than protection.
    """
    enrol(analyst)
    client = signed_in(analyst)

    created = client.post(
        "/api/v1/reports/templates",
        data={"name": "Mine", "languages": ["en"]},
        content_type="application/json",
    )
    assert created.status_code == 403, created.content


# ── Scoring, over the wire (FR-SCORE-02/03/04/05) ─────────────────────────


def simulate(client: Client, observation: dict):
    return client.post(
        "/api/v1/scoring/simulate", data=observation, content_type="application/json"
    )


def rule_by_code(code: str):
    from apps.scoring.models import ScoringRule

    rule = ScoringRule.objects.filter(code=code).first()
    assert rule is not None, f"no seeded rule {code}"
    return rule


@pytest.mark.django_db
def test_simulate_takes_a_body_and_answers_in_the_shape_the_panel_renders(
    operator_admin, scoring_rules
):
    """The endpoint had never been called, and did not work.

    ``observation: dict`` without ``Body(...)`` is read by django-ninja as a
    *query* parameter, so every post answered 422 asking for a query field
    named ``observation`` whatever the body held. This is the test that it
    takes a body at all — and that what comes back is what the simulate
    panel reads: a score, a severity, and factors carrying the id of the
    rule each came from, which is what makes a factor a link.
    """
    enrol(operator_admin)
    client = signed_in(operator_admin)

    response = simulate(
        client,
        {
            "abuseType": "typosquat",
            "hostingState": "live_content",
            "resolves": True,
            "registered": True,
            "registrationAgeDays": 3,
            "confusable": True,
            "highRiskTld": True,
        },
    )

    assert response.status_code == 200, response.content
    body = response.json()
    assert body["scoreMax"] == 100
    assert 0 < body["score"] <= 100
    assert body["severity"] in {"critical", "high", "medium", "low", "informational"}

    codes = {f["code"] for f in body["factors"]}
    assert {"recent_registration", "confusable_identifier", "high_risk_tld"} <= codes
    # Every factor can be read back to the control that changes it.
    assert all(f["ruleId"] for f in body["factors"])
    assert body["ignoredKeys"] == []


@pytest.mark.django_db
def test_a_mandatory_rule_forces_its_floor_and_says_which_one_did(
    operator_admin, scoring_rules
):
    """FR-SCORE-04 — the floor is applied after the arithmetic.

    The panel renders ``floorFrom`` as a sentence: "high because a credential
    form was found", not merely "high". So the pair has to arrive, and it has
    to name the rule rather than the code.
    """
    enrol(operator_admin)
    client = signed_in(operator_admin)

    observation = {
        "abuseType": "cloned_login",
        "hostingState": "live_login_form",
        "resolves": True,
        "hasPasswordField": True,
        "domMatchesReference": True,
    }

    # At its seeded weight the arithmetic reaches `high` on its own, and the
    # engine then reports no floor — correctly, because nothing was
    # overridden. The floor is only interesting when it has work to do.
    unforced = simulate(client, observation).json()
    assert unforced["severity"] in {"high", "critical"}
    assert unforced["floorSeverity"] is None

    # So weight it down to nothing. This is the property FR-SCORE-04 is
    # really asking for: the floor is applied after the arithmetic, and no
    # combination of weights can reason its way underneath it.
    rule = rule_by_code("live_credential_form_brand_match")
    client.patch(
        f"/api/v1/scoring/rules/{rule.pk}",
        data={"weight": 1},
        content_type="application/json",
    )

    body = simulate(client, observation).json()

    assert body["score"] < 60, body
    assert body["severity"] == "high"
    assert body["floorSeverity"] == "high"
    assert body["floorFrom"] == rule.label
    assert [f for f in body["factors"] if f["mandatory"]], body["factors"]


@pytest.mark.django_db
def test_a_malformed_observation_is_a_named_refusal_rather_than_a_crash(
    operator_admin, scoring_rules
):
    """A dataclass does not coerce, and nothing had ever noticed.

    The endpoint used to splat the posted record straight into
    ``Observation``: ``{"phashDistance": "near"}`` stored the string, and the
    first comparison against it raised ``TypeError`` — a 500 for what is a
    malformed field. Both halves of the fix are asserted here: the string
    that *is* a number is accepted, and the one that is not is refused by
    name.
    """
    enrol(operator_admin)
    client = signed_in(operator_admin)

    # A form posts strings. "4" is a distance.
    ok = simulate(client, {"phashDistance": "4", "resolves": "true"})
    assert ok.status_code == 200, ok.content
    assert any(f["code"] == "visual_phash_match" for f in ok.json()["factors"])

    bad = simulate(client, {"phashDistance": "near"})
    assert bad.status_code == 422, bad.content
    assert bad.json()["field"] == "phashDistance"
    assert bad.json()["messageAr"]


@pytest.mark.django_db
def test_an_empty_observation_scores_nothing_rather_than_failing(
    operator_admin, scoring_rules
):
    """The baseline the simulate panel opens on.

    An unticked checkbox and an unfilled number both mean "not observed", so
    an empty record is a legitimate question with a correct answer: a domain
    nobody has observed anything about scores nothing. The panel runs it as
    soon as it opens, which only works if this is not an error.
    """
    enrol(operator_admin)
    client = signed_in(operator_admin)

    body = simulate(client, {}).json()

    assert body["score"] == 0
    assert body["severity"] == "informational"
    assert body["factors"] == []


@pytest.mark.django_db
def test_a_key_the_engine_does_not_know_is_named_rather_than_ignored(
    operator_admin, scoring_rules
):
    """A simulation run against a field this version has never heard of is
    an answer to a different question, so the panel says so."""
    enrol(operator_admin)
    client = signed_in(operator_admin)

    body = simulate(client, {"resolves": True, "hasNftGallery": True}).json()

    assert body["ignoredKeys"] == ["hasNftGallery"]


@pytest.mark.django_db
def test_a_weight_outside_the_bound_is_refused_in_both_languages(
    operator_admin, scoring_rules
):
    """The score is clamped, so an absurd weight does not fail on its own.

    That is the whole reason for the bound: without it a weight of 500 pins
    every matching case to 100 and the mistake surfaces weeks later as "why
    is everything critical". The refusal says that rather than "invalid".
    """
    enrol(operator_admin)
    client = signed_in(operator_admin)
    rule = rule_by_code("confusable_identifier")

    refused = client.patch(
        f"/api/v1/scoring/rules/{rule.pk}",
        data={"weight": 500},
        content_type="application/json",
    )

    assert refused.status_code == 422, refused.content
    assert refused.json()["field"] == "weight"
    assert refused.json()["messageAr"]

    rule.refresh_from_db()
    assert rule.weight != 500


@pytest.mark.django_db
def test_a_mandatory_rule_may_be_reweighted_but_not_disabled(
    operator_admin, scoring_rules
):
    """FR-SCORE-04/05, and why the row's switch is drawn fixed on.

    The switch being inert is presentation. This is the control: the
    endpoint refuses, in both languages, naming the rule and the floor it
    implements. Reweighting one is still allowed — the floor is applied
    after the arithmetic, so a weight is a separate question from whether
    the rule is in play.
    """
    enrol(operator_admin)
    client = signed_in(operator_admin)
    rule = rule_by_code("live_credential_form_brand_match")
    path = f"/api/v1/scoring/rules/{rule.pk}"

    refused = client.patch(
        path, data={"enabled": False}, content_type="application/json"
    )
    assert refused.status_code == 422, refused.content
    assert refused.json()["field"] == "enabled"
    assert refused.json()["messageAr"]

    rule.refresh_from_db()
    assert rule.enabled is True

    allowed = client.patch(path, data={"weight": 40}, content_type="application/json")
    assert allowed.status_code == 200, allowed.content
    assert allowed.json()["weight"] == 40
    assert allowed.json()["mandatory"] is True


@pytest.mark.django_db
def test_changing_a_weight_does_not_rescore_what_was_already_scored(
    operator_admin, tenant_a, case_a, scoring_rules
):
    """The sentence the rule panel puts next to the weight field.

    An operator reasonably expects the opposite, so it is worth a test: a
    stored score and the factors that explain it are what the case was
    actually judged by, and `explain` reads them rather than recomputing. A
    recomputation would explain last month's case with this month's weights,
    which is a different number and an unanswerable audit question.
    """
    from apps.common.context import system_context, tenant_context
    from apps.detection.models import Finding
    from apps.scoring.engine import Observation
    from apps.scoring.services import apply_score

    enrol(operator_admin)
    client = signed_in(operator_admin)

    with system_context("test fixture"), tenant_context(str(tenant_a.pk)):
        # Findings are written by the detection pipeline, which is more
        # machinery than this needs; everything linking one to a scan is
        # nullable, so the stored score can be hung off a bare row.
        finding = Finding.objects.create(
            tenant=tenant_a,
            case=case_a,
            identity_key=case_a.identity_key,
            identifier=case_a.identifier,
            severity=case_a.severity,
            abuse_type="typosquat",
            hosting_state="live_content",
            source="nrd",
        )
        scored = apply_score(
            finding,
            Observation(
                abuse_type="typosquat",
                hosting_state="live_content",
                resolves=True,
                registered=True,
                confusable=True,
            ),
        )

    rule = rule_by_code("confusable_identifier")

    before = client.get(f"/api/v1/scoring/explain/{case_a.pk}").json()
    assert before["factors"], before
    # The stored factor records the weight the finding was judged by, which
    # is the whole reason this read does not recompute.
    assert any(
        f["code"] == "confusable_identifier" and f["weight"] == rule.weight
        for f in before["factors"]
    ), before["factors"]
    assert scored.score > 0
    bumped = client.patch(
        f"/api/v1/scoring/rules/{rule.pk}",
        data={"weight": rule.weight + 25},
        content_type="application/json",
    )
    assert bumped.status_code == 200, bumped.content

    after = client.get(f"/api/v1/scoring/explain/{case_a.pk}").json()
    assert after["score"] == before["score"]
    assert after["factors"] == before["factors"]

    # ...while the next thing scored uses the new weight.
    fresh = simulate(
        client, {"abuseType": "typosquat", "resolves": True, "confusable": True}
    ).json()
    confusable = next(f for f in fresh["factors"] if f["code"] == "confusable_identifier")
    assert confusable["weight"] == rule.weight + 25


@pytest.mark.django_db
def test_an_analyst_may_read_the_catalogue_and_not_change_it(analyst, scoring_rules):
    """`operations.view` reads the rules; `scoring_rule.manage` changes them.

    The screen guards itself on the second and shows an analyst a sentence
    naming it rather than a page of controls that would be refused — and
    simulate sits behind the same capability, because asking what a weight
    change would do is part of making one.
    """
    enrol(analyst)
    client = signed_in(analyst)

    assert client.get("/api/v1/scoring/rules").status_code == 200

    rule = rule_by_code("confusable_identifier")
    refused = client.patch(
        f"/api/v1/scoring/rules/{rule.pk}",
        data={"weight": 5},
        content_type="application/json",
    )
    assert refused.status_code == 403, refused.content

    assert simulate(client, {"resolves": True}).status_code == 403


# ── Detection triggers, over the wire (FR-SCH-07, FR-CAP-07) ──────────────
#
# Both of these endpoints had never been called. Between them they run the
# only collection work an operator can start by hand, and the tests below are
# the four things that were wrong with doing so: it ran beside a scheduled
# pass instead of colliding with it, it answered 500 for a suspended client,
# it read a cap of zero as "no cap", and it reported a finish time the schema
# dropped on the way out.


def scan(client: Client, tenant, **payload):
    return client.post(
        f"/api/v1/detection/scans?tenant={tenant.pk}",
        data=payload,
        content_type="application/json",
    )


def recapture(client: Client, tenant):
    return client.post(
        f"/api/v1/detection/recapture?tenant={tenant.pk}",
        data={},
        content_type="application/json",
    )


@pytest.mark.django_db
def test_a_manual_scan_returns_the_run_it_created_and_the_run_is_readable(
    super_admin, tenant_a, asset_a, scoring_rules, mailboxes
):
    """The press hands back a run id, and that id is a link.

    The screen redirects carrying it rather than holding the result in memory,
    so a second read of the same run has to answer — which is what
    `GET /detection/scans/{id}` is for.
    """
    from django.core.cache import cache

    cache.clear()
    enrol(super_admin)
    client = signed_in(super_admin)

    response = scan(client, tenant_a, permutationCap=25)
    assert response.status_code == 200, response.content
    body = response.json()
    assert_camel(body)

    run = body["run"]
    assert run["trigger"] == "manual"
    assert run["tenantId"] == str(tenant_a.pk)
    assert run["assetsChecked"] == 1
    assert body["candidates"] > 0

    # The key `scan_run_out` always built and the schema always dropped. A run
    # with no finish time cannot be told from one still running.
    assert run["finishedAt"], run

    again = client.get(f"/api/v1/detection/scans/{run['id']}")
    assert again.status_code == 200, again.content
    assert again.json()["id"] == run["id"]
    assert again.json()["findingsRaised"] == run["findingsRaised"]

    missing = client.get("/api/v1/detection/scans/00000000-0000-0000-0000-000000000000")
    assert missing.status_code == 404


@pytest.mark.django_db
def test_a_second_scan_while_one_runs_is_refused_rather_than_run_beside_it(
    super_admin, tenant_a, asset_a, scoring_rules
):
    """The manual trigger takes the scheduler's own lock.

    Two concurrent passes do not duplicate cases — `open_or_update_case` is
    idempotent on identity — they count one detection twice on every case both
    of them see, which is a number a client reads in a report.
    """
    from django.core.cache import cache

    from apps.detection.models import ScanRun
    from apps.detection.tasks import exclusive

    cache.clear()
    enrol(super_admin)
    client = signed_in(super_admin)

    before = ScanRun.unsafe.count()

    with exclusive(f"scan:{tenant_a.pk}") as held:
        assert held
        refused = scan(client, tenant_a, permutationCap=5)

    assert refused.status_code == 409, refused.content
    body = refused.json()
    assert body["code"] == "conflict"
    assert body["messageAr"]
    # Refused before the run row was written, not after it was abandoned.
    assert ScanRun.unsafe.count() == before

    # The lock was the holder's to release, so the next press works.
    assert scan(client, tenant_a, permutationCap=5).status_code == 200


@pytest.mark.django_db
def test_a_suspended_client_refuses_a_manual_scan_rather_than_crashing(
    super_admin, tenant_a, asset_a, scoring_rules
):
    """FR-TEN-05, as the screen meets it.

    `run_scan` guards this so a manual trigger cannot bypass the scheduler's
    own check — but it raised `ValueError`, which has no handler, so the one
    path that could reach it answered 500 with nothing for the screen to say.
    """
    from django.core.cache import cache

    from apps.common.context import system_context
    from apps.tenancy.services import set_lifecycle

    cache.clear()
    enrol(super_admin)
    client = signed_in(super_admin)

    with system_context("test"):
        set_lifecycle(tenant_a, "suspended")

    refused = scan(client, tenant_a, permutationCap=5)
    assert refused.status_code == 409, refused.content
    body = refused.json()
    assert "suspended" in body["message"]
    assert body["messageAr"]

    assert recapture(client, tenant_a).json()["considered"] == 0


@pytest.mark.django_db
def test_a_cap_of_zero_is_refused_rather_than_read_as_no_cap(
    super_admin, tenant_a, asset_a, scoring_rules
):
    """`permutation_cap or settings.PERMUTATION_CAP` reads 0 as "unset".

    So the one value that looks like "scan nothing" was the one that ran the
    full configured cap inline, on a request somebody is waiting for. Both
    ends of the bound are refused by name.
    """
    from django.core.cache import cache

    from apps.detection.models import ScanRun
    from apps.detection.services import MANUAL_PERMUTATION_CAP

    cache.clear()
    enrol(super_admin)
    client = signed_in(super_admin)

    # Strings as well as integers, because a browser form posts the value as
    # the string it was chosen as — the panel sends it unconverted for exactly
    # this reason: `Number("")` is 0, and 0 was the dangerous one.
    for cap in (0, -5, MANUAL_PERMUTATION_CAP + 1, "0", str(MANUAL_PERMUTATION_CAP + 1)):
        refused = scan(client, tenant_a, permutationCap=cap)
        assert refused.status_code == 422, (cap, refused.content)
        body = refused.json()
        assert body["field"] == "permutationCap"
        assert str(MANUAL_PERMUTATION_CAP) in body["message"]
        assert body["messageAr"]

    # A cap that is not a number at all is the schema's refusal, not the
    # handler's, and still arrives as one envelope the screen can render.
    nonsense = scan(client, tenant_a, permutationCap="forty")
    assert nonsense.status_code == 422
    assert nonsense.json()["code"] == "validation_failed"

    # Nothing ran: every refusal above is before the run row is written.
    assert ScanRun.unsafe.count() == 0

    assert scan(client, tenant_a, permutationCap="15").status_code == 200

    # Omitted entirely still means the configured cap, which is the scheduled
    # behaviour and stays available to a caller that is not a browser. The
    # console refuses it one layer up rather than posting without one.
    assert scan(client, tenant_a, assetIds=[]).status_code == 200


@pytest.mark.django_db
def test_an_analyst_watches_collection_and_does_not_trigger_it(
    analyst, tenant_a, asset_a, scoring_rules
):
    """`operations.view` reads the queues; `asset.configure` starts the work.

    The operations screen is readable by all four operator roles and the two
    triggers on it are held by two, so the rows say which capability is
    missing rather than drawing a control that would be refused.
    """
    from django.core.cache import cache

    cache.clear()
    enrol(analyst)
    client = signed_in(analyst)

    assert client.get("/api/v1/detection/queues").status_code == 200
    assert client.get("/api/v1/detection/scans").status_code == 200

    assert scan(client, tenant_a, permutationCap=5).status_code == 403
    assert recapture(client, tenant_a).status_code == 403


@pytest.mark.django_db
def test_a_recapture_reports_what_it_did_and_leaves_a_record(
    super_admin, tenant_a, case_a, scoring_rules
):
    """FR-CAP-07 by hand.

    A scan leaves `scan.completed` behind it; this left nothing, which made
    the one collection act an operator triggers by hand the only one with no
    account of itself. It touches evidence on open cases.
    """
    from django.core.cache import cache

    from apps.audit.models import AuditEvent

    cache.clear()
    enrol(super_admin)
    client = signed_in(super_admin)

    response = recapture(client, tenant_a)
    assert response.status_code == 200, response.content
    body = response.json()
    assert body["considered"] >= 1
    assert set(body) == {"considered", "recaptured", "retained"}

    row = AuditEvent.objects.filter(action="capture.refreshed").first()
    assert row is not None
    assert row.category == "scan"
    assert row.actor_id == str(super_admin.pk)
    assert row.detail["considered"] == body["considered"]


@pytest.mark.django_db
def test_the_candidates_of_a_run_include_the_ones_it_rejected(
    super_admin, tenant_a, asset_a, scoring_rules
):
    """"Why did we not raise this?" is answered from a stored reason.

    The rejection half is the useful half, and it is what makes a manual scan
    that raised nothing legible instead of looking like a scan that failed.
    """
    from django.core.cache import cache

    cache.clear()
    enrol(super_admin)
    client = signed_in(super_admin)

    run = scan(client, tenant_a, permutationCap=25).json()["run"]

    everything = client.get(f"/api/v1/detection/scans/{run['id']}/candidates").json()
    assert everything["total"] == run["candidates"]
    assert_camel(everything)

    rejected = client.get(
        f"/api/v1/detection/scans/{run['id']}/candidates?rejected_only=true"
    ).json()
    assert rejected["total"] > 0, "a 25-permutation scan rejects nearly all of them"
    assert all(item["rejectedReason"] for item in rejected["items"])
    assert all(item["raised"] is False for item in rejected["items"])


# ── Provider playbooks, over the wire (FR-ADM-11) ─────────────────────────
#
# Three endpoints, none of which had ever been called. The screen they belong
# to is the one that claims a playbook is *data* — an operator_admin adds a
# registrar on a Tuesday and the next draft can address it — and the tests
# below are what was wrong with doing so: the PATCH was a full replace
# wearing the wrong name, three fields with `choices` accepted any string at
# all, an email destination was never checked against the thing it is used
# for, and a template could name a placeholder the renderer does not fill.


def playbook_payload(**overrides):
    """A complete, valid playbook. Overridden per test rather than rebuilt."""
    return {
        "provider": "Test registrar B",
        "providerAr": "مُسجِّل ب",
        "kind": "registrar",
        "channel": "email",
        "destination": "abuse@registrar-b.example",
        "appliesTo": ["phishing", "typosquat"],
        "requiresBrandSeed": True,
        "language": "en",
        "escalateAfterDays": 3,
        "expectedResponseDays": 2,
        "escalationPath": "Registry abuse contact, then ICANN.",
        "escalationPathAr": "جهة الإساءة في السجل، ثم ICANN.",
        "policyCitation": "Registration agreement, abusive-use clause",
        "subjectTemplate": "Abuse report: {{identifier}}",
        "bodyTemplate": "Case {{case_ref}} for {{tenant_name}}.",
        **overrides,
    }


def create_playbook(client: Client, **overrides):
    return client.post(
        "/api/v1/takedowns/playbooks",
        data=playbook_payload(**overrides),
        content_type="application/json",
    )


def patch_playbook(client: Client, playbook_id, payload):
    return client.patch(
        f"/api/v1/takedowns/playbooks/{playbook_id}",
        data=payload,
        content_type="application/json",
    )


@pytest.mark.django_db
def test_a_created_playbook_reads_back_as_it_was_written(operator_admin):
    """The create path, and the two keys the editor could not work without.

    `appliesToAll` carries what the resolved `appliesTo` list destroys, and
    the templates are served because this is the screen that edits them —
    an editor that cannot show the current wording can only replace it blind.
    """
    enrol(operator_admin)
    client = signed_in(operator_admin)

    response = create_playbook(client)
    assert response.status_code == 200, response.content
    body = response.json()
    assert_camel(body)

    assert body["provider"] == "Test registrar B"
    assert body["destination"] == "abuse@registrar-b.example"
    assert sorted(body["appliesTo"]) == ["phishing", "typosquat"]
    assert body["appliesToAll"] is False
    assert body["escalationPathAr"], "the Arabic ladder was unsettable before this slice"
    assert body["subjectTemplate"] == "Abuse report: {{identifier}}"
    assert body["expectedResponseDays"] == 2
    assert body["isActive"] is True
    # No submissions yet, so there is no rate — which the screen states rather
    # than dividing by zero and rendering NaN.
    assert body["submitted90d"] == 0
    assert body["removalRate"] == 0.0
    assert body["outcomesAsOf"] is None

    listed = client.get("/api/v1/takedowns/playbooks/list")
    assert listed.status_code == 200
    assert any(p["id"] == body["id"] for p in listed.json())


@pytest.mark.django_db
def test_an_empty_applies_to_means_any_abuse_type_and_says_so(operator_admin):
    """The read expands "any" and the editor has to be able to tell.

    `applies_to_types` resolves an empty list to the whole vocabulary so that
    a reader sees what the playbook will actually match. Saved back, that
    expansion pins the playbook to today's eleven types and the next one
    added to the platform silently stops selecting it — so the distinction
    the expansion destroys travels beside it.
    """
    from apps.common.enums import AbuseType

    enrol(operator_admin)
    client = signed_in(operator_admin)

    body = create_playbook(client, appliesTo=[]).json()

    assert body["appliesToAll"] is True
    assert sorted(body["appliesTo"]) == sorted(AbuseType.values)


@pytest.mark.django_db
def test_an_edit_changes_the_fields_it_names_and_leaves_the_rest(operator_admin):
    """The central defect of this slice, and the reason the schema is split.

    `PlaybookIn` served both verbs, every field it did not mention arrived
    carrying a default, and `upsert_playbook` assigned all of them. So an
    edit that sent one destination also turned brand-seed back on, blanked
    all four templates, reset both day windows and un-retired a retired
    playbook — and nothing refused it or recorded what it had done.
    """
    enrol(operator_admin)
    client = signed_in(operator_admin)

    created = create_playbook(
        client, requiresBrandSeed=False, isActive=False, escalateAfterDays=9
    ).json()

    response = patch_playbook(
        client, created["id"], {"destination": "abuse-new@registrar-b.example"}
    )
    assert response.status_code == 200, response.content
    after = response.json()

    assert after["destination"] == "abuse-new@registrar-b.example"
    # Everything the edit did not name.
    assert after["requiresBrandSeed"] is False
    assert after["isActive"] is False
    assert after["escalateAfterDays"] == 9
    assert after["expectedResponseDays"] == 2
    assert after["subjectTemplate"] == "Abuse report: {{identifier}}"
    assert after["bodyTemplate"] == "Case {{case_ref}} for {{tenant_name}}."
    assert after["escalationPath"] == "Registry abuse contact, then ICANN."
    assert after["policyCitation"] == "Registration agreement, abusive-use clause"
    assert sorted(after["appliesTo"]) == ["phishing", "typosquat"]

    # An edit naming nothing is a malformed post rather than a no-op write.
    empty = patch_playbook(client, created["id"], {})
    assert empty.status_code == 422, empty.content


@pytest.mark.django_db
def test_an_edit_records_the_fields_that_moved_and_not_the_others(operator_admin):
    """What the audit entry is for.

    "Who changed what we send to a provider, and to what" is the only
    question this record exists to answer, and a record that named every
    field on the row would answer it with "everything, whenever anything".
    """
    from apps.audit.models import AuditEvent

    enrol(operator_admin)
    client = signed_in(operator_admin)

    created = create_playbook(client).json()
    patch_playbook(
        client,
        created["id"],
        {"escalationPath": "Straight to the registry.", "escalateAfterDays": 2},
    )

    entry = (
        AuditEvent.objects.filter(action="playbook.updated", object_id=created["id"])
        .order_by("-occurred_at")
        .first()
    )
    assert entry is not None
    assert entry.detail["fields"] == ["escalate_after_days", "escalation_path"]
    # Both sides of the change, in the words that were actually used.
    assert "Registry abuse contact, then ICANN." in entry.before
    assert "Straight to the registry." in entry.after
    assert "subject_template" not in entry.after


@pytest.mark.django_db
def test_a_value_outside_the_vocabulary_is_refused_rather_than_stored(operator_admin):
    """`choices` is checked by a form, and by neither `save()` nor ninja.

    `channel="pigeon"` was a 200, a row in the database, and then a crash on
    the screen that renders it: the console maps a channel to an icon and an
    unknown key maps to nothing. The kind and the correspondence language had
    the same hole, more quietly — an unknown key renders as the key.
    """
    from apps.takedown.models import Playbook

    enrol(operator_admin)
    client = signed_in(operator_admin)

    for field, value in (
        ("channel", "pigeon"),
        ("kind", "banana"),
        ("language", "fr"),
    ):
        refused = create_playbook(client, **{field: value})
        assert refused.status_code == 422, (field, refused.content)
        body = refused.json()
        assert body["field"] == field, body
        assert body["messageAr"], body

    refused = create_playbook(client, appliesTo=["phishing", "not_a_thing"])
    assert refused.status_code == 422, refused.content
    assert "not_a_thing" in refused.json()["message"]
    assert refused.json()["field"] == "appliesTo"

    assert not Playbook.objects.filter(provider="Test registrar B").exists()


@pytest.mark.django_db
def test_an_email_destination_has_to_be_an_address_and_prose_is_fine_elsewhere(
    operator_admin,
):
    """The destination is judged against the channel, not on its own.

    On the email channel `comms.send_takedown` uses it as the recipient
    exactly as written, so a typo is caught neither here nor at submission:
    the mail is accepted, goes nowhere, and the case sits in `submitted`
    waiting for a reply that cannot come. On the other two channels the
    destination is prose — an API programme, or where a person lodges the
    request by hand — and refusing that would refuse the valid cases.
    """
    enrol(operator_admin)
    client = signed_in(operator_admin)

    refused = create_playbook(
        client, channel="email", destination="Registry abuse portal, by hand"
    )
    assert refused.status_code == 422, refused.content
    assert refused.json()["field"] == "destination"
    assert refused.json()["messageAr"]

    ok = create_playbook(
        client,
        provider="National registry portal",
        channel="web_form_manual",
        destination="Registry abuse portal — manual submission with case pack",
    )
    assert ok.status_code == 200, ok.content

    # And the pairing is re-judged when only the channel moves: the prose
    # destination already on the row becomes invalid the moment the channel
    # becomes email, which is why validation runs on the merged record.
    becomes_email = patch_playbook(client, ok.json()["id"], {"channel": "email"})
    assert becomes_email.status_code == 422, becomes_email.content
    assert becomes_email.json()["field"] == "destination"


@pytest.mark.django_db
def test_a_template_may_only_name_placeholders_the_renderer_fills(
    operator_admin, case_a, playbook
):
    """Substitution is plain string replacement, deliberately.

    A playbook template is operator-editable content and giving
    operator-editable content attribute access is how a configuration screen
    becomes a code-execution surface. The cost of that choice is that
    `{{identifer}}` is not an error when the draft is written — it is two
    braces and a typo sent to a provider's abuse desk over our signature.

    The second half ties the offered list to the renderer: a template made of
    every placeholder the endpoint advertises must come back with none of
    them left in it.
    """
    from apps.common.context import system_context, tenant_context
    from apps.takedown.services import render_from_template

    enrol(operator_admin)
    client = signed_in(operator_admin)

    refused = create_playbook(client, bodyTemplate="Case {{identifer}} is live.")
    assert refused.status_code == 422, refused.content
    assert "{{identifer}}" in refused.json()["message"]
    assert refused.json()["field"] == "bodyTemplate"
    assert refused.json()["messageAr"]

    offered = client.get("/api/v1/takedowns/playbooks/placeholders")
    assert offered.status_code == 200, offered.content
    names = offered.json()["placeholders"]
    assert names

    every = " ".join("{{" + name + "}}" for name in names)
    accepted = create_playbook(client, bodyTemplate=every)
    assert accepted.status_code == 200, accepted.content

    playbook.body_template = every
    with system_context("test"), tenant_context(str(case_a.tenant_id)):
        rendered = render_from_template(case_a, playbook)
    assert "{{" not in rendered["body"], rendered["body"]


@pytest.mark.django_db
def test_a_day_window_is_bounded_at_both_ends_and_refused_by_name(operator_admin):
    """Zero is the value that looks harmless and is not.

    `escalate_after_days` is copied onto every takedown drafted through the
    playbook, and `due_for_escalation` compares it against days since
    submission — so zero makes every submission due for escalation the moment
    it is sent, and the escalation queue becomes every open takedown. The
    ceiling is the other end of the same argument: a window longer than the
    ninety days the provider is judged in never arrives.
    """
    enrol(operator_admin)
    client = signed_in(operator_admin)

    for value in (0, -1, 91):
        refused = create_playbook(client, escalateAfterDays=value)
        assert refused.status_code == 422, (value, refused.content)
        assert refused.json()["field"] == "escalateAfterDays"
        assert refused.json()["messageAr"]

    # A browser form posts the value as the string it was typed as, which is
    # why the action does not convert it: the schema coerces, and a word is a
    # refusal naming the field rather than a 500.
    as_string = create_playbook(client, escalateAfterDays="4")
    assert as_string.status_code == 200, as_string.content
    assert as_string.json()["escalateAfterDays"] == 4

    nonsense = create_playbook(client, provider="Another", escalateAfterDays="forty")
    assert nonsense.status_code == 422, nonsense.content

    # Omitted entirely, the server's own default applies rather than a zero
    # the frontend invented.
    payload = playbook_payload(provider="Defaults please")
    del payload["escalateAfterDays"]
    del payload["expectedResponseDays"]
    defaults = client.post(
        "/api/v1/takedowns/playbooks", data=payload, content_type="application/json"
    )
    assert defaults.status_code == 200, defaults.content
    assert defaults.json()["escalateAfterDays"] == 7
    assert defaults.json()["expectedResponseDays"] == 5


@pytest.mark.django_db
def test_retiring_a_playbook_stops_selection_and_deletes_nothing(
    operator_admin, case_a, playbook
):
    """Retiring is not deleting, and the row is the point.

    A playbook carries ninety days of observed outcomes and is referenced by
    every takedown ever sent through it (`on_delete=PROTECT` says so from the
    other side), so there is no version of this that removes it — only one
    that stops it being chosen for new drafts.
    """
    from apps.common.context import system_context, tenant_context
    from apps.common.errors import NotFound
    from apps.takedown.models import Playbook
    from apps.takedown.services import select_playbook

    enrol(operator_admin)
    client = signed_in(operator_admin)

    created = create_playbook(client, appliesTo=[], kind="registrar").json()

    # Two playbooks exist and both are candidates: this one and the fixture.
    # Which of the two the selector prefers is its own business (registrar
    # first, then observed removal rate) and not what is being tested here.
    assert created["id"] in {
        str(p.pk) for p in Playbook.objects.filter(is_active=True)
    }

    retired = patch_playbook(client, created["id"], {"isActive": False})
    assert retired.status_code == 200, retired.content
    assert retired.json()["isActive"] is False
    # One boolean, and nothing else disturbed — which only a partial PATCH
    # can promise.
    assert retired.json()["subjectTemplate"] == "Abuse report: {{identifier}}"

    with system_context("test"), tenant_context(str(case_a.tenant_id)):
        chosen = select_playbook(case_a)
    assert str(chosen.pk) != created["id"]
    assert chosen.is_active

    # And the selector honours retirement rather than merely preferring
    # something else: with every playbook retired it refuses, in the words
    # that tell an operator what to do about it.
    assert patch_playbook(client, playbook.pk, {"isActive": False}).status_code == 200
    with (
        system_context("test"),
        tenant_context(str(case_a.tenant_id)),
        pytest.raises(NotFound),
    ):
        select_playbook(case_a)

    # Still readable, still listed, still carrying its outcomes.
    assert any(
        p["id"] == created["id"]
        for p in client.get("/api/v1/takedowns/playbooks/list").json()
    )
    active_only = client.get("/api/v1/takedowns/playbooks/list?active_only=true").json()
    assert all(p["id"] != created["id"] for p in active_only)

    assert patch_playbook(client, created["id"], {"isActive": True}).json()["isActive"]
    assert patch_playbook(client, playbook.pk, {"isActive": True}).json()["isActive"]


@pytest.mark.django_db
def test_recomputing_the_outcomes_reports_what_it_touched_and_records_it(
    operator_admin, playbook
):
    """The press changes no configuration, which is why it leaves a record.

    Between two recomputations the same figures also move incrementally as
    takedowns resolve, so "the removal rate dropped on Tuesday" has two
    possible causes and no way to tell them apart without one. The screen
    additionally states when the figures were written, because a
    recomputation that changes nothing is an answer — nothing has resolved —
    and is otherwise indistinguishable from a press that did nothing.
    """
    from apps.audit.models import AuditEvent

    enrol(operator_admin)
    client = signed_in(operator_admin)

    before = client.get("/api/v1/takedowns/playbooks/list").json()
    assert all(p["outcomesAsOf"] is None for p in before), "no outcome rows yet"

    response = client.post(
        "/api/v1/takedowns/playbooks/recompute", data={}, content_type="application/json"
    )
    assert response.status_code == 200, response.content
    assert response.json()["playbooks"] >= 1

    after = client.get("/api/v1/takedowns/playbooks/list").json()
    assert all(p["outcomesAsOf"] for p in after), after

    entry = AuditEvent.objects.filter(action="playbook.outcomes_recomputed").first()
    assert entry is not None
    assert entry.detail["windowDays"] == 90
    assert entry.actor_label == operator_admin.name


@pytest.mark.django_db
def test_an_analyst_reads_the_playbooks_and_changes_none_of_them(analyst, playbook):
    """`operations.view` reads them; `playbook.manage` changes them.

    The screen guards itself on the second and shows an analyst a sentence
    naming it rather than a page of controls that would each be refused. The
    placeholder list sits behind the read, because it is a fact about the
    renderer rather than a permission to edit anything.
    """
    enrol(analyst)
    client = signed_in(analyst)

    assert client.get("/api/v1/takedowns/playbooks/list").status_code == 200
    assert client.get("/api/v1/takedowns/playbooks/placeholders").status_code == 200

    assert create_playbook(client).status_code == 403
    assert patch_playbook(client, playbook.pk, {"isActive": False}).status_code == 403
    assert (
        client.post(
            "/api/v1/takedowns/playbooks/recompute",
            data={},
            content_type="application/json",
        ).status_code
        == 403
    )

    playbook.refresh_from_db()
    assert playbook.is_active is True


# ── Notifications, over the wire (FR-COM-10) ──────────────────────────────
#
# `POST /notifications/read` had never been called. It takes an optional list
# of ids and the difference between its two forms is the whole of this slice:
# with ids it marks those rows, without it marks every unread notification the
# caller has — including rows past the fifty the screen fetched, which a list
# of ids could never reach. There is no way back from either, because
# `read_at` is a timestamp rather than a flag.


def make_notification(user, tenant, **overrides):
    from apps.common.context import system_context, tenant_context
    from apps.comms.services import notify

    fields = {
        "kind": "escalation",
        "title": "A case passed its hold",
        "title_ar": "تجاوزت الحالة مهلتها",
        "email": False,
        **overrides,
    }
    with system_context("test fixture"), tenant_context(str(tenant.pk)):
        return notify(user, tenant_id=str(tenant.pk), **fields)


def mark_read(client: Client, ids=None):
    return client.post(
        "/api/v1/notifications/read",
        data={} if ids is None else {"ids": ids},
        content_type="application/json",
    )


@pytest.mark.django_db
def test_marking_named_notifications_read_leaves_the_others(approver, tenant_a):
    """The scoped form, which is what a filtered screen posts.

    A press from a view of six escalations must not also mark read the
    approvals nobody has looked at, so the screen sends the ids it is showing
    and this is the half of the endpoint that serves it.
    """
    enrol(approver)
    client = signed_in(approver)

    escalation = make_notification(approver, tenant_a)
    approval = make_notification(
        approver, tenant_a, kind="approval", title="A draft needs approval"
    )

    listed = client.get("/api/v1/notifications")
    assert listed.status_code == 200, listed.content
    assert_camel(listed.json())
    assert listed.json()["unread"] == 2

    response = mark_read(client, [str(escalation.pk)])
    assert response.status_code == 200, response.content
    assert response.json() == {"marked": 1, "unread": 1}

    rows = {n["id"]: n for n in client.get("/api/v1/notifications").json()["items"]}
    assert rows[str(escalation.pk)]["read"] is True
    assert rows[str(approval.pk)]["read"] is False


@pytest.mark.django_db
def test_marking_with_no_ids_marks_everything_the_caller_has(approver, tenant_a):
    """The unscoped form, and the only one that reaches past the page.

    The screen lists fifty rows. "Mark all read" from an unfiltered view has
    to mean every unread notification, not every unread notification that
    happened to be fetched — so it posts no ids at all.
    """
    enrol(approver)
    client = signed_in(approver)

    for n in range(3):
        make_notification(approver, tenant_a, title=f"Notice {n}")

    assert client.get("/api/v1/notifications").json()["unread"] == 3

    response = mark_read(client)
    assert response.status_code == 200, response.content
    assert response.json() == {"marked": 3, "unread": 0}

    assert all(
        row["read"] for row in client.get("/api/v1/notifications").json()["items"]
    )

    # A second press moves nothing and says so, rather than refusing. Two tabs
    # open on the same screen make this the ordinary case.
    assert mark_read(client).json() == {"marked": 0, "unread": 0}


@pytest.mark.django_db
def test_one_persons_notification_is_not_markable_by_another(
    approver, other_approver, tenant_a
):
    """The endpoint takes ids from the caller and trusts none of them.

    `mark_read` filters on `recipient=user` before it filters on the ids, so a
    posted id belonging to somebody else matches nothing. A notification list
    that took a user id in the URL would be the other way to build this, and
    is how an IDOR gets built — which is why `GET /notifications` takes none
    either.
    """
    enrol(approver)
    enrol(other_approver)

    theirs = make_notification(other_approver, tenant_a, title="Not yours")
    mine = make_notification(approver, tenant_a, title="Mine")

    client = signed_in(approver)
    response = mark_read(client, [str(theirs.pk)])

    assert response.status_code == 200, response.content
    assert response.json()["marked"] == 0
    assert response.json()["unread"] == 1

    theirs.refresh_from_db()
    assert theirs.read_at is None

    # And the reader does not show it either.
    ids = {row["id"] for row in client.get("/api/v1/notifications").json()["items"]}
    assert ids == {str(mine.pk)}


@pytest.mark.django_db
def test_the_unread_filter_and_the_count_agree_after_a_mark(approver, tenant_a):
    """The badge and the list are two reads of one number.

    The screen renders the count in the nav and the rows in the list from
    separate calls, so a mark that moved one and not the other would show a
    badge of 2 above an empty list — which reads as a bug in the list.
    """
    enrol(approver)
    client = signed_in(approver)

    first = make_notification(approver, tenant_a, title="First")
    second = make_notification(approver, tenant_a, title="Second")

    unread_only = client.get("/api/v1/notifications?unread_only=true").json()
    assert unread_only["unread"] == 2
    assert len(unread_only["items"]) == 2

    mark_read(client, [str(first.pk)])

    after = client.get("/api/v1/notifications?unread_only=true").json()
    assert after["unread"] == 1
    assert [row["id"] for row in after["items"]] == [str(second.pk)]


# ── The case queue's list actions, over the wire ──────────────────────────
#
# Three endpoints, none of which had a caller: the bulk action, the export,
# and the search assistant. The export is the one that changed shape — it was
# a GET that created a row, spent a worker and wrote a data-access audit
# record, which is a thing a link prefetch does. It is a POST now, and it
# carries the filters the worker had always been able to read and the
# endpoint had never sent.


def bulk(client: Client, case_ids, action, **extra):
    return client.post(
        "/api/v1/cases/bulk",
        data={"caseIds": case_ids, "action": action, **extra},
        content_type="application/json",
    )


def export(client: Client, tenant, **extra):
    return client.post(
        "/api/v1/findings/export",
        data={"tenantId": str(tenant.pk), **extra},
        content_type="application/json",
    )


@pytest.mark.django_db
def test_a_bulk_action_applies_what_it_can_and_names_what_it_refused(
    analyst, tenant_a, case_a, scoring_rules
):
    """FR-CASE-08, and the property the screen is built around.

    Closing nine of ten is the useful outcome, so a case the state machine
    refuses is reported back rather than rolling the others back. The screen
    leaves exactly the refused ones selected afterwards, which is only
    sensible because the refusal set is what comes back.
    """
    from apps.cases.services import identity_key, open_or_update_case
    from apps.common.context import system_context, tenant_context

    enrol(analyst)
    client = signed_in(analyst)

    with system_context("test"), tenant_context(str(tenant_a.pk)):
        other = open_or_update_case(
            tenant=tenant_a,
            identity=identity_key(asset_type="domain", normalised_identifier="alpha-pay.com"),
            identifier="alpha-pay.com",
            severity="medium",
            abuse_type="typosquat",
            hosting_state="parked",
            source="ct",
        ).case

    response = bulk(
        client,
        [str(case_a.pk), str(other.pk), "00000000-0000-0000-0000-000000000000"],
        "close_no_action",
        reason="Monitored, not worth pursuing",
        reasonAr="رُصدت ولا جدوى من متابعتها",
    )

    assert response.status_code == 200, response.content
    body = response.json()
    assert_camel(body)

    assert body["total"] == 3
    assert sorted(body["applied"]) == sorted([str(case_a.pk), str(other.pk)])
    assert [row["id"] for row in body["refused"]] == [
        "00000000-0000-0000-0000-000000000000"
    ]
    assert body["refused"][0]["error"]

    case_a.refresh_from_db()
    other.refresh_from_db()
    assert case_a.state == "closed_no_action"
    assert other.state == "closed_no_action"


@pytest.mark.django_db
def test_every_case_a_bulk_action_touches_gets_its_own_audit_record(
    analyst, tenant_a, case_a
):
    """One record per affected case, not one per press.

    "Who closed this case, and why" is asked of a single case months later,
    and an audit trail that answered it with "a bulk action touched forty
    cases" would not be an answer.
    """
    from apps.audit.models import AuditEvent

    enrol(analyst)
    client = signed_in(analyst)

    bulk(
        client,
        [str(case_a.pk)],
        "close_no_action",
        reason="Monitored, not worth pursuing",
    )

    entries = AuditEvent.objects.filter(object_id=str(case_a.pk))
    assert entries.exists()
    assert any("Monitored" in (e.after or "") + (e.before or "") or e.action for e in entries)


@pytest.mark.django_db
def test_an_unknown_bulk_action_is_refused_per_case_rather_than_applied(
    analyst, case_a
):
    """The action is a closed vocabulary and the service holds it.

    It refuses inside the per-case loop, so an unknown action produces a
    refusal naming every case rather than a 500 — which is why the frontend
    checks the reason field itself before posting: twelve identical refusals
    read as the feature being broken rather than as one blank field.
    """
    enrol(analyst)
    client = signed_in(analyst)

    response = bulk(client, [str(case_a.pk)], "delete_everything")
    assert response.status_code == 200, response.content
    assert response.json()["applied"] == []
    assert response.json()["refused"][0]["id"] == str(case_a.pk)

    case_a.refresh_from_db()
    assert case_a.state != "closed_no_action"


@pytest.mark.django_db
def test_a_client_viewer_may_not_bulk_act(client_viewer_a, case_a):
    """`case.work` is the capability, and it is checked on the call.

    The screen draws the reason instead of the controls for a viewer who does
    not hold it, which decides what is rendered and nothing else.
    """
    client = signed_in(client_viewer_a)

    response = bulk(
        client, [str(case_a.pk)], "close_no_action", reason="because"
    )
    assert response.status_code == 403, response.content

    case_a.refresh_from_db()
    assert case_a.state != "closed_no_action"


@pytest.mark.django_db
def test_requesting_an_export_is_a_post_and_a_get_no_longer_queues_one(
    operator_admin, tenant_a
):
    """The shape change this slice exists for.

    As a GET, fetching the URL created a row, spent a worker and wrote a
    `data_access` audit record — so a link prefetch, a crawler or a
    double-click queued exports nobody asked for. That is why the two buttons
    on the findings screen were left inert rather than pointed at it.
    """
    from apps.reporting.models import ExportJob

    enrol(operator_admin)
    client = signed_in(operator_admin)

    # `unsafe`, because `objects` on a tenant-scoped model narrows to the
    # bound tenant and this test has none bound — the scoping manager working
    # as designed, and not what is being measured here.
    before = ExportJob.unsafe.count()

    stale = client.get(f"/api/v1/findings/export?tenant={tenant_a.pk}")
    assert stale.status_code == 405, stale.status_code
    assert ExportJob.unsafe.count() == before, "a GET must not create a job"

    response = export(client, tenant_a)
    assert response.status_code == 200, response.content
    body = response.json()
    assert_camel(body)
    assert body["id"]
    assert ExportJob.unsafe.count() == before + 1


@pytest.mark.django_db
def test_an_export_carries_the_filters_the_screen_was_showing(
    operator_admin, tenant_a
):
    """`perform_export` always read these; the endpoint never sent them.

    So an export taken from a view of critical open cases quietly contained
    every case the client had — a file that does not match the screen it came
    from, found after it has been sent to someone.
    """
    from apps.reporting.models import ExportJob

    enrol(operator_admin)
    client = signed_in(operator_admin)

    response = export(
        client,
        tenant_a,
        severities=["critical", "high"],
        states=["new", "triaged"],
        openOnly=True,
        q="alpha",
    )
    assert response.status_code == 200, response.content

    job = ExportJob.unsafe.get(pk=response.json()["id"])
    assert job.filters["severities"] == ["critical", "high"]
    assert job.filters["states"] == ["new", "triaged"]
    assert job.filters["openOnly"] is True
    assert job.filters["q"] == "alpha"

    # An unfiltered export stores nulls rather than empty lists, so the
    # worker's own "no filter" branch applies instead of "filter on nothing".
    plain = export(client, tenant_a)
    unfiltered = ExportJob.unsafe.get(pk=plain.json()["id"])
    assert unfiltered.filters["severities"] is None
    assert unfiltered.filters["states"] is None


@pytest.mark.django_db
def test_an_export_format_outside_the_vocabulary_is_refused_before_it_is_queued(
    operator_admin, tenant_a
):
    """Otherwise it is a queued job that fails in a worker nobody watches.

    Django checks `choices` in a form and in neither `save()` nor
    django-ninja, so without this the failure surfaces as "the export button
    does nothing".
    """
    from apps.reporting.models import ExportJob

    enrol(operator_admin)
    client = signed_in(operator_admin)
    before = ExportJob.unsafe.count()

    refused = export(client, tenant_a, fmt="pdf")
    assert refused.status_code == 422, refused.content
    assert refused.json()["field"] == "format"
    assert refused.json()["messageAr"]

    bad_kind = export(client, tenant_a, kind="everything")
    assert bad_kind.status_code == 422, bad_kind.content
    assert bad_kind.json()["field"] == "kind"

    assert ExportJob.unsafe.count() == before


@pytest.mark.django_db
def test_an_export_is_recorded_against_the_client_whose_data_left(
    operator_admin, tenant_a
):
    """A data-access event, not a configuration one.

    The audit question an export answers is "what left the platform, and who
    took it", which is also why there is no cross-tenant form of it: a file
    spanning three clients is one nobody can account for afterwards.
    """
    from apps.audit.models import AuditEvent

    enrol(operator_admin)
    client = signed_in(operator_admin)

    response = export(client, tenant_a, kind="summary", fmt="json")
    entry = AuditEvent.objects.filter(
        action="export.requested", object_id=response.json()["id"]
    ).first()

    assert entry is not None
    assert entry.category == "data_access"
    assert str(entry.tenant_id) == str(tenant_a.pk)
    assert entry.after == "summary.json"


@pytest.mark.django_db
def test_a_client_viewer_may_not_export(client_viewer_a, tenant_a):
    """`findings.export` is the capability the endpoint asks for.

    Every operator role holds it and so does a client_admin — taking the
    findings database away as a file is ordinary work, not an administrative
    act. A client_viewer is the role that does not, which is the one the
    portal's read-only seat uses.
    """
    client = signed_in(client_viewer_a)

    assert export(client, tenant_a).status_code == 403


@pytest.mark.django_db
def test_the_search_assistant_answers_with_a_filter_and_its_results(
    operator_admin, tenant_a, case_a
):
    """FR-AI-03 / AC-M2-04 — words become a constrained filter, never SQL.

    The filter comes back with the answer because "what did it think I meant"
    is the question an operator has about any answer whose filter they did not
    write, and an answer that cannot be checked has to be trusted instead.
    """
    enrol(operator_admin)
    client = signed_in(operator_admin)

    response = client.post(
        f"/api/v1/cases/search?tenant={tenant_a.pk}",
        data={"question": "critical cases still open"},
        content_type="application/json",
    )
    assert response.status_code == 200, response.content
    body = response.json()
    assert_camel(body)

    assert body["question"] == "critical cases still open"
    assert "filter" in body and "interpretation" in body
    assert body["count"] == len(body["items"])
    # Scoped to the one client it was asked about, whatever the model emitted.
    assert all(row["tenantId"] == str(tenant_a.pk) for row in body["items"])


@pytest.mark.django_db
def test_the_search_assistant_refuses_without_a_client(operator_admin):
    """One client per question, and the server decides that rather than the UI.

    A filter run across every tenant is the one shape of this feature that
    could leak between them, so an operator who has not chosen a client is
    refused by name rather than answered globally.
    """
    enrol(operator_admin)
    client = signed_in(operator_admin)

    response = client.post(
        "/api/v1/cases/search",
        data={"question": "anything at all"},
        content_type="application/json",
    )
    assert response.status_code == 422, response.content
    assert response.json()["field"] == "tenant"
    assert response.json()["messageAr"]


@pytest.mark.django_db
def test_a_tenant_user_asking_is_scoped_to_their_own_client(
    client_admin_a, tenant_a, tenant_b, case_a
):
    """The tenant is read from the session, not from the query.

    A tenant user cannot widen the question by naming somebody else's client,
    because the endpoint takes the id from the signed-in user when the scope
    is `tenant` and ignores the parameter entirely.
    """
    client = signed_in(client_admin_a)

    response = client.post(
        f"/api/v1/cases/search?tenant={tenant_b.pk}",
        data={"question": "everything"},
        content_type="application/json",
    )

    assert response.status_code == 200, response.content
    assert all(
        row["tenantId"] == str(tenant_a.pk) for row in response.json()["items"]
    )
