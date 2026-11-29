"""Session policy enforcement.

Four reasons a live session stops being valid, all of them checked on every
request because each one is a case where the cookie is still present and still
cryptographically fine:

* the absolute lifetime has elapsed (PlatformSettings.session.absoluteHours);
* it has been idle too long (``idleMinutes``);
* the user's role changed under it (``invalidateOnRoleChange``);
* somebody revoked it from the security screen (NFR-SEC-05).

Django's own ``SESSION_COOKIE_AGE`` covers only the first. The rest need to be
evaluated here, and they need to produce a *distinguishable* response, because
the console routes an expired session to ``/session-expired`` and must not
confuse it with a permission error.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from django.conf import settings
from django.contrib.auth import logout
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.utils import timezone

from .services import (
    SESSION_LAST_SEEN,
    SESSION_ROLE_EPOCH,
    SESSION_STARTED_AT,
    UserSession,
    session_fingerprint,
    touch_session,
)

#: Paths that must never be refused for an expired session, or signing back in
#: becomes impossible: the sign-in endpoints themselves, and the health probe.
_EXEMPT_PREFIXES = ("/api/v1/auth/", "/api/v1/health", "/admin/login", "/static/")


class SessionPolicyMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        user = getattr(request, "user", None)

        if user is None or not user.is_authenticated:
            return self.get_response(request)

        if request.path.startswith(_EXEMPT_PREFIXES):
            return self.get_response(request)

        reason = self._expiry_reason(request)
        if reason is not None:
            logout(request)
            return self._expired(request, reason)

        request.session[SESSION_LAST_SEEN] = timezone.now().isoformat()
        touch_session(request)

        return self.get_response(request)

    def _expiry_reason(self, request: HttpRequest) -> str | None:
        session = request.session
        now = timezone.now()

        started = _parse(session.get(SESSION_STARTED_AT))
        if started is not None:
            age_hours = (now - started).total_seconds() / 3600
            if age_hours >= settings.SESSION_ABSOLUTE_HOURS:
                return "absolute_timeout"

        last_seen = _parse(session.get(SESSION_LAST_SEEN))
        if last_seen is not None:
            idle_minutes = (now - last_seen).total_seconds() / 60
            if idle_minutes >= settings.SESSION_IDLE_MINUTES:
                return "idle_timeout"

        if settings.SESSION_INVALIDATE_ON_ROLE_CHANGE:
            minted_under = session.get(SESSION_ROLE_EPOCH)
            if minted_under is not None and minted_under != request.user.role_epoch:
                return "role_changed"

        # A session revoked from another device: the Django session row is
        # deleted by the revoke, but a cached cookie can still arrive first.
        fingerprint = session_fingerprint(session.session_key)
        if UserSession.objects.filter(
            session_key_fingerprint=fingerprint, revoked_at__isnull=False
        ).exists():
            return "revoked"

        return None

    def _expired(self, request: HttpRequest, reason: str) -> HttpResponse:
        if request.path.startswith("/api/"):
            return JsonResponse(
                {
                    "code": "session_expired",
                    "message": _MESSAGES[reason][0],
                    "messageAr": _MESSAGES[reason][1],
                    "detail": {"reason": reason},
                },
                status=401,
            )
        from django.shortcuts import redirect

        return redirect("/en/session-expired")


_MESSAGES: dict[str, tuple[str, str]] = {
    "absolute_timeout": (
        "Your session reached its maximum length. Sign in again.",
        "انتهت المدة القصوى للجلسة. سجّل الدخول من جديد.",
    ),
    "idle_timeout": (
        "You were signed out after a period of inactivity.",
        "تم تسجيل خروجك بعد فترة من عدم النشاط.",
    ),
    "role_changed": (
        "Your permissions changed. Sign in again to continue.",
        "تم تغيير صلاحياتك. سجّل الدخول من جديد للمتابعة.",
    ),
    "revoked": (
        "This session was signed out from another device.",
        "تم إنهاء هذه الجلسة من جهاز آخر.",
    ),
}


def _parse(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


#: Chooses which seeded account an unauthenticated request is answered as.
#: Read only while the development bypass is on — see ``_default_user``.
_DEV_AS_HEADER = "X-Dev-As"


class DevAutoSignInMiddleware:
    """Treat an unauthenticated request as a chosen seeded user. Development only.

    Why this exists: walking a seeded demonstration environment meant signing
    in at every identity switch, and a session that idled out mid-walkthrough
    sent you back to the sign-in screen. With this installed, every page is
    reachable with no credential at all.

    Three properties make it a development tool rather than a back door:

    * It is installed by ``config/settings/dev.py`` only, so a production
      process does not load it. The ``DEBUG and DEV_AUTH_BYPASS`` check below
      is therefore the second lock, not the first.
    * It assigns ``request.user`` and asks for a CSRF token. No session is
      created, no ``UserSession`` row is tracked and no audit record is
      written — so browsing does not bury the seeded audit trail under
      thousands of synthetic sign-ins, which is the screen a demonstration
      most needs to be legible.
    * It never overrides a real session. A genuine sign-in — including one
      from ``/api/v1/auth/dev-sign-in?as=…`` — wins, which is what makes
      switching identity work: the cookie you hold beats the default here.

    Ordering is load-bearing. It must sit *after* ``SessionPolicyMiddleware``,
    which returns early for an unauthenticated request and so does not try to
    expire or touch the session this middleware is about to fabricate a user
    for; and *before* ``PrincipalContextMiddleware``, which reads
    ``request.user`` to resolve and bind the principal.
    """

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        if not self._enabled():
            return self.get_response(request)

        existing = getattr(request, "user", None)
        if existing is not None and existing.is_authenticated:
            return self.get_response(request)

        user = self._default_user(request)
        if user is not None:
            request.user = user
            self._ensure_csrf_cookie(request)

        return self.get_response(request)

    @staticmethod
    def _ensure_csrf_cookie(request: HttpRequest) -> None:
        """Give the fabricated identity a CSRF cookie, so it can post.

        ``session_auth`` carries ``csrf = True``: the cookie path is
        CSRF-protected, which is correct and not negotiable. The token
        normally arrives because ``login()`` rotates it on a real sign-in —
        and this middleware deliberately never logs anybody in. The result
        was a bypass that could read every screen and submit no form: every
        mutation came back ``CSRF check Failed``, which reads as a broken
        feature rather than as a missing cookie.

        ``get_token`` marks the cookie for update; ``CsrfViewMiddleware``
        writes it on the way out, which works because that middleware sits
        above this one and so its ``process_response`` runs after. The
        frontend then echoes the cookie back as ``X-CSRFToken`` the way it
        does for a real session, and nothing else has to know the difference.

        This is not a weakening of CSRF: the check still runs and still
        requires the header to match the cookie. It only supplies the cookie
        that a sign-in would have supplied, under the same two locks as the
        rest of this class.
        """
        from django.middleware.csrf import get_token

        get_token(request)

    @staticmethod
    def _enabled() -> bool:
        return bool(settings.DEBUG and getattr(settings, "DEV_AUTH_BYPASS", False))

    @staticmethod
    def _default_user(request: HttpRequest):  # type: ignore[no-untyped-def]
        """The identity an unauthenticated request is treated as.

        Resolved per request rather than cached, so changing
        ``DEV_AUTH_USER`` takes effect on the next reload instead of needing
        a restart. Returns ``None`` — leaving the request anonymous and
        producing the ordinary 401 — when the account does not exist or is not
        active, because a confusing 500 is worse than the refusal the product
        would normally give.

        ``X-Dev-As`` wins over ``DEV_AUTH_USER`` when present. One setting
        cannot serve both surfaces: the console needs an operator and the
        portal needs a tenant user, so whichever one ``DEV_AUTH_USER`` names,
        the other surface is unreachable without signing in. The frontend's
        proxy sets the header per URL section (``src/proxy.ts``), which makes
        /console and /portal both reachable in the same browser with no
        session at all.

        Trusting a request header to choose an identity is only safe because
        it is read nowhere else: ``_enabled()`` has already required both
        ``DEBUG`` and ``DEV_AUTH_BYPASS``, and a production process does not
        install this middleware in the first place.
        """
        from .models import User, UserStatus
        from .services import DEV_IDENTITIES

        configured = (
            request.headers.get(_DEV_AS_HEADER)
            or getattr(settings, "DEV_AUTH_USER", "")
            or "layla"
        )
        key = str(configured).strip().lower()
        email = DEV_IDENTITIES.get(key, key)

        return User.objects.filter(email=email, status=UserStatus.ACTIVE).first()
