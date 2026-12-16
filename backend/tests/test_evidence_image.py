"""Serving a captured screenshot inline, which is a security boundary.

The case screen used to draw a schematic where the screenshot belongs — a
hand-drawn SVG of a login form — and it was the client's primary visual proof
on their own case page. Showing the real capture means serving bytes that came
off a hostile host, so the three controls that make that safe are what these
tests are about:

1. **Only screenshots.** A DOM capture or a HAR served inline would be exactly
   what FR-CAP-06 forbids, and the rule survives only if the endpoint refuses
   rather than downgrades.
2. **Only image content types.** The kind says what it is meant to be; the
   stored content type says what it is. A file mislabelled as a screenshot is
   refused on the second check.
3. **nosniff.** The one control that stops a browser deciding for itself that
   something labelled ``image/png`` is really markup.

Plus the tenancy boundary, which is the same as every other evidence read: a
tenant user reaching this endpoint is pinned to their own tenant, and another
client's artefact is a 404 rather than a refusal that confirms it exists.
"""

from __future__ import annotations

import pytest

from apps.common.context import system_context, tenant_context

#: A one-pixel PNG. Real bytes, so the content type is not a fiction.
PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4"
    "890000000a49444154789c6360000002000154a24f1d0000000049454e44ae426082"
)


def store(case, *, kind: str, data: bytes, content_type: str, agent: str):
    from apps.evidence.services import store_artifact

    with system_context("test fixture"), tenant_context(str(case.tenant_id)):
        return store_artifact(
            case=case,
            kind=kind,
            data=data,
            content_type=content_type,
            agent_version=agent,
        )


@pytest.fixture
def screenshot(case_a):
    return store(
        case_a,
        kind="screenshot_viewport",
        data=PNG,
        content_type="image/png",
        agent="live-capture/1.0",
    )


# -- The happy path ----------------------------------------------------------


@pytest.mark.django_db
def test_a_screenshot_is_served_inline_with_its_bytes_intact(analyst, screenshot):
    from tests.test_api_contract import enrol, signed_in

    enrol(analyst)
    client = signed_in(analyst)

    response = client.get(f"/api/v1/evidence/{screenshot.pk}/image")

    assert response.status_code == 200, response.content
    assert response.content == PNG
    assert response["Content-Type"] == "image/png"
    # Inline, not an attachment: the point is to look at it.
    assert "Content-Disposition" not in response


@pytest.mark.django_db
def test_the_response_forbids_a_browser_sniffing_it_into_markup(analyst, screenshot):
    """The control that makes serving captured bytes inline defensible.

    Without nosniff, a browser is entitled to decide that a file labelled
    image/png is really HTML and render it — which is the thing FR-CAP-06
    exists to prevent.
    """
    from tests.test_api_contract import enrol, signed_in

    enrol(analyst)
    response = signed_in(analyst).get(f"/api/v1/evidence/{screenshot.pk}/image")

    assert response["X-Content-Type-Options"] == "nosniff"
    assert "default-src 'none'" in response["Content-Security-Policy"]
    assert "sandbox" in response["Content-Security-Policy"]


@pytest.mark.django_db
def test_the_response_is_not_cached_in_a_shared_layer(analyst, screenshot):
    """Evidence is tenant data behind a session.

    A shared cache holding it is a cross-tenant leak waiting for a proxy.
    """
    from tests.test_api_contract import enrol, signed_in

    enrol(analyst)
    response = signed_in(analyst).get(f"/api/v1/evidence/{screenshot.pk}/image")

    assert "private" in response["Cache-Control"]


@pytest.mark.django_db
def test_looking_at_a_screenshot_is_recorded_as_a_data_access(analyst, screenshot):
    """Reading evidence is reading evidence, whatever element it arrives in."""
    from apps.audit.models import AuditEvent
    from tests.test_api_contract import enrol, signed_in

    enrol(analyst)
    signed_in(analyst).get(f"/api/v1/evidence/{screenshot.pk}/image")

    recorded = AuditEvent.objects.filter(action="evidence.viewed")
    assert recorded.count() == 1
    assert recorded.first().object_id == str(screenshot.pk)


# -- The refusals ------------------------------------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize("kind", ["dom", "har", "headers", "rdap", "capture_failure"])
def test_a_non_screenshot_artefact_is_refused_rather_than_downgraded(
    analyst, case_a, kind
):
    """Refused, not quietly served as an attachment.

    A caller that asked for an image and got a file has been told something
    false about what it holds — and the download endpoint already exists for
    exactly this, under a sandboxing CSP.
    """
    from tests.test_api_contract import enrol, signed_in

    artefact = store(
        case_a,
        kind=kind,
        data=b'{"note":"inert"}',
        content_type="application/json",
        agent="live-capture/1.0",
    )

    enrol(analyst)
    response = signed_in(analyst).get(f"/api/v1/evidence/{artefact.pk}/image")

    assert response.status_code == 404, response.content
    assert "not an image" in response.json()["message"]


@pytest.mark.django_db
def test_a_screenshot_stored_as_something_else_is_refused(analyst, case_a):
    """The kind says what it is meant to be; the content type says what it is.

    An artefact labelled as a screenshot but holding markup is exactly the
    case the second check exists for.
    """
    from tests.test_api_contract import enrol, signed_in

    artefact = store(
        case_a,
        kind="screenshot_full",
        data=b"<html><script>alert(1)</script></html>",
        content_type="text/html",
        agent="live-capture/1.0",
    )

    enrol(analyst)
    response = signed_in(analyst).get(f"/api/v1/evidence/{artefact.pk}/image")

    assert response.status_code == 404, response.content
    assert "not an image type" in response.json()["message"]


@pytest.mark.django_db
def test_a_tampered_screenshot_is_not_served(analyst, screenshot):
    """The hash is verified before a byte is served (FR-CAP-03).

    An image that loads is therefore also a statement that it is the artefact
    that was captured, which is the whole reason it is worth showing a client.
    """
    from apps.evidence.models import EvidenceObject
    from tests.test_api_contract import enrol, signed_in

    EvidenceObject.unsafe.filter(pk=screenshot.pk).update(sha256="0" * 64)

    enrol(analyst)
    response = signed_in(analyst).get(f"/api/v1/evidence/{screenshot.pk}/image")

    assert response.status_code == 409, response.content
    assert "do not match" in response.json()["message"]
    assert response.json()["messageAr"], "a refusal a client may read is bilingual"
    assert PNG not in response.content


# -- Tenancy -----------------------------------------------------------------


@pytest.mark.django_db
def test_a_client_can_see_their_own_screenshot(client_admin_a, screenshot):
    """The portal case screen is the main reason this endpoint exists."""
    from tests.test_api_contract import enrol, signed_in

    enrol(client_admin_a)
    response = signed_in(client_admin_a).get(f"/api/v1/evidence/{screenshot.pk}/image")

    assert response.status_code == 200, response.content
    assert response.content == PNG


@pytest.mark.django_db
def test_another_clients_screenshot_is_not_found_rather_than_refused(
    client_admin_b, screenshot
):
    """A refusal would confirm the artefact exists."""
    from tests.test_api_contract import enrol, signed_in

    enrol(client_admin_b)
    response = signed_in(client_admin_b).get(f"/api/v1/evidence/{screenshot.pk}/image")

    assert response.status_code == 404, response.content
    assert PNG not in response.content


@pytest.mark.django_db
def test_an_unauthenticated_request_gets_nothing(screenshot):
    from django.test import Client

    response = Client().get(f"/api/v1/evidence/{screenshot.pk}/image")

    assert response.status_code in {401, 403}


# -- What the case payload says about it -------------------------------------


@pytest.mark.django_db
def test_the_case_payload_says_whether_a_capture_was_synthetic(analyst, case_a):
    """The screen chooses between the real image and the schematic on this.

    Read off the recorded capture agent version rather than a separate flag, so
    it cannot disagree with the artefact it describes.
    """
    from tests.test_api_contract import enrol, signed_in

    store(
        case_a,
        kind="screenshot_viewport",
        data=PNG,
        content_type="image/png",
        agent="mock-capture/1.0",
    )
    store(
        case_a,
        kind="screenshot_full",
        data=PNG,
        content_type="image/png",
        agent="live-capture/1.0",
    )

    enrol(analyst)
    body = signed_in(analyst).get(f"/api/v1/cases/{case_a.pk}").json()

    by_kind = {e["kind"]: e for e in body["evidence"]}
    assert by_kind["screenshot_viewport"]["synthetic"] is True
    assert by_kind["screenshot_full"]["synthetic"] is False
    assert by_kind["screenshot_full"]["contentType"] == "image/png"
