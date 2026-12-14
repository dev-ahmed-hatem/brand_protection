"""Page capture interface.

The contract is narrow on purpose: give it a URL, get back artefacts and the
observations a scoring rule needs. The real implementation will be Playwright
driving Chromium in a sandboxed container (ADR-005, Architecture §8); the mock
produces the same artefact set without a browser.

Two properties the interface guarantees regardless of implementation:

**Artefacts are bytes.** Not markup, not a DOM object — bytes, with a content
type. FR-CAP-06 requires captured content to be stored inert and never
rendered as executable content, and handing the caller a parsed document would
make that promise impossible to keep further up the stack.

**A failed capture is a result, not an exception.** A page that times out, or
refuses the connection, or serves a 500, is itself an observation worth
recording — ``capture_failure`` is a first-class evidence kind. Only a broken
*capturer* raises.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol, runtime_checkable

from adapters.base import Adapter, AdapterHealth


@dataclass(frozen=True, slots=True)
class CaptureArtifact:
    """One captured file. ``data`` is the plaintext bytes, pre-encryption."""

    kind: str  # matches apps.common.enums.EvidenceKind
    data: bytes
    content_type: str = "application/octet-stream"
    note: str = ""
    note_ar: str = ""

    @property
    def size(self) -> int:
        return len(self.data)


@dataclass(frozen=True, slots=True)
class CaptureResult:
    """Everything one capture observed."""

    url: str
    succeeded: bool
    artifacts: tuple[CaptureArtifact, ...] = ()

    status_code: int | None = None
    final_url: str = ""
    redirect_chain: tuple[str, ...] = ()
    title: str = ""

    # ── Observations the scoring rules consume (FR-SCORE-08) ──────────────
    #: The single most important one: a live credential input form on a page
    #: resembling the brand forces `high` or above (FR-SCORE-04).
    has_login_form: bool = False
    has_password_field: bool = False
    form_field_names: tuple[str, ...] = ()
    #: Structural fingerprint of the DOM, for comparing against a reference
    #: login page without comparing the text, which changes constantly.
    dom_fingerprint: str = ""
    favicon_hash: str = ""
    #: Perceptual hash of the full-page screenshot — stage one of the visual
    #: ladder (FR-SCORE-07), a cheap integer comparison with no model loaded.
    phash: str = ""
    #: Set when the page is a holding page rather than content.
    looks_parked: bool = False
    #: Set when the page simply redirects to the genuine brand site, which is
    #: a hosting state of its own (FR-DOM-09) and usually not abuse.
    redirects_to_legitimate: bool = False

    captured_at: datetime | None = None
    duration_ms: int = 0
    agent_version: str = ""
    synthetic: bool = False

    error: str = ""
    error_ar: str = ""
    metadata: dict[str, object] = field(default_factory=dict)


@runtime_checkable
class CaptureProvider(Protocol):
    name: str
    synthetic: bool

    def health(self) -> AdapterHealth: ...

    def capture(
        self,
        url: str,
        *,
        tenant_id: str,
        reference_phashes: tuple[str, ...] = (),
        legitimate_hosts: tuple[str, ...] = (),
        timeout_seconds: int = 30,
    ) -> CaptureResult:
        """Visit a URL and return its artefacts and observations.

        ``reference_phashes`` are the tenant's brand reference images, passed
        in so stage one of the visual ladder can be computed during the
        capture while the screenshot is already in memory — rather than
        re-reading it from the evidence store afterwards.

        ``legitimate_hosts`` are the tenant's own hostnames. A capture cannot
        decide ``redirects_to_legitimate`` without them: landing somewhere
        else is only reassuring if the somewhere else belongs to the client,
        and an adapter has no way to know that. Passed in rather than looked
        up because an adapter reaching into the tenant's data would put an
        unscoped query behind the row-level security boundary.
        """
        ...

    def render_pdf(self, html: str, *, base_url: str = "") -> bytes:
        """Render a trusted HTML document to PDF bytes.

        ADR-005: the browser that captures pages is also the report renderer.
        That removes a component, and it is what makes Arabic right-to-left
        reports practical — a PDF toolkit with its own layout engine is where
        bidirectional text usually goes wrong.

        Unlike :meth:`capture`, the HTML here is ours: a report template
        rendered by Jinja2. Nothing from a captured look-alike is ever passed
        to this method, which is why it may be given a document rather than a
        URL.
        """
        ...


class BaseCaptureProvider(Adapter):
    name = "capture"

    def capture(
        self,
        url: str,
        *,
        tenant_id: str,
        reference_phashes: tuple[str, ...] = (),
        legitimate_hosts: tuple[str, ...] = (),
        timeout_seconds: int = 30,
    ) -> CaptureResult:
        raise NotImplementedError(f"{self.name} does not implement capture")

    def render_pdf(self, html: str, *, base_url: str = "") -> bytes:
        raise NotImplementedError(f"{self.name} does not implement PDF rendering")
