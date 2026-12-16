"""Evidence endpoints.

Reads verify the hash on every access (FR-CAP-03), and textual artefacts are
returned as text for the UI to escape — never as markup to render, which
FR-CAP-06 forbids.
"""

from __future__ import annotations

from django.http import HttpRequest, HttpResponse

from apps.accounts.permissions import require
from apps.common.auth import operator_scope, session_auth
from apps.common.context import tenant_context
from apps.common.errors import NotFound
from apps.common.schemas import CamelRouter

from . import services
from .models import EvidenceObject

evidence_router = CamelRouter(auth=session_auth)

#: Kinds that may be served inline as an image, and the types they may carry.
#:
#: The allowlist is the control. A screenshot is the one captured artefact that
#: can be shown to a reviewer *as what it is* — a browser decoding a PNG runs
#: nothing — but only if what arrives really is an image. So the kind is
#: checked, the stored content type is checked against this list, and the
#: response carries nosniff so a mislabelled file cannot be re-interpreted as
#: markup. Everything else keeps going out as an attachment under a sandboxing
#: CSP (FR-CAP-06).
_INLINE_IMAGE_KINDS = frozenset({"screenshot_full", "screenshot_viewport"})
_INLINE_IMAGE_TYPES = frozenset({"image/png", "image/jpeg", "image/webp"})

#: File extension per evidence kind, for the download filename.
_EXTENSIONS = {
    "screenshot_full": "png",
    "screenshot_viewport": "png",
    "dom": "txt",
    "headers": "json",
    "har": "json",
    "tls": "json",
    "rdap": "json",
    "dns": "json",
    "capture_failure": "json",
}


def _load(evidence_id: str) -> EvidenceObject:
    obj = (
        EvidenceObject.objects.filter(pk=evidence_id)
        .select_related("case", "tenant")
        .first()
    )
    if obj is None:
        raise NotFound(f"No evidence object {evidence_id}")
    return obj


@evidence_router.get("/{evidence_id}", response=dict)
def get_evidence(request: HttpRequest, evidence_id: str):  # type: ignore[no-untyped-def]
    require("findings.view_own_tenant")

    with operator_scope(request, reason="evidence detail"):
        obj = _load(evidence_id)

    with tenant_context(str(obj.tenant_id)):
        from apps.cases.serializers import evidence_out

        return evidence_out(_load(evidence_id), include_payload=True)


@evidence_router.get("/{evidence_id}/verify", response=dict)
def verify(request: HttpRequest, evidence_id: str):  # type: ignore[no-untyped-def]
    """Re-hash one object and report the result.

    Returns a verdict rather than raising on a mismatch: "this object no
    longer verifies" is the answer the screen asked for, and turning it into
    a 500 would make the integrity screen unable to show the one thing it
    exists to show.
    """
    require("findings.view_own_tenant")

    with operator_scope(request, reason="evidence verification"):
        obj = _load(evidence_id)

    with tenant_context(str(obj.tenant_id)):
        obj = _load(evidence_id)
        try:
            services.read_plaintext(obj, verify=True)
        except Exception as exc:  # noqa: BLE001
            return {
                "id": str(obj.pk),
                "verified": False,
                "sha256": obj.sha256,
                "problem": str(exc),
            }
        return {"id": str(obj.pk), "verified": True, "sha256": obj.sha256}


@evidence_router.get("/{evidence_id}/download")
def download(request: HttpRequest, evidence_id: str) -> HttpResponse:
    """Serve the decrypted bytes.

    Always as an attachment, with nosniff and a sandboxing CSP: a captured
    page is hostile content, and a browser that decided to render it inline
    would be doing exactly what FR-CAP-06 forbids.
    """
    require("findings.view_own_tenant")

    with operator_scope(request, reason="evidence download"):
        obj = _load(evidence_id)

    with tenant_context(str(obj.tenant_id)):
        obj = _load(evidence_id)
        payload = services.read_plaintext(obj, verify=True)

        from apps.audit.services import record

        record(
            category="data_access",
            action="evidence.downloaded",
            action_ar="تنزيل دليل",
            object_type="evidence_object",
            object_id=str(obj.pk),
            tenant_id=str(obj.tenant_id),
            after=f"{obj.kind} {obj.byte_size} bytes",
        )

        extension = _EXTENSIONS.get(obj.kind, "bin")
        filename = f"{obj.kind}-{obj.sha256[:12]}.{extension}"

        response = HttpResponse(
            payload, content_type=obj.content_type or "application/octet-stream"
        )
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        response["X-Content-Type-Options"] = "nosniff"
        response["Content-Security-Policy"] = "default-src 'none'; sandbox"
        return response


@evidence_router.get("/{evidence_id}/image")
def image(request: HttpRequest, evidence_id: str) -> HttpResponse:
    """Serve a captured screenshot inline, for a reviewer to look at.

    The one evidence artefact that can safely be *shown* rather than
    downloaded. The case screen used to draw a schematic in its place — a
    hand-drawn SVG of a login form — which was honest about being a diagram and
    was still the client's primary visual proof on their own case page.

    Why this is not the FR-CAP-06 rule being relaxed: that rule forbids
    rendering captured *markup*, because markup executes. A PNG does not. The
    three controls that keep the distinction real are all here — the kind must
    be a screenshot, the stored content type must be an image type, and the
    response carries ``nosniff`` so a file mislabelled as PNG cannot be
    re-interpreted as HTML by a browser trying to be helpful. A kind or type
    outside the allowlist is refused rather than downgraded to an attachment,
    because a caller asking for an image and getting a file has been told
    something false about what it holds.

    Audited as a data access like every other evidence read: looking at a
    screenshot is reading evidence, whatever element it arrives in.
    """
    require("findings.view_own_tenant")

    with operator_scope(request, reason="evidence image"):
        obj = _load(evidence_id)

    with tenant_context(str(obj.tenant_id)):
        obj = _load(evidence_id)

        if obj.kind not in _INLINE_IMAGE_KINDS:
            raise NotFound(
                f"Evidence of kind {obj.kind} is not an image. Textual and "
                f"structured artefacts are served by the download endpoint, "
                f"which hands them over as inert attachments."
            )

        content_type = obj.content_type or "image/png"
        if content_type not in _INLINE_IMAGE_TYPES:
            raise NotFound(
                f"This artefact is stored as {content_type!r}, which is not an "
                f"image type. It is not served inline."
            )

        payload = services.read_plaintext(obj, verify=True)

        from apps.audit.services import record

        record(
            category="data_access",
            action="evidence.viewed",
            action_ar="عرض دليل",
            object_type="evidence_object",
            object_id=str(obj.pk),
            tenant_id=str(obj.tenant_id),
            after=f"{obj.kind} {obj.byte_size} bytes, inline",
        )

        response = HttpResponse(payload, content_type=content_type)
        response["X-Content-Type-Options"] = "nosniff"
        # No script, no frame, no network: an image response has no legitimate
        # use for any of them, and saying so costs nothing.
        response["Content-Security-Policy"] = "default-src 'none'; img-src 'self'; sandbox"
        # Private: evidence is tenant data behind a session, and a shared cache
        # holding it is a cross-tenant leak waiting for a proxy.
        response["Cache-Control"] = "private, max-age=300"
        return response


@evidence_router.get("/case/{case_id}/chain", response=dict)
def verify_case_chain(request: HttpRequest, case_id: str):  # type: ignore[no-untyped-def]
    """Verify a whole case's evidence chain (FR-CAP-05)."""
    require("findings.view_own_tenant")

    from apps.cases.services import get_case

    with operator_scope(request, reason="evidence chain verification"):
        case = get_case(case_id)

    with tenant_context(str(case.tenant_id)):
        result = services.verify_case_chain(str(case.pk))
        return {
            "caseId": str(case.pk),
            "caseRef": case.ref,
            "checked": result.checked,
            "failed": result.failed,
            "passed": result.passed,
            "findings": result.findings,
        }
