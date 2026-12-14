"""The live capture adapter: observations, artefacts and failure handling.

No browser is started here. The three judgements a capture makes — is this a
login page, is it parked, did it simply forward to the client's own site — are
pure functions of what the page reported, and they are tested as such. The
Playwright half is exercised through a stub page that answers exactly as
Chromium does, which is enough to pin the artefact set and the failure path.

A real browser run is a separate, slower check: see `scripts` in the commit
message for the manual smoke used during the build.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from django.core.cache import cache

from adapters.capture.base import CaptureProvider
from adapters.capture.live import (
    LiveCaptureProvider,
    dom_fingerprint,
    looks_parked,
    registrable,
)


@pytest.fixture(autouse=True)
def _clean_cache():
    cache.clear()
    yield
    cache.clear()


# ── The contract ──────────────────────────────────────────────────────────


def test_live_capture_satisfies_the_protocol():
    provider = LiveCaptureProvider()
    assert isinstance(provider, CaptureProvider)
    assert provider.synthetic is False


# ── Is it a login page ────────────────────────────────────────────────────


def test_a_password_field_makes_it_a_login_form():
    assert LiveCaptureProvider._is_login_form(1, ("password",), 1) is True


def test_a_two_step_sign_in_counts_even_with_no_password_field():
    """The identifier is asked for on one screen, the password on the next.

    A capture of the first screen contains no password input at all, and
    scoring it as ordinary content is how a credential-harvesting funnel gets
    missed at its front door.
    """
    assert LiveCaptureProvider._is_login_form(0, ("username", "submit"), 1) is True
    assert LiveCaptureProvider._is_login_form(0, ("iqama",), 1) is True


def test_a_search_box_is_not_a_login_form():
    assert LiveCaptureProvider._is_login_form(0, ("q", "search"), 1) is False


def test_fields_outside_a_form_do_not_make_a_login_page():
    assert LiveCaptureProvider._is_login_form(0, ("email",), 0) is False


# ── Is it parked ──────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "text",
    [
        "This domain is for sale. Enquire now.",
        "Coming soon",
        "Future home of something quite cool",
        "هذا النطاق للبيع",
    ],
)
def test_holding_page_wording_reads_as_parked(text):
    assert looks_parked(text, link_count=2, form_count=0) is True


def test_a_nearly_empty_page_reads_as_parked():
    assert looks_parked("Hello", link_count=1, form_count=0) is True


def test_a_page_with_a_form_is_never_parked():
    """A parking page that collects anything is not a parking page."""
    assert looks_parked("Coming soon", link_count=1, form_count=1) is False


def test_a_page_with_real_content_is_not_parked():
    assert looks_parked("x" * 900, link_count=40, form_count=0) is False


# ── Did it forward to the client's own site ───────────────────────────────


def test_a_forward_to_a_client_host_is_recognised():
    """FR-DOM-09. A brand that bought its own typo and pointed it home."""
    assert (
        LiveCaptureProvider._redirects_to_legitimate(
            "https://aramco-login.com/", "https://www.aramco.com/en", ("aramco.com",)
        )
        is True
    )


def test_a_forward_to_somebody_else_is_not_legitimate():
    assert (
        LiveCaptureProvider._redirects_to_legitimate(
            "https://aramco-login.com/", "https://harvest.example/go", ("aramco.com",)
        )
        is False
    )


def test_staying_on_the_same_host_is_not_a_forward():
    """An http-to-https hop is not a redirect to the real site."""
    assert (
        LiveCaptureProvider._redirects_to_legitimate(
            "http://aramco-login.com/", "https://aramco-login.com/", ("aramco.com",)
        )
        is False
    )


def test_with_no_client_hosts_the_question_cannot_be_answered():
    """False rather than a guess from a name that merely resembles the brand."""
    assert (
        LiveCaptureProvider._redirects_to_legitimate(
            "https://aramco-login.com/", "https://www.aramco.com/", ()
        )
        is False
    )


def test_registrable_takes_the_last_two_labels():
    assert registrable("www.aramco.com") == "aramco.com"
    assert registrable("aramco.com") == "aramco.com"
    assert registrable("localhost") == "localhost"


# ── The DOM fingerprint ───────────────────────────────────────────────────


def test_the_fingerprint_ignores_the_words_and_keeps_the_structure():
    """A translated clone of the same kit is still the same page."""
    english = "<html><body><form><input><input><button>Sign in</button></form></body></html>"
    arabic = "<html><body><form><input><input><button>تسجيل الدخول</button></form></body></html>"

    assert dom_fingerprint(english) == dom_fingerprint(arabic)


def test_a_different_structure_fingerprints_differently():
    one = "<html><body><form><input></form></body></html>"
    two = "<html><body><div><p>hello</p></div></body></html>"

    assert dom_fingerprint(one) != dom_fingerprint(two)


# ── The capture itself, against a stub browser ────────────────────────────


class StubResponse:
    status = 200

    def __init__(self, chain: list[str]):
        self.request = _chain_request(chain)

    def all_headers(self) -> dict[str, str]:
        return {"content-type": "text/html", "server": "nginx"}


def _chain_request(chain: list[str]) -> Any:
    """Playwright links redirects backwards, so the stub does too."""
    previous = None
    for url in chain:
        previous = type("Req", (), {"url": url, "redirected_from": previous})()
    return previous


class StubPage:
    def __init__(self, *, chain: list[str], probe: dict[str, Any], html: str):
        self._chain = chain
        self._probe = probe
        self._html = html
        self.url = chain[-1]
        self.request = None

    def on(self, event: str, handler: Any) -> None:
        pass

    def goto(self, url: str, **kwargs: Any) -> StubResponse:
        return StubResponse(self._chain)

    def wait_for_load_state(self, state: str, **kwargs: Any) -> None:
        pass

    def title(self) -> str:
        return "Sign in"

    def content(self) -> str:
        return self._html

    def evaluate(self, script: str) -> dict[str, Any]:
        return self._probe

    def screenshot(self, **kwargs: Any) -> bytes:
        return b"\x89PNG\r\n\x1a\n" + b"stub"


class StubContext:
    def __init__(self, page: StubPage):
        self._page = page
        self.closed = 0

    def new_page(self) -> StubPage:
        return self._page

    def set_default_timeout(self, ms: int) -> None:
        pass

    def close(self) -> None:
        self.closed += 1


def capture_with(provider: LiveCaptureProvider, context: StubContext, url: str):
    """Drive the capture body directly, with no browser behind it."""
    from pathlib import Path

    return provider._capture_in(
        context,
        url,
        har_path=Path("nonexistent") / "capture.har",
        started=__import__("django.utils.timezone", fromlist=["timezone"]).now(),
        reference_phashes=(),
        legitimate_hosts=("aramco.com",),
        timeout_seconds=10,
    )


def test_a_capture_produces_the_artefact_set_the_requirement_names():
    """FR-CAP-02, minus the snapshots the feed adapter owns."""
    page = StubPage(
        chain=["http://aramco-login.com/", "https://aramco-login.com/"],
        probe={
            "passwords": 1,
            "fieldNames": ["username", "password"],
            "formCount": 1,
            "linkCount": 3,
            "text": "Sign in to your account",
            "iconHref": "",
        },
        html="<html><body><form><input type=password></form></body></html>",
    )
    provider = LiveCaptureProvider()
    result = capture_with(provider, StubContext(page), "http://aramco-login.com/")

    kinds = [artifact.kind for artifact in result.artifacts]
    assert kinds == ["screenshot_full", "screenshot_viewport", "dom", "headers"]
    assert result.succeeded is True
    assert result.has_password_field is True
    assert result.dom_fingerprint
    assert result.synthetic is False


def test_the_dom_artefact_is_stored_as_inert_text():
    """FR-CAP-06 — the content type is where that promise starts being kept."""
    page = StubPage(
        chain=["https://aramco-login.com/"],
        probe={"passwords": 0, "fieldNames": [], "formCount": 0, "linkCount": 9,
               "text": "x" * 400, "iconHref": ""},
        html="<html><body><script>alert(1)</script></body></html>",
    )
    provider = LiveCaptureProvider()
    result = capture_with(provider, StubContext(page), "https://aramco-login.com/")

    dom = next(a for a in result.artifacts if a.kind == "dom")
    assert dom.content_type == "text/plain", "never text/html — the UI must not render it"
    assert b"<script>" in dom.data, "stored verbatim, as evidence"


def test_the_redirect_chain_reads_in_the_order_a_visitor_travelled_it():
    page = StubPage(
        chain=["http://aramco-login.com/", "https://aramco-login.com/", "https://www.aramco.com/"],
        probe={"passwords": 0, "fieldNames": [], "formCount": 0, "linkCount": 20,
               "text": "x" * 500, "iconHref": ""},
        html="<html></html>",
    )
    provider = LiveCaptureProvider()
    result = capture_with(provider, StubContext(page), "http://aramco-login.com/")

    assert result.redirect_chain == (
        "http://aramco-login.com/",
        "https://aramco-login.com/",
        "https://www.aramco.com/",
    )
    assert result.redirects_to_legitimate is True


# ── Failure is a result ───────────────────────────────────────────────────


def test_a_non_http_scheme_is_refused_before_a_browser_is_started():
    provider = LiveCaptureProvider()
    result = provider.capture("ftp://example.com/", tenant_id="t1")

    assert result.succeeded is False
    assert [a.kind for a in result.artifacts] == ["capture_failure"]
    assert result.error_ar, "a refusal shown to an analyst is bilingual"


def test_a_failed_capture_records_the_attempt_as_evidence():
    """FR-CAP-08 — the reason is kept, not discarded."""
    provider = LiveCaptureProvider()
    result = provider._failed("https://dead.example/", reason="timed out", reason_ar="انتهت المهلة")

    assert result.succeeded is False
    payload = json.loads(result.artifacts[0].data)
    assert payload["reason"] == "timed out"
    assert payload["url"] == "https://dead.example/"


def test_a_dead_page_does_not_mark_the_adapter_degraded():
    """Most look-alikes never load. That is the finding, not a fault."""
    provider = LiveCaptureProvider()
    provider._note(ok=True)

    assert provider.health().status == "available"


def test_a_browser_that_will_not_start_does_mark_it_degraded():
    provider = LiveCaptureProvider()
    provider._note(ok=False, detail="Executable doesn't exist")

    health = provider.health()
    assert health.status == "degraded"
    assert "could not start" in health.detail
    assert health.detail_ar


# ── PDF rendering (ADR-005, AC-M1-06) ─────────────────────────────────────


def test_a_capture_adapter_that_cannot_render_falls_back_to_html(settings):
    """A report is useful without being a PDF; losing the CSV too is not.

    The mock does not render, so this is also the path every demo takes.
    """
    from adapters.base import reset_adapter_cache
    from apps.reporting.services import _render_pdf

    settings.CAPTURE_PROVIDER = "adapters.capture.mock.MockCaptureProvider"
    reset_adapter_cache()
    try:
        payload, content_type = _render_pdf("<html><body>Report</body></html>")
    finally:
        reset_adapter_cache()

    assert content_type == "text/html", "the content type must say what it actually is"
    assert payload == b"<html><body>Report</body></html>"


def test_a_rendering_adapter_produces_a_pdf(settings):
    from adapters.base import reset_adapter_cache
    from apps.reporting.services import _render_pdf

    settings.CAPTURE_PROVIDER = "tests.test_capture_live.RenderingCaptureProvider"
    reset_adapter_cache()
    try:
        payload, content_type = _render_pdf("<html><body>Report</body></html>")
    finally:
        reset_adapter_cache()

    assert content_type == "application/pdf"
    assert payload.startswith(b"%PDF-")


class RenderingCaptureProvider(LiveCaptureProvider):
    """A capture adapter that renders without starting a browser."""

    name = "test-renderer"

    def render_pdf(self, html: str, *, base_url: str = "") -> bytes:
        return b"%PDF-1.4\n" + html.encode()
