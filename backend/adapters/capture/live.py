"""Live page capture: Chromium through Playwright (ADR-005).

Produces the artefact set FR-CAP-02 names — full-page and viewport PNG,
serialised DOM, response headers, HAR — plus the observations the scoring
rules consume. The TLS, DNS and RDAP snapshots in that requirement are
produced by the feed adapter and stored by the pipeline; duplicating them here
would mean two sources for one fact.

Four things worth knowing before changing anything in this file.

**A failed capture is a result, not an exception.** A page that times out,
refuses the connection or serves a 500 is itself an observation worth
recording, and ``capture_failure`` is a first-class evidence kind. Only a
broken capturer raises, because that is the one case where retrying the same
candidate would help.

**The page is read exactly as a visitor would read it.** One ordinary GET on
an ordinary port, redirects followed, JavaScript allowed to run because a
cloned login page is usually assembled by it. No port scanning, no probing, no
form submission, ever (FR-DOM-13, D-16). Nothing is typed into a captured
page, so no credential ever leaves this process.

**Artefacts are bytes.** Never a parsed document. FR-CAP-06 requires captured
content to be stored inert and never rendered as executable content, and
handing the caller a DOM object would make that promise impossible to keep
further up the stack.

**The container hardening is not in this file and is not yet delivered.**
FR-CAP-01 asks for a non-root, read-only, capability-dropped, egress-restricted
container. What this module can do in-process it does: a throwaway browser
context per capture so nothing persists between candidates, dialogs dismissed
rather than blocking the run, downloads refused, and non-HTTP schemes rejected
before the browser is asked. The isolation itself is a deployment concern and
there is no container yet.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import re
import tempfile
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from typing import Any, TypeVar

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from adapters.base import AdapterHealth, AdapterUnavailable
from adapters.capture.base import BaseCaptureProvider, CaptureArtifact, CaptureResult

logger = logging.getLogger(__name__)

_R = TypeVar("_R")

CACHE_PREFIX = "capture:v1"

#: Phrases that mean a holding page rather than content. A parked look-alike
#: is a real finding with a lower severity, so this has to be recognised
#: rather than scored as live content.
PARKING_PHRASES = (
    "this domain is for sale",
    "buy this domain",
    "domain is parked",
    "parked domain",
    "coming soon",
    "under construction",
    "future home of",
    "website is temporarily unavailable",
    "default web page",
    "it works!",
    "هذا النطاق للبيع",
    "قريبا",
)

#: Field names that make a form a sign-in form even with no password input —
#: the two-step pattern where the password is asked for on the next screen.
LOGIN_FIELD_HINTS = (
    "user", "username", "email", "login", "signin", "account",
    "iqama", "national", "mobile", "phone", "otp", "pin",
)

#: Read from the page to decide what it is. Returns data only: no node ever
#: crosses back into Python, so nothing the page controls becomes an object
#: here.
PAGE_PROBE = """() => {
  const inputs = Array.from(document.querySelectorAll('input, select, textarea'));
  const forms = Array.from(document.querySelectorAll('form'));
  const icon = document.querySelector("link[rel~='icon']");
  return {
    passwords: document.querySelectorAll('input[type=password]').length,
    fieldNames: inputs.map(e => (e.name || e.id || e.type || '').toLowerCase())
                      .filter(Boolean).slice(0, 40),
    formCount: forms.length,
    formActions: forms.map(f => f.getAttribute('action') || '').slice(0, 10),
    linkCount: document.querySelectorAll('a').length,
    text: (document.body ? document.body.innerText : '').trim().slice(0, 4000),
    iconHref: icon ? icon.href : ''
  };
}"""


def _key(*parts: object) -> str:
    return ":".join([CACHE_PREFIX, *(str(p) for p in parts)])


def _digest(data: bytes) -> str:
    """Sixteen hex characters, matching the width every other fingerprint uses."""
    return hashlib.sha256(data).hexdigest()[:16]


def dom_fingerprint(html: str) -> str:
    """A structural hash of the markup, ignoring every word in it.

    Two cloned login pages differ in their text — the brand name, the campaign,
    the language — and agree on their skeleton, because the clone was taken
    from the same kit. Hashing the tag sequence compares how a page is built
    rather than what it says, so a translated clone still matches.
    """
    tags = re.findall(r"<\s*([a-zA-Z][a-zA-Z0-9-]*)", html)
    skeleton = ">".join(tag.lower() for tag in tags)
    return _digest(skeleton.encode())


def looks_parked(text: str, link_count: int, form_count: int) -> bool:
    """Whether the page is a holding page rather than content.

    Deliberately conservative in one direction: a page carrying a form is
    never parked, whatever else it says, because a parking page that collects
    anything is not a parking page.
    """
    if form_count:
        return False
    lowered = text.lower()
    if any(phrase in lowered for phrase in PARKING_PHRASES):
        return True
    return len(text) < 200 and link_count <= 5


def registrable(host: str) -> str:
    """The last two labels of a hostname, which is close enough here.

    A full public-suffix list would be more correct for `co.uk` and `com.sa`,
    and `tldextract` is already named in the stack document for exactly this.
    Until it is installed, two labels under-matches rather than over-matches:
    the failure is reading a genuine redirect as a suspicious one, which a
    human sees on the case, rather than the reverse.
    """
    labels = host.lower().strip(".").split(".")
    return ".".join(labels[-2:]) if len(labels) >= 2 else host.lower()


class LiveCaptureProvider(BaseCaptureProvider):
    """Chromium, driven by Playwright, one throwaway context per capture.

    The browser process is started once and reused: launching Chromium costs
    the better part of a second, and a scan captures every candidate that
    resolves. The *context* is per capture, so cookies, storage and service
    workers from one look-alike never reach the next.
    """

    name = "playwright-chromium"
    synthetic = False

    def __init__(self) -> None:
        self._playwright: Any = None
        self._browser: Any = None
        self._worker: ThreadPoolExecutor | None = None

    # ── Browser lifecycle ─────────────────────────────────────────────────

    def _in_browser_thread(self, work: Callable[[], _R]) -> _R:
        """Run ``work`` on this provider's own thread, and wait for it.

        This is not about concurrency — it is the only way the adapter and
        Django can coexist in one process.

        Playwright's synchronous API is a greenlet wrapper over an asyncio
        loop, and ``sync_playwright().start()`` installs that loop **in the
        calling thread and leaves it running**. Django guards every database
        cursor with ``async_unsafe``, which raises ``SynchronousOnlyOperation``
        when a loop is running in the current thread. So the first capture in a
        process silently poisons every database access that follows it — not
        inside the adapter, but in the caller: ``_raise_finding`` cannot write
        the finding, ``store_capture`` cannot write the evidence, and
        ``run_due_jobs`` cannot even close its connections on the way out.

        Nothing in the adapter's own tests could catch it, because they stub
        the browser and so never start a loop.

        One worker, not a pool: Playwright's sync objects are thread-affine, so
        the browser, its contexts and its pages must all be touched from the
        thread that created them. ``CAPTURE_CONCURRENCY`` is honoured by the
        scheduler rather than here for the same reason — one browser context per
        capture is already serial within a worker (FR-CAP-09).
        """
        if self._worker is None:
            self._worker = ThreadPoolExecutor(
                max_workers=1, thread_name_prefix="capture"
            )
        return self._worker.submit(work).result()

    def _ensure_browser(self) -> Any:
        if self._browser is not None and self._browser.is_connected():
            return self._browser
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:  # pragma: no cover - import guard
            raise AdapterUnavailable(self.name, f"playwright is not installed: {exc}") from exc

        try:
            if self._playwright is None:
                self._playwright = sync_playwright().start()
            self._browser = self._playwright.chromium.launch(
                args=[
                    # The sandbox is the container's job and the container does
                    # not exist yet. Named here so the trade is visible rather
                    # than buried in a deployment file nobody reads.
                    "--disable-dev-shm-usage",
                    "--disable-background-networking",
                    "--no-first-run",
                ],
            )
        except Exception as exc:  # noqa: BLE001 - any launch failure is the same answer
            self._note(ok=False, detail=f"browser launch: {exc}")
            raise AdapterUnavailable(self.name, f"Chromium would not start: {exc}") from exc
        return self._browser

    def close(self) -> None:
        """Release the browser and its thread. For a worker shutting down.

        The browser is closed *on its own thread*, because Playwright's sync
        objects are thread-affine and closing one from elsewhere is undefined.
        The executor is then shut down, which is what lets the process exit:
        a live thread holding a Chromium would otherwise keep it alive.
        """
        worker = self._worker

        def _shutdown() -> None:
            for closer in (self._browser, self._playwright):
                try:
                    if closer is not None:
                        closer.close() if closer is self._browser else closer.stop()
                except Exception:  # noqa: BLE001 - shutdown must not raise
                    logger.debug("capture shutdown was not clean", exc_info=True)

        if worker is not None:
            try:
                worker.submit(_shutdown).result(timeout=30)
            except Exception:  # noqa: BLE001 - shutdown must not raise
                logger.debug("capture thread would not stop cleanly", exc_info=True)
            worker.shutdown(wait=False)
        else:
            _shutdown()

        self._browser = None
        self._playwright = None
        self._worker = None

    def _note(self, *, ok: bool, detail: str = "") -> None:
        """Record the outcome for :meth:`health`, never at the capture's expense.

        Wrapped because this runs *inside* Playwright's sync API, which drives a
        greenlet over an asyncio loop — and Django refuses database access from
        an async context. So on a deployment whose cache is the database (the
        default in base.py) an unguarded write here raises
        ``SynchronousOnlyOperation`` and every capture fails, with a traceback
        pointing at health reporting rather than at the cache backend.

        Redis and locmem do not touch a database connection and so never showed
        it, which is exactly why it is worth guarding rather than documenting:
        the combination that breaks is the one nobody runs until they do.

        A health note is an observation about the work. It must not be able to
        fail the work it observes.
        """
        now = timezone.now()
        key, value = (
            (_key("health", "ok"), now)
            if ok
            else (_key("health", "error"), (now, detail[:500]))
        )
        try:
            cache.set(key, value, timeout=None)
        except Exception:  # noqa: BLE001 - health must never break a capture
            logger.debug("capture health note could not be written", exc_info=True)

    def health(self) -> AdapterHealth:
        """Reported from the last capture, not by launching a browser.

        A health check that started Chromium would cost a second every time
        the integrations screen is drawn.

        Only the browser failing to start counts as degraded. A page that will
        not load is an ordinary outcome — most look-alikes are dead — and
        letting that colour the adapter's status would leave a permanent
        warning on the integrations screen that means nothing.
        """
        try:
            last_ok = cache.get(_key("health", "ok"))
            last_error = cache.get(_key("health", "error"))
        except Exception:  # noqa: BLE001 - see _note
            logger.debug("capture health could not be read", exc_info=True)
            last_ok = last_error = None
        error_at, error_detail = last_error if last_error else (None, "")

        status, detail, detail_ar = (
            "available",
            "Chromium capture is live",
            "التقاط الصفحات عبر Chromium يعمل",
        )
        if error_at and (not last_ok or error_at > last_ok):
            status = "degraded"
            detail = f"Chromium could not start: {error_detail}"
            detail_ar = "تعذر تشغيل متصفح الالتقاط"

        return AdapterHealth(
            name=self.name,
            status=status,
            detail=detail,
            detail_ar=detail_ar,
            last_success_at=last_ok,
            last_error_at=error_at,
            last_error=error_detail,
            synthetic=False,
        )

    # ── Capture ───────────────────────────────────────────────────────────

    def capture(
        self,
        url: str,
        *,
        tenant_id: str,
        reference_phashes: tuple[str, ...] = (),
        legitimate_hosts: tuple[str, ...] = (),
        timeout_seconds: int = 30,
    ) -> CaptureResult:
        """Capture one page. Synchronous to the caller, threaded underneath.

        The scheme is checked here rather than on the worker so a refusal costs
        no thread hand-off, and because a non-HTTP scheme is a caller error
        rather than a capture outcome.
        """
        if not url.lower().startswith(("http://", "https://")):
            return self._failed(
                url,
                reason=f"refused a non-HTTP scheme: {url[:40]}",
                reason_ar="تم رفض عنوان بغير بروتوكول HTTP",
            )

        return self._in_browser_thread(
            lambda: self._capture_now(
                url,
                tenant_id=tenant_id,
                reference_phashes=reference_phashes,
                legitimate_hosts=legitimate_hosts,
                timeout_seconds=timeout_seconds,
            )
        )

    def _capture_now(
        self,
        url: str,
        *,
        tenant_id: str,
        reference_phashes: tuple[str, ...] = (),
        legitimate_hosts: tuple[str, ...] = (),
        timeout_seconds: int = 30,
    ) -> CaptureResult:
        """The capture itself. Only ever called on the browser thread."""
        browser = self._ensure_browser()
        started = timezone.now()
        har_path = Path(tempfile.mkdtemp(prefix="capture-har-")) / "capture.har"

        context = browser.new_context(
            viewport={"width": 1280, "height": 800},
            ignore_https_errors=True,  # an invalid certificate is evidence
            accept_downloads=False,
            user_agent=settings.CAPTURE_USER_AGENT,
            record_har_path=str(har_path),
            record_har_content="omit",  # headers and timings, never bodies
        )
        context.set_default_timeout(timeout_seconds * 1000)

        try:
            return self._capture_in(
                context,
                url,
                har_path=har_path,
                started=started,
                reference_phashes=reference_phashes,
                legitimate_hosts=legitimate_hosts,
                timeout_seconds=timeout_seconds,
            )
        finally:
            try:
                context.close()
            except Exception:  # noqa: BLE001 - a dead context is already closed
                logger.debug("capture context close failed", exc_info=True)

    def _capture_in(
        self,
        context: Any,
        url: str,
        *,
        har_path: Path,
        started: Any,
        reference_phashes: tuple[str, ...],
        legitimate_hosts: tuple[str, ...],
        timeout_seconds: int,
    ) -> CaptureResult:
        from playwright.sync_api import Error as PlaywrightError

        page = context.new_page()
        # A dialog blocks the page until it is answered, which would hang the
        # capture on any look-alike that opens one.
        page.on("dialog", lambda dialog: dialog.dismiss())

        try:
            response = page.goto(url, wait_until="domcontentloaded", timeout=timeout_seconds * 1000)
        except PlaywrightError as exc:
            # Not a health problem. Most look-alikes never load — that is the
            # finding, and recording it is the capturer working. Only a
            # capturer that cannot start is degraded (see `_ensure_browser`).
            self._note(ok=True)
            return self._failed(url, reason=str(exc)[:400], reason_ar="تعذر تحميل الصفحة")

        if response is None:
            return self._failed(
                url, reason="no response", reason_ar="لا توجد استجابة من الخادم"
            )

        # Best effort: let late-loading clones settle, but never let a page
        # that keeps a socket open hold the whole scan.
        with contextlib.suppress(PlaywrightError):
            page.wait_for_load_state("networkidle", timeout=min(5000, timeout_seconds * 1000))

        title = (page.title() or "")[:500]
        html = page.content()
        final_url = page.url

        try:
            probe: dict[str, Any] = page.evaluate(PAGE_PROBE)
        except PlaywrightError as exc:
            logger.info("page probe failed for %s: %s", url, exc)
            probe = {}

        full_png = page.screenshot(full_page=True, type="png")
        viewport_png = page.screenshot(full_page=False, type="png")
        headers = self._headers(response)
        chain = self._redirect_chain(response, url)
        favicon = self._favicon_hash(page, probe.get("iconHref") or "")

        artifacts = [
            CaptureArtifact(
                kind="screenshot_full",
                data=full_png,
                content_type="image/png",
                note="Full-page screenshot",
                note_ar="لقطة كاملة للصفحة",
            ),
            CaptureArtifact(
                kind="screenshot_viewport",
                data=viewport_png,
                content_type="image/png",
                note="Above the fold",
                note_ar="الجزء الظاهر من الصفحة",
            ),
            CaptureArtifact(
                kind="dom",
                data=html.encode("utf-8", "replace"),
                # Stored as plain text on purpose: FR-CAP-06 forbids the UI
                # ever rendering this as markup, and the content type is the
                # first place that promise is kept.
                content_type="text/plain",
                note="Serialised DOM, stored inert",
                note_ar="نسخة من بنية الصفحة، مخزّنة بشكل غير قابل للتنفيذ",
            ),
            CaptureArtifact(
                kind="headers",
                data=json.dumps(headers, indent=2, ensure_ascii=False).encode(),
                content_type="application/json",
                note="Response headers",
                note_ar="ترويسات الاستجابة",
            ),
        ]

        passwords = int(probe.get("passwords") or 0)
        field_names = tuple(probe.get("fieldNames") or ())
        form_count = int(probe.get("formCount") or 0)
        text = str(probe.get("text") or "")

        result = CaptureResult(
            url=url,
            succeeded=True,
            artifacts=tuple(artifacts),
            status_code=response.status,
            final_url=final_url,
            redirect_chain=chain,
            title=title,
            has_password_field=passwords > 0,
            has_login_form=self._is_login_form(passwords, field_names, form_count),
            form_field_names=field_names,
            dom_fingerprint=dom_fingerprint(html),
            favicon_hash=favicon,
            phash=self._phash(full_png),
            looks_parked=looks_parked(text, int(probe.get("linkCount") or 0), form_count),
            redirects_to_legitimate=self._redirects_to_legitimate(
                url, final_url, legitimate_hosts
            ),
            captured_at=started,
            duration_ms=int((timezone.now() - started).total_seconds() * 1000),
            agent_version=self._agent_version(),
            synthetic=False,
            metadata={"har_recorded": True},
        )

        # The HAR is only flushed when the context closes, which happens after
        # this returns — so it is attached by the caller's `finally`. Reading
        # it here would produce an empty file.
        result = self._attach_har(result, har_path, context)
        self._note(ok=True)
        return result

    # ── PDF rendering (ADR-005, AC-M1-06) ─────────────────────────────────

    def render_pdf(self, html: str, *, base_url: str = "") -> bytes:
        """Render our own report HTML to PDF through the same Chromium.

        ``print_background`` is on because a report's severity marks and table
        banding are backgrounds, and a PDF that drops them loses the one
        visual distinction a reader scans for.

        Arabic depends on the host having Arabic fonts: Chromium shapes and
        orders the text correctly, but it cannot draw glyphs it does not have.
        On the eventual capture container that is a package to install, and
        T-07 is the open question about which licensed family to ship.

        Dispatched to the browser thread for the same reason ``capture`` is: a
        report rendered on the request thread would leave an asyncio loop
        running there and break every database write after it — including the
        one that records the report that was just rendered.
        """
        return self._in_browser_thread(lambda: self._render_pdf_now(html, base_url=base_url))

    def _render_pdf_now(self, html: str, *, base_url: str = "") -> bytes:
        """The render itself. Only ever called on the browser thread."""
        browser = self._ensure_browser()
        context = browser.new_context()
        try:
            page = context.new_page()
            page.set_content(html, wait_until="networkidle")
            if base_url:
                page.evaluate(
                    "url => { const b = document.createElement('base'); b.href = url; "
                    "document.head.prepend(b); }",
                    base_url,
                )
            return page.pdf(
                format="A4",
                print_background=True,
                margin={"top": "18mm", "bottom": "18mm", "left": "15mm", "right": "15mm"},
            )
        finally:
            with contextlib.suppress(Exception):
                context.close()

    # ── Observation helpers ───────────────────────────────────────────────

    @staticmethod
    def _is_login_form(passwords: int, field_names: tuple[str, ...], form_count: int) -> bool:
        """A password field, or a form asking who you are.

        The second half matters: the common two-step pattern asks for the
        identifier on one screen and the password on the next, and a capture
        of the first screen has no password input in it at all.
        """
        if passwords > 0:
            return True
        if not form_count:
            return False
        return any(hint in name for name in field_names for hint in LOGIN_FIELD_HINTS)

    @staticmethod
    def _redirects_to_legitimate(
        url: str, final_url: str, legitimate_hosts: tuple[str, ...]
    ) -> bool:
        """Whether the look-alike simply sends visitors to the real site.

        A hosting state of its own (FR-DOM-09) and usually not abuse — a brand
        that bought its own typo and pointed it home. With no list of the
        client's own hosts this cannot be answered, and it returns False
        rather than guessing from a name that resembles the brand.
        """
        if not legitimate_hosts or not final_url:
            return False
        requested = registrable(url.split("//", 1)[-1].split("/", 1)[0])
        landed = registrable(final_url.split("//", 1)[-1].split("/", 1)[0])
        if landed == requested:
            return False
        return landed in {registrable(host) for host in legitimate_hosts}

    @staticmethod
    def _phash(png: bytes) -> str:
        """Stage one of the visual ladder (FR-SCORE-07).

        Sixteen hex characters, which is the width ``hamming_distance`` parses
        and the width every stored reference hash already uses.
        """
        try:
            import imagehash
            from PIL import Image
        except ImportError:  # pragma: no cover - import guard
            logger.warning("imagehash/pillow unavailable; no perceptual hash computed")
            return ""
        try:
            with Image.open(BytesIO(png)) as image:
                return str(imagehash.phash(image.convert("RGB")))
        except Exception as exc:  # noqa: BLE001 - a bad screenshot is not a crash
            logger.info("perceptual hash failed: %s", exc)
            return ""

    @staticmethod
    def _headers(response: Any) -> dict[str, str]:
        try:
            return dict(response.all_headers())
        except Exception:  # noqa: BLE001 - headers are evidence, not control flow
            return {}

    @staticmethod
    def _redirect_chain(response: Any, requested: str) -> tuple[str, ...]:
        """Every URL between the one asked for and the one served.

        Walked backwards from the final response, because that is the only
        direction Playwright links them, then reversed so the chain reads in
        the order a visitor travelled it.
        """
        chain: list[str] = []
        try:
            request = response.request
            while request is not None:
                chain.append(request.url)
                request = request.redirected_from
        except Exception:  # noqa: BLE001
            return (requested,)
        return tuple(reversed(chain))

    @staticmethod
    def _favicon_hash(page: Any, icon_href: str) -> str:
        """Hash of the site icon, for comparing against the brand's own.

        Fetched through the page's own request context so it inherits the same
        TLS tolerance and cookies as the capture, rather than opening a second
        client with different behaviour.
        """
        target = icon_href or page.url.rstrip("/") + "/favicon.ico"
        try:
            response = page.request.get(target, timeout=10000)
            if not response.ok:
                return ""
            body = response.body()
        except Exception as exc:  # noqa: BLE001 - never lose a capture over an icon
            # The least important artefact in the set. A site with no icon, a
            # malformed one, or one served from a host that refuses us is
            # ordinary, and none of it is worth failing a capture over.
            logger.debug("favicon fetch failed for %s: %s", target, exc)
            return ""
        return _digest(body) if body else ""

    def _agent_version(self) -> str:
        try:
            return f"{self.name}/{self._browser.version}"
        except Exception:  # noqa: BLE001
            return self.name

    def _attach_har(self, result: CaptureResult, har_path: Path, context: Any) -> CaptureResult:
        """Close the context so the HAR flushes, then attach it.

        Playwright writes the HAR on context close and not before, so the
        ordering here is forced: close, read, attach. The caller's ``finally``
        closes again, which is a no-op.
        """
        try:
            context.close()
            data = har_path.read_bytes()
        except Exception as exc:  # noqa: BLE001 - a missing HAR loses one artefact
            logger.info("har capture failed: %s", exc)
            return result
        finally:
            self._cleanup(har_path)

        if not data:
            return result
        return replace(
            result,
            artifacts=(
                *result.artifacts,
                CaptureArtifact(
                    kind="har",
                    data=data,
                    content_type="application/json",
                    note="Network log (HAR), response bodies omitted",
                    note_ar="سجل الشبكة، بدون محتوى الاستجابات",
                ),
            ),
        )

    @staticmethod
    def _cleanup(har_path: Path) -> None:
        try:
            har_path.unlink(missing_ok=True)
            har_path.parent.rmdir()
        except OSError:
            logger.debug("could not remove temporary har directory", exc_info=True)

    def _failed(self, url: str, *, reason: str, reason_ar: str) -> CaptureResult:
        """A failed capture is evidence of the attempt (FR-CAP-08)."""
        return CaptureResult(
            url=url,
            succeeded=False,
            artifacts=(
                CaptureArtifact(
                    kind="capture_failure",
                    data=json.dumps(
                        {"url": url, "reason": reason, "at": timezone.now().isoformat()},
                        indent=2,
                    ).encode(),
                    content_type="application/json",
                    note="Capture failure",
                    note_ar="فشل الالتقاط",
                ),
            ),
            captured_at=timezone.now(),
            agent_version=self._agent_version(),
            synthetic=False,
            error=reason,
            error_ar=reason_ar,
        )
