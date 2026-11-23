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
