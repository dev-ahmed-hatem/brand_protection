"""Absolute URLs for links that leave the system.

A link in an email is not a path. Every outbound message in this platform was
written with a path in it — ``/reset-password?token=…``,
``/escalations/decide/<token>`` — and a path in an email client is nothing at
all: it resolves against the mail provider's own origin, or against nothing.
The bug is silent in development, because the mock transport delivers to an
in-memory list where a broken link looks exactly like a working one.

So joining the two is one function, and it refuses rather than guessing. A
deployment that has not set ``PUBLIC_APP_URL`` fails on the first link it
tries to build, which is noisy and early, rather than sending a thousand
unclickable password resets.

Locale is carried in the path, not a cookie (see ``frontend/src/proxy.ts``), so
a link to a specific screen has to name the language it was written in — which
is why :func:`app_url` takes one and defaults to the platform language rather
than letting the recipient's browser decide.
"""

from __future__ import annotations

from urllib.parse import urlencode

from django.conf import settings

#: Locales the frontend serves. Mirrors ``LANGUAGES`` in settings; kept as a
#: tuple here so a bad value is caught before it reaches a URL.
LOCALES = ("en", "ar")


def base_url() -> str:
    """The frontend origin, without a trailing slash."""
    configured = (getattr(settings, "PUBLIC_APP_URL", "") or "").strip().rstrip("/")
    if not configured:
        raise RuntimeError(
            "PUBLIC_APP_URL is not set, so no absolute link can be built. "
            "Every outbound email carries one; a relative path in an email is "
            "not a link. Set it to the origin the browser reaches the "
            "frontend on, with no trailing slash."
        )
    return configured


def absolute_url(path: str, **query: object) -> str:
    """Join ``path`` onto the public origin.

    ``path`` is taken as-is apart from a leading slash, so a caller that
    already holds a locale-prefixed path keeps it. Query values that are
    ``None`` are dropped rather than rendered as the string "None".
    """
    url = f"{base_url()}/{path.lstrip('/')}"
    pairs = {k: v for k, v in query.items() if v is not None}
    if pairs:
        separator = "&" if "?" in url else "?"
        url = f"{url}{separator}{urlencode({k: str(v) for k, v in pairs.items()})}"
    return url


def app_url(path: str, *, locale: str = "", **query: object) -> str:
    """An absolute URL to a localised screen.

    Every frontend route lives under ``/[locale]``. A link that omits it is
    redirected by the proxy, which works for a page that exists at the default
    locale and 404s for one that does not — so the locale is added here rather
    than left to a redirect.
    """
    chosen = locale if locale in LOCALES else (settings.LANGUAGE_CODE or "en")
    if chosen not in LOCALES:
        chosen = "en"
    return absolute_url(f"/{chosen}/{path.lstrip('/')}", **query)
