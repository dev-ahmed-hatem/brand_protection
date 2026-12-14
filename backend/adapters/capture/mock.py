"""Deterministic mock page capture.

Produces the full artefact set a real capture would — full-page and viewport
screenshots, DOM, headers, HAR, TLS — as genuine bytes, so everything
downstream is exercised for real: hashing, the evidence chain, per-tenant
encryption, size accounting, and verification. The only thing that is fake is
where the bytes came from.

The screenshots are real PNG files, generated pixel by pixel rather than
copied from a fixture, so a case screen shows a plausible page mock-up rather
than a broken-image icon, and ``byte_size`` is a real number. They are built
without Pillow: a hand-assembled PNG costs forty lines and saves a dependency
that would otherwise be installed solely to draw rectangles.
"""

from __future__ import annotations

import json
import struct
import zlib
from datetime import timedelta

from django.utils import timezone

from adapters.base import AdapterHealth, MockCallLog, rng_for, seed_for
from adapters.capture.base import BaseCaptureProvider, CaptureArtifact, CaptureResult

AGENT_VERSION = "mock-capture/1.0"

#: Page archetypes, and how often each turns up. Deliberately weighted: most
#: look-alike domains are parked, and a live credential-harvesting page is the
#: minority case that matters most.
ARCHETYPES = [
    ("parked", 0.34),
    ("cloned_login", 0.22),
    ("live_content", 0.18),
    ("redirect_to_legitimate", 0.10),
    ("error", 0.09),
    ("unreachable", 0.07),
]

LOGIN_FIELD_SETS = [
    ("username", "password", "remember"),
    ("email", "password"),
    ("user_id", "pin", "otp"),
    ("iqama", "password"),
    ("card_number", "expiry", "cvv"),
]

PARKED_TITLES = [
    "This domain may be for sale",
    "Welcome to nginx!",
    "Apache2 Default Page",
    "Buy this domain",
    "Coming soon",
]

SERVER_HEADERS = [
    ("nginx/1.24.0", "cloudflare"),
    ("Apache/2.4.57 (Ubuntu)", ""),
    ("LiteSpeed", ""),
    ("Microsoft-IIS/10.0", ""),
]


class MockCaptureProvider(BaseCaptureProvider):
    """Synthetic but structurally complete captures."""

    name = "mock-capture"
    synthetic = True

    def __init__(self) -> None:
        self.log = MockCallLog()

    def health(self) -> AdapterHealth:
        return AdapterHealth(
            name=self.name,
            status="degraded",
            detail="Synthetic captures — no browser is configured",
            detail_ar="لقطات اصطناعية — لا يوجد متصفح مُهيأ",
            last_success_at=timezone.now(),
            synthetic=True,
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
        self.log.record("capture", url=url, tenant_id=tenant_id)

        host = _host_of(url)
        archetype = self._archetype(host)
        rng = rng_for("capture", host)
        now = timezone.now()

        if archetype == "unreachable":
            return self._failed(
                url,
                host,
                reason="connection timed out after 30s",
                reason_ar="انتهت مهلة الاتصال بعد ٣٠ ثانية",
            )

        status_code = 200 if archetype != "error" else rng.choice([403, 500, 502, 503])
        title = self._title(host, archetype)
        has_login = archetype == "cloned_login"
        fields = (
            LOGIN_FIELD_SETS[seed_for("fields", host) % len(LOGIN_FIELD_SETS)]
            if has_login
            else ()
        )

        dom = self._dom(host, archetype, title, fields)
        headers = self._headers(host, status_code)
        har = self._har(url, host, status_code)
        tls = self._tls_summary(host)

        full_png = _png(
            width=360,
            height=240,
            seed=seed_for("png-full", host),
            archetype=archetype,
        )
        viewport_png = _png(
            width=360,
            height=120,
            seed=seed_for("png-view", host),
            archetype=archetype,
        )

        artifacts = (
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
                data=dom.encode(),
                content_type="text/plain",
                note="Serialised DOM, stored inert",
                note_ar="نسخة من بنية الصفحة، مخزّنة بشكل غير قابل للتنفيذ",
            ),
            CaptureArtifact(
                kind="headers",
                data=json.dumps(headers, indent=2).encode(),
                content_type="application/json",
                note="Response headers",
                note_ar="ترويسات الاستجابة",
            ),
            CaptureArtifact(
                kind="har",
                data=json.dumps(har).encode(),
                content_type="application/json",
                note="Network log",
                note_ar="سجل الشبكة",
            ),
            CaptureArtifact(
                kind="tls",
                data=json.dumps(tls, indent=2).encode(),
                content_type="application/json",
                note="Certificate summary",
                note_ar="ملخص الشهادة",
            ),
        )

        redirects = self._redirects(url, host, archetype)

        return CaptureResult(
            url=url,
            succeeded=True,
            artifacts=artifacts,
            status_code=status_code,
            final_url=redirects[-1] if redirects else url,
            redirect_chain=redirects,
            title=title,
            has_login_form=has_login,
            has_password_field=has_login and any("pass" in f or "pin" in f for f in fields),
            form_field_names=fields,
            dom_fingerprint=f"{seed_for('domfp', host, archetype):016x}",
            favicon_hash=f"{seed_for('favicon', host):016x}",
            phash=self._phash(host, archetype, reference_phashes),
            looks_parked=archetype == "parked",
            redirects_to_legitimate=archetype == "redirect_to_legitimate",
            captured_at=now,
            duration_ms=rng.randint(420, 4800),
            agent_version=AGENT_VERSION,
            synthetic=True,
            metadata={"archetype": archetype, "synthetic": True},
        )

    # ── Internals ─────────────────────────────────────────────────────────

    def _archetype(self, host: str) -> str:
        """Pick an archetype by weight, deterministically for this host."""
        roll = (seed_for("archetype", host) % 10_000) / 10_000
        cumulative = 0.0
        for name, weight in ARCHETYPES:
            cumulative += weight
            if roll < cumulative:
                return name
        return ARCHETYPES[-1][0]

    def _failed(self, url: str, host: str, *, reason: str, reason_ar: str) -> CaptureResult:
        """A failed capture still produces evidence.

        FR-CAP has `capture_failure` as an evidence kind for exactly this: a
        domain that refuses connections is an observation, and a case with no
        evidence at all cannot be explained later.
        """
        payload = {
            "url": url,
            "error": reason,
            "attemptedAt": timezone.now().isoformat(),
            "agent": AGENT_VERSION,
            "synthetic": True,
        }
        return CaptureResult(
            url=url,
            succeeded=False,
            artifacts=(
                CaptureArtifact(
                    kind="capture_failure",
                    data=json.dumps(payload, indent=2).encode(),
                    content_type="application/json",
                    note=reason,
                    note_ar=reason_ar,
                ),
            ),
            captured_at=timezone.now(),
            agent_version=AGENT_VERSION,
            synthetic=True,
            error=reason,
            error_ar=reason_ar,
            metadata={"archetype": "unreachable", "synthetic": True},
        )

    def _title(self, host: str, archetype: str) -> str:
        brand = host.split(".")[0].replace("-", " ").title()
        if archetype == "parked":
            return PARKED_TITLES[seed_for("parked", host) % len(PARKED_TITLES)]
        if archetype == "cloned_login":
            return f"{brand} | Sign in to your account"
        if archetype == "error":
            return "502 Bad Gateway"
        if archetype == "redirect_to_legitimate":
            return brand
        return f"{brand} — Official Website"

    def _dom(self, host: str, archetype: str, title: str, fields: tuple[str, ...]) -> str:
        """A serialised DOM, as text.

        Returned as a string that is stored and displayed escaped, never
        parsed or rendered (FR-CAP-06). The mock includes a credential form
        for the cloned-login archetype because that is the structure the
        textual-similarity rules in FR-SCORE-08 are written against.
        """
        inputs = "\n".join(
            f'      <input type="{_input_type(f)}" name="{f}" id="{f}" />'
            for f in fields
        )
        form = (
            f"""    <form method="post" action="/auth/submit">
{inputs}
      <button type="submit">Sign in</button>
    </form>"""
            if fields
            else "    <p>This domain is parked.</p>"
        )

        return f"""<!DOCTYPE html>
<html lang="en">
  <head>
    <title>{title}</title>
    <meta name="generator" content="{AGENT_VERSION} synthetic capture" />
    <link rel="icon" href="/favicon.ico" />
  </head>
  <body data-archetype="{archetype}">
    <header><img src="/assets/logo.png" alt="{host}" /></header>
{form}
    <footer>&copy; {timezone.now().year} {host}</footer>
  </body>
</html>
"""

    def _headers(self, host: str, status_code: int) -> dict[str, object]:
        server, via = SERVER_HEADERS[seed_for("server", host) % len(SERVER_HEADERS)]
        headers = {
            ":status": status_code,
            "server": server,
            "content-type": "text/html; charset=utf-8",
            "date": timezone.now().strftime("%a, %d %b %Y %H:%M:%S GMT"),
            "x-synthetic-capture": "true",
        }
        if via:
            headers["cf-ray"] = f"{seed_for('ray', host):012x}-FRA"
            headers["via"] = via
        return headers

    def _har(self, url: str, host: str, status_code: int) -> dict[str, object]:
        rng = rng_for("har", host)
        entries = [
            {
                "startedDateTime": timezone.now().isoformat(),
                "time": rng.randint(80, 900),
                "request": {"method": "GET", "url": url},
                "response": {
                    "status": status_code,
                    "bodySize": rng.randint(1200, 48_000),
                },
            }
        ]
        for asset in ("/assets/logo.png", "/favicon.ico", "/styles.css"):
            entries.append(
                {
                    "startedDateTime": timezone.now().isoformat(),
                    "time": rng.randint(20, 220),
                    "request": {"method": "GET", "url": f"https://{host}{asset}"},
                    "response": {"status": 200, "bodySize": rng.randint(400, 9000)},
                }
            )
        return {
            "log": {
                "version": "1.2",
                "creator": {"name": AGENT_VERSION, "version": "1.0"},
                "entries": entries,
                "_synthetic": True,
            }
        }

    def _tls_summary(self, host: str) -> dict[str, object]:
        from adapters.feeds.mock import CERT_ISSUERS

        issuer = CERT_ISSUERS[seed_for("issuer", host) % len(CERT_ISSUERS)]
        not_before = timezone.now() - timedelta(days=seed_for("nb", host) % 80)
        return {
            "subject": f"CN={host}",
            "issuer": issuer,
            "notBefore": not_before.isoformat(),
            "notAfter": (not_before + timedelta(days=90)).isoformat(),
            "sans": [host, f"www.{host}"],
            "synthetic": True,
        }

    def _redirects(self, url: str, host: str, archetype: str) -> tuple[str, ...]:
        if archetype == "redirect_to_legitimate":
            # Strips the look-alike decoration to land on something that reads
            # like the genuine brand domain.
            brand = host.split(".")[0].split("-")[0].replace("secure", "").replace("my", "")
            return (url, f"https://www.{brand or 'brand'}.com.sa/")
        if seed_for("redir", host) % 5 == 0:
            return (url, f"https://{host}/index.php", f"https://{host}/auth/login")
        return ()

    def _phash(
        self, host: str, archetype: str, reference_phashes: tuple[str, ...]
    ) -> str:
        """A perceptual hash, near a reference hash for a cloned login page.

        This is the part that makes the mock useful rather than merely
        present: stage one of the visual ladder has to produce a *high*
        similarity for a clone and a low one for everything else, or the
        scoring engine cannot be demonstrated at all. For a cloned login the
        hash is derived by flipping a handful of bits in the reference, which
        is exactly what a near-duplicate image yields.
        """
        if archetype == "cloned_login" and reference_phashes:
            reference = reference_phashes[seed_for("ref", host) % len(reference_phashes)]
            try:
                value = int(reference, 16)
            except ValueError:
                return f"{seed_for('phash', host):016x}"
            rng = rng_for("phash-flip", host)
            # 2–7 bits of a 64-bit hash: a Hamming distance that reads as
            # "visually the same page" to any sane threshold.
            for _ in range(rng.randint(2, 7)):
                value ^= 1 << rng.randrange(64)
            return f"{value & 0xFFFFFFFFFFFFFFFF:016x}"
        return f"{seed_for('phash', host, archetype):016x}"


def _input_type(field: str) -> str:
    """Whether a form field would be rendered as a password input.

    Matters because the scoring engine distinguishes a login form from a
    credential form: a password or PIN field is what makes FR-SCORE-04 fire.
    """
    return "password" if any(t in field for t in ("pass", "pin", "cvv")) else "text"


def _host_of(url: str) -> str:
    stripped = url.split("://", 1)[-1]
    return stripped.split("/")[0].split("?")[0].lower()


# ── PNG generation ────────────────────────────────────────────────────────


#: Background and accent per archetype, so the archetype is visible at a
#: glance on a case screen rather than every thumbnail looking identical.
_PALETTE: dict[str, tuple[tuple[int, int, int], tuple[int, int, int]]] = {
    "parked": ((242, 242, 238), (168, 168, 160)),
    "cloned_login": ((248, 250, 252), (37, 99, 175)),
    "live_content": ((255, 255, 255), (22, 122, 96)),
    "redirect_to_legitimate": ((250, 250, 252), (120, 120, 140)),
    "error": ((250, 244, 244), (176, 58, 58)),
}


def _png(*, width: int, height: int, seed: int, archetype: str) -> bytes:
    """A small, valid PNG suggesting a page layout.

    Hand-assembled rather than drawn with Pillow. The point is a real file
    with real bytes and a real size — enough that the evidence pipeline is
    genuinely exercised and a thumbnail is not a broken image — and that does
    not justify a native imaging dependency in the install.
    """
    background, accent = _PALETTE.get(archetype, _PALETTE["live_content"])
    rng = rng_for("png", seed)

    # Block layout: a header bar, then a few content bands.
    bands: list[tuple[int, int, tuple[int, int, int]]] = [(0, 10, accent)]
    y = 18
    while y < height - 8:
        band_height = rng.randint(4, 12)
        shade = rng.randint(205, 238)
        bands.append((y, min(y + band_height, height), (shade, shade, shade + 4)))
        y += band_height + rng.randint(3, 10)

    if archetype == "cloned_login":
        # A centred form block, which is what makes the thumbnail legible as
        # a login page.
        bands.append((height // 3, height // 3 + 46, (255, 255, 255)))

    rows = bytearray()
    for row_index in range(height):
        colour = background
        for start, end, band_colour in bands:
            if start <= row_index < end:
                colour = band_colour
        rows.append(0)  # PNG filter type 0 for this scanline
        if archetype == "cloned_login" and height // 3 <= row_index < height // 3 + 46:
            # Indent the form block so it reads as a card, not a full band.
            margin = width // 4
            rows.extend(bytes(background) * margin)
            rows.extend(bytes(colour) * (width - 2 * margin))
            rows.extend(bytes(background) * margin)
        else:
            rows.extend(bytes(colour) * width)

    def chunk(tag: bytes, payload: bytes) -> bytes:
        return (
            struct.pack(">I", len(payload))
            + tag
            + payload
            + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)
        )

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)  # 8-bit RGB
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(bytes(rows), 6))
        + chunk(b"IEND", b"")
    )
