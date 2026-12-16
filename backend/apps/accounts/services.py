"""Authentication, enrolment and session services.

The sign-in sequence is deliberately three steps rather than one, because MFA
is mandatory for operator users (NFR-SEC-04) and an operator who has not
enrolled must be made to enrol rather than being let in:

    password  ->  (enrol | verify second factor)  ->  session

Between the first and second step the user is *not* logged in. The pending
state lives in the session under a short expiry and carries nothing but a user
id and a deadline, so a half-finished sign-in grants no access to anything.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, timedelta

import pyotp
from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.db import transaction
from django.http import HttpRequest
from django.utils import timezone

from apps.common import crypto
from apps.common.context import Principal, use_principal
from apps.common.enums import Role
from apps.common.errors import (
    AuthenticationRequired,
    Conflict,
    MfaRequired,
    NotFound,
    PermissionDenied,
    RateLimited,
    ValidationFailed,
)

from .models import (
    Invitation,
    LoginAttempt,
    MfaDevice,
    MfaMethod,
    PasswordResetToken,
    RecoveryCode,
    User,
    UserSession,
    UserStatus,
)

#: Sign-in throttle. Counted per email *and* per address, so one account
#: cannot be locked out from elsewhere by an attacker spraying it, and one
#: address cannot work through a list of accounts.
MAX_ATTEMPTS_PER_EMAIL = 8
MAX_ATTEMPTS_PER_IP = 25
THROTTLE_WINDOW = timedelta(minutes=15)

SESSION_PENDING_USER = "mfa_pending_user_id"
SESSION_PENDING_UNTIL = "mfa_pending_until"
SESSION_STARTED_AT = "session_started_at"
SESSION_LAST_SEEN = "session_last_seen"
SESSION_ROLE_EPOCH = "role_epoch"


@dataclass(frozen=True, slots=True)
class SignInResult:
    """What the caller must do next."""

    status: str  # authenticated | mfa_required | mfa_enrolment_required
    user: User | None = None
    methods: tuple[str, ...] = ()


# ── Step 1: password ──────────────────────────────────────────────────────


def _throttle(email: str, ip: str | None) -> None:
    since = timezone.now() - THROTTLE_WINDOW

    by_email = LoginAttempt.objects.filter(
        email=email.lower(), succeeded=False, at__gte=since
    ).count()
    if by_email >= MAX_ATTEMPTS_PER_EMAIL:
        raise RateLimited(
            "Too many failed sign-in attempts for this account. Try again in "
            "fifteen minutes or reset your password.",
            message_ar="محاولات دخول فاشلة كثيرة. حاول بعد خمس عشرة دقيقة.",
            retry_after=int(THROTTLE_WINDOW.total_seconds()),
        )

    if ip:
        by_ip = LoginAttempt.objects.filter(
            ip=ip, succeeded=False, at__gte=since
        ).count()
        if by_ip >= MAX_ATTEMPTS_PER_IP:
            raise RateLimited(
                "Too many failed sign-in attempts from this address.",
                message_ar="محاولات دخول فاشلة كثيرة من هذا العنوان.",
                retry_after=int(THROTTLE_WINDOW.total_seconds()),
            )


def _record_attempt(
    *, email: str, user: User | None, succeeded: bool, stage: str, request: HttpRequest
) -> None:
    from apps.common.middleware import client_ip

    LoginAttempt.objects.create(
        email=email.lower()[:254],
        user=user,
        succeeded=succeeded,
        stage=stage,
        ip=client_ip(request),
        user_agent=request.META.get("HTTP_USER_AGENT", "")[:255],
    )


# ── MFA policy ────────────────────────────────────────────────────────────
#
# Two questions that used to be one, and conflating them is what made the
# second factor all-or-nothing by deploy-time settings:
#
#   policy_requires_mfa(user)  — is the user COMPELLED to hold one?
#   mfa_required_for(user)     — does THIS sign-in need a code?
#
# The first is a floor set by somebody else: the deployment for operators
# (NFR-SEC-04), the deployment or the client's own policy for tenant users.
# The second is the floor OR the user's own choice, because a user who has
# enrolled a factor has asked to be challenged for it.
#
# Keeping them apart is what lets a portal user turn a second factor on for
# themselves — previously impossible, since MFA_TENANT_REQUIRED defaults to
# False and nothing else consulted the user — while still refusing to let an
# operator turn theirs off.
#
# There is deliberately no `mfa_opt_in` column. A confirmed device IS the
# opt-in: it is the same fact, it cannot drift out of step with the devices
# table the way a second flag would, and "turn it off" has an unambiguous
# meaning — remove the factor — rather than leaving a disabled secret on the
# account.


def mfa_available() -> bool:
    """Whether this deployment offers a second factor at all.

    Above both floors: with it off there is nothing to compel and nothing
    to opt into. See ``settings.MFA_ENABLED``.
    """
    return bool(settings.MFA_ENABLED)


def policy_requires_mfa(user: User) -> bool:
    """Whether a second factor is compelled for this account.

    The floor only. A user may hold one without being compelled to.
    """
    if not mfa_available():
        return False
    if user.is_operator:
        return bool(settings.MFA_OPERATOR_REQUIRED)
    if settings.MFA_TENANT_REQUIRED:
        return True
    return bool(user.tenant_id and user.tenant.mfa_required)


def mfa_enforced_by(user: User) -> str | None:
    """Which rule compels it, for a screen that has to explain the lock.

    ``role`` — operator accounts, mandatory platform-wide.
    ``deployment`` — this deployment compels it of every tenant user.
    ``tenant`` — this client compels it of its own users.
    ``None`` — nobody; the user decides.
    """
    if not mfa_available():
        return None
    if user.is_operator:
        return "role" if settings.MFA_OPERATOR_REQUIRED else None
    if settings.MFA_TENANT_REQUIRED:
        return "deployment"
    if user.tenant_id and user.tenant.mfa_required:
        return "tenant"
    return None


def mfa_required_for(user: User) -> bool:
    """Whether this sign-in has to clear a second factor.

    Policy, or the user's own standing choice. Enrolling IS the choice, so
    anyone holding a confirmed factor is challenged for it even where no
    policy compels them to hold one.
    """
    # `mfa_available()` first, and not merely because `policy_requires_mfa`
    # already checks it: the second half of this expression is the user's own
    # standing opt-in, and a confirmed device left over from before the
    # switch was thrown would otherwise still demand a code.
    return mfa_available() and (policy_requires_mfa(user) or user.mfa_enrolled)


def begin_sign_in(request: HttpRequest, *, email: str, password: str) -> SignInResult:
    """Verify a password and decide what the second step is.

    Returns rather than raising on the MFA paths, because "correct password,
    second factor outstanding" is a successful first step, not an error — and
    the console needs to route to a different screen for each of the two MFA
    outcomes.
    """
    from apps.common.middleware import client_ip

    email = email.strip().lower()
    _throttle(email, client_ip(request))

    user = authenticate(request, username=email, password=password)

    if user is None:
        existing = User.objects.filter(email=email).first()
        stage = "unknown_user" if existing is None else (
            "suspended" if existing.status != UserStatus.ACTIVE else "password"
        )
        _record_attempt(
            email=email, user=existing, succeeded=False, stage=stage, request=request
        )
        _audit_auth(
            "auth.sign_in_failed",
            "فشل تسجيل الدخول",
            user=existing,
            request=request,
            detail={"stage": stage},
        )
        # One message for every failure mode: which of "no such account",
        # "wrong password" and "suspended" applies is not something an
        # unauthenticated caller is entitled to learn.
        raise AuthenticationRequired(
            "Those credentials are not valid.",
            message_ar="بيانات الدخول غير صحيحة.",
        )

    assert isinstance(user, User)
    return start_session(request, user)


def start_session(request: HttpRequest, user: User) -> SignInResult:
    '''What happens once an identity is established, whatever established it.

    Split out of :func:`begin_sign_in` because a password is not the only
    way to arrive here: accepting an invitation also proves who somebody is
    and also has to decide whether a second factor is outstanding. Leaving
    that decision in the password path would have meant a second copy of
    the MFA routing on the invitation path — and the copy that forgets
    NFR-SEC-04 is the one that silently hands an operator a full session.
    '''
    email = user.email

    if not mfa_required_for(user):
        _complete_sign_in(request, user)
        return SignInResult(status="authenticated", user=user)

    devices = list(user.mfa_devices.filter(confirmed_at__isnull=False))
    if not devices:
        # Mandatory and not enrolled: no session is granted, but the pending
        # state is set so the enrolment screen knows who is enrolling.
        _set_pending(request, user)
        _record_attempt(
            email=email, user=user, succeeded=False, stage="mfa_enrolment",
            request=request,
        )
        return SignInResult(status="mfa_enrolment_required", user=user)

    _set_pending(request, user)
    _record_attempt(
        email=email, user=user, succeeded=False, stage="mfa", request=request
    )
    return SignInResult(
        status="mfa_required",
        user=user,
        methods=tuple(sorted({d.method for d in devices})),
    )


def _set_pending(request: HttpRequest, user: User) -> None:
    request.session[SESSION_PENDING_USER] = str(user.pk)
    request.session[SESSION_PENDING_UNTIL] = (
        timezone.now() + timedelta(minutes=settings.MFA_CHALLENGE_TTL_MINUTES)
    ).isoformat()


def pending_user(request: HttpRequest) -> User:
    """The user part-way through sign-in, or a refusal."""
    user_id = request.session.get(SESSION_PENDING_USER)
    until = request.session.get(SESSION_PENDING_UNTIL)

    if not user_id or not until:
        raise AuthenticationRequired(
            "Start again from the sign-in screen.",
            message_ar="ابدأ من جديد من شاشة تسجيل الدخول.",
        )

    if datetime.fromisoformat(until) <= timezone.now():
        clear_pending(request)
        raise AuthenticationRequired(
            "The verification window expired. Sign in again.",
            message_ar="انتهت مدة التحقق. سجّل الدخول من جديد.",
        )

    user = User.objects.filter(pk=user_id).first()
    if user is None or not user.is_active:
        clear_pending(request)
        raise AuthenticationRequired("Start again from the sign-in screen.")
    return user


def clear_pending(request: HttpRequest) -> None:
    request.session.pop(SESSION_PENDING_USER, None)
    request.session.pop(SESSION_PENDING_UNTIL, None)


# ── Step 2a: TOTP enrolment ───────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class TotpEnrolment:
    device_id: str
    secret: str
    uri: str


def begin_totp_enrolment(user: User, *, label: str = "Authenticator") -> TotpEnrolment:
    """Begin TOTP enrolment and hand back the provisioning URI.

    The device stays unconfirmed until a code from it verifies, so a failed
    enrolment cannot leave an account with a second factor nobody holds.

    An enrolment already in progress is resumed rather than replaced. Minting
    a fresh secret on every call would mean that reloading the enrolment
    screen silently invalidates the code the user has just scanned, and leave
    a trail of unconfirmed devices behind each reload.

    Refused outright where the deployment has no second factor. The profile
    screen stops offering it too, but that is presentation: this is the
    control (FR-RBAC-02). Letting somebody opt in while nothing challenges
    anyone else would leave one account needing an authenticator nobody has
    been told to set up.
    """
    if not mfa_available():
        raise Conflict(
            "Two-factor authentication is switched off in this deployment.",
            message_ar="المصادقة الثنائية معطّلة في هذا التثبيت.",
        )

    pending = (
        user.mfa_devices.filter(method=MfaMethod.TOTP, confirmed_at__isnull=True)
        .order_by("-added_at")
        .first()
    )
    if pending is not None and pending.secret_encrypted:
        secret = crypto.decrypt_with_master(pending.secret_encrypted)
        device = pending
    else:
        secret = pyotp.random_base32()
        device = MfaDevice.objects.create(
            user=user,
            label=label,
            method=MfaMethod.TOTP,
            secret_encrypted=crypto.encrypt_with_master(secret),
            is_primary=not user.mfa_devices.filter(confirmed_at__isnull=False).exists(),
        )
    uri = pyotp.TOTP(secret).provisioning_uri(
        name=user.email, issuer_name=settings.MFA_ISSUER
    )
    return TotpEnrolment(device_id=str(device.pk), secret=secret, uri=uri)


@transaction.atomic
def confirm_totp_enrolment(
    request: HttpRequest, user: User, *, device_id: str, code: str
) -> list[str]:
    """Confirm a device and return freshly minted recovery codes.

    Recovery codes are returned once, in plaintext, and stored only as keyed
    hashes. There is no way to show them again — which is the point, and the
    enrolment screen says so.
    """
    device = MfaDevice.objects.filter(pk=device_id, user=user).first()
    if device is None:
        raise NotFound("No such enrolment in progress")
    if device.confirmed:
        raise Conflict("That device is already confirmed")

    if not _totp_matches(device, code):
        raise ValidationFailed(
            "That code did not match. Codes expire every thirty seconds.",
            message_ar="الرمز غير صحيح. تنتهي صلاحية الرمز كل ثلاثين ثانية.",
            field="code",
        )

    device.confirmed_at = timezone.now()
    device.last_used_at = timezone.now()
    device.save(update_fields=["confirmed_at", "last_used_at"])

    user.mfa_enrolled = True
    user.save(update_fields=["mfa_enrolled", "updated_at"])

    codes = _mint_recovery_codes(user)

    _audit_auth("auth.mfa_enrolled", "تسجيل التحقق بخطوتين", user=user, request=request)
    return codes


@transaction.atomic
def reissue_recovery_codes(request: HttpRequest, user: User) -> list[str]:
    """Mint a fresh set of recovery codes, invalidating the unused old ones.

    Needed because codes get spent. Eight are issued at enrolment and each
    works once, so a user who has travelled with a dead phone twice is two
    codes from having no way back into their own account. Without this the
    only route to a new set is to disable the second factor and enrol again
    — which an operator may not do at all (NFR-SEC-04), and which anyone
    else should not have to do, because it means briefly standing the
    control down in order to maintain it.

    Unused codes are destroyed as the new ones are made, by
    :func:`_mint_recovery_codes`. That is the honest behaviour: a printed
    sheet somebody has lost confidence in stops working the moment its
    replacement is issued, rather than both sets being live.

    Refused for an account with no second factor, because recovery codes
    recover from the loss of one. Not a capability check — this is the
    caller's own account, and the only question is whether it has a factor
    to recover.
    """
    if not user.mfa_enrolled:
        raise Conflict(
            "Enrol a second factor before issuing recovery codes.",
            message_ar="سجّل عامل تحقق ثانياً قبل إصدار رموز الاسترداد.",
        )

    codes = _mint_recovery_codes(user)
    _audit_auth(
        "auth.recovery_codes_reissued",
        "إعادة إصدار رموز الاسترداد",
        user=user,
        request=request,
        detail={"count": len(codes)},
    )
    return codes


@transaction.atomic
def disable_mfa(request: HttpRequest, user: User, *, password: str) -> None:
    """Turn the second factor off for a user who was never compelled to hold one.

    Three things are deliberate here, and all three are what separate a
    security setting from a checkbox:

      · The floor is checked first, and the refusal names it. An operator —
        or a portal user whose client has raised its own floor — cannot opt
        out of a control somebody else set for them, so the request is
        refused rather than quietly ignored.
      · The current password is re-verified. Everything else on a settings
        screen can be undone; removing the second factor is the one action
        that permanently lowers the account's own defences, and an unlocked
        laptop should not be enough to do it.
      · Every other session is revoked. If this was done by somebody who had
        walked up to a signed-in browser, the sessions they might also hold
        go with it, and the account's owner is signed out somewhere they will
        notice.

    The devices and the unused recovery codes go together. A disabled factor
    that leaves a usable secret behind is not disabled, it is hidden.
    """
    if policy_requires_mfa(user):
        raise ValidationFailed(
            "Two-factor sign-in is required for this account and cannot be "
            "turned off here.",
            message_ar="التحقق بخطوتين إلزامي لهذا الحساب ولا يمكن إيقافه من هنا.",
            field="enabled",
        )

    if not user.mfa_enrolled:
        raise Conflict("Two-factor sign-in is already off")

    if not user.check_password(password):
        # ValidationFailed, not AuthenticationRequired. The session is valid
        # and stays valid; it is the re-authentication that failed. A 401
        # here is indistinguishable from "your session expired" to every
        # client guard that reads the status code, which would sign the user
        # out of a screen they are entitled to be on. Same choice, and the
        # same reasoning, as `change_password` below.
        raise ValidationFailed(
            "That password is not correct.",
            message_ar="كلمة المرور غير صحيحة.",
            field="password",
        )

    user.mfa_devices.all().delete()
    user.recovery_codes.all().delete()
    user.mfa_enrolled = False
    user.save(update_fields=["mfa_enrolled", "updated_at"])

    revoked = revoke_all_sessions(
        user, reason="mfa_disabled", except_key=request.session.session_key
    )

    _audit_auth(
        "auth.mfa_disabled",
        "إيقاف التحقق بخطوتين",
        user=user,
        request=request,
        detail={"sessionsRevoked": revoked},
    )


def _mint_recovery_codes(user: User, *, count: int = 8) -> list[str]:
    user.recovery_codes.filter(used_at__isnull=True).delete()
    codes: list[str] = []
    for _ in range(count):
        code = crypto.new_token(8)
        codes.append(code)
        RecoveryCode.objects.create(
            user=user, code_fingerprint=crypto.token_fingerprint(code)
        )
    return codes


def _totp_matches(device: MfaDevice, code: str) -> bool:
    if not device.secret_encrypted:
        return False
    secret = crypto.decrypt_with_master(device.secret_encrypted)
    return pyotp.TOTP(secret).verify(
        code.strip().replace(" ", ""), valid_window=settings.MFA_TOTP_SKEW_STEPS
    )


# ── Step 2b: verification ─────────────────────────────────────────────────


def complete_sign_in_with_totp(request: HttpRequest, *, code: str) -> User:
    user = pending_user(request)

    for device in user.mfa_devices.filter(
        method=MfaMethod.TOTP, confirmed_at__isnull=False
    ):
        if _totp_matches(device, code):
            device.last_used_at = timezone.now()
            device.save(update_fields=["last_used_at"])
            _complete_sign_in(request, user)
            return user

    if _consume_recovery_code(user, code):
        _complete_sign_in(request, user)
        _audit_auth(
            "auth.recovery_code_used", "استخدام رمز استرداد", user=user, request=request
        )
        return user

    _record_attempt(
        email=user.email, user=user, succeeded=False, stage="mfa", request=request
    )
    raise MfaRequired(
        "That verification code is not valid.",
        message_ar="رمز التحقق غير صحيح.",
        field="code",
    )


def _consume_recovery_code(user: User, code: str) -> bool:
    fingerprint = crypto.token_fingerprint(code.strip())
    # Marked used with a conditional update so two concurrent requests cannot
    # both spend the same single-use code.
    updated = RecoveryCode.objects.filter(
        user=user, code_fingerprint=fingerprint, used_at__isnull=True
    ).update(used_at=timezone.now())
    return updated == 1


@transaction.atomic
def _complete_sign_in(request: HttpRequest, user: User) -> None:
    clear_pending(request)

    # Rotates the session key, which is what makes session fixation fail.
    login(request, user)

    now = timezone.now()
    request.session[SESSION_STARTED_AT] = now.isoformat()
    request.session[SESSION_LAST_SEEN] = now.isoformat()
    request.session[SESSION_ROLE_EPOCH] = user.role_epoch
    request.session.set_expiry(settings.SESSION_ABSOLUTE_HOURS * 3600)

    user.last_sign_in_at = now
    user.save(update_fields=["last_sign_in_at", "updated_at"])

    track_session(request, user)
    _record_attempt(
        email=user.email, user=user, succeeded=True, stage="complete", request=request
    )
    _audit_auth("auth.signed_in", "تسجيل الدخول", user=user, request=request)


#: Short names for the seeded demo identities, so a bookmark can read
#: ?as=layla rather than carrying a full address. Full email addresses are
#: accepted too, which is what makes this work for any account.
DEV_IDENTITIES: dict[str, str] = {
    "layla": "l.alharbi@sentinel-mssp.example",      # approver
    "omar": "o.siddiqui@sentinel-mssp.example",      # analyst
    "noura": "n.alqahtani@sentinel-mssp.example",    # analyst, Arabic
    "faisal": "f.aldosari@sentinel-mssp.example",    # approver
    "maha": "m.alshehri@sentinel-mssp.example",      # operator admin, Arabic
    "tariq": "t.benali@sentinel-mssp.example",       # super admin
    "hessa": "h.almutairi@alnoor.example",           # client admin, Al-Noor
    "yousef": "y.alamri@alnoor.example",             # client viewer, Al-Noor
    "badr": "b.aljuhani@tahweel.example",            # client admin, Tahweel
    "abeer": "a.alzahrani@almasar.example",          # client admin, Al-Masar
}


def dev_sign_in(request: HttpRequest, *, who: str) -> User:
    """Mint a session for a seeded account with no password and no second factor.

    For walking through a demonstration environment, where signing in as six
    different people to show six different views means six passwords and six
    TOTP codes. Nothing about the real sign-in path changes: the password
    check, the MFA challenge and the enrolment flow are all still there and
    still enforced for anyone who uses the front door.

    Two conditions, both required, neither settable in production alone:
    ``DEBUG`` and ``DEV_AUTH_BYPASS``. A production deployment has DEBUG off,
    so setting the bypass by environment variable achieves nothing — which is
    the point of checking both rather than trusting one flag.

    The session itself is produced by the same ``_complete_sign_in`` the real
    path uses, so the key rotates, the session is tracked and revocable, and
    the audit log says plainly that no credential was presented.
    """
    if not (settings.DEBUG and getattr(settings, "DEV_AUTH_BYPASS", False)):
        # Deliberately the same refusal an unauthenticated caller gets
        # anywhere else, rather than one that confirms the door exists.
        raise AuthenticationRequired(
            "Sign in to continue.",
            message_ar="تسجيل الدخول مطلوب.",
        )

    key = (who or "").strip().lower()
    email = DEV_IDENTITIES.get(key, key)

    user = User.objects.filter(email=email).first()
    if user is None:
        known = ", ".join(sorted(DEV_IDENTITIES))
        raise ValidationFailed(
            f"No seeded account for {who!r}. Try one of: {known}.",
            message_ar="لا يوجد حساب بهذا الاسم.",
            field="as",
        )

    if user.status != UserStatus.ACTIVE:
        # An invited-but-not-activated account has no session in the real
        # product either, and pretending otherwise would hide a state the
        # demo is meant to show.
        raise ValidationFailed(
            f"{user.email} is {user.status} rather than active.",
            message_ar="هذا الحساب غير مُنشَّط.",
            field="as",
        )

    _complete_sign_in(request, user)
    _audit_auth(
        "auth.dev_sign_in",
        "تسجيل دخول تجريبي",
        user=user,
        request=request,
        detail={"credential": "none", "reason": "DEV_AUTH_BYPASS"},
    )
    return user


def sign_out(request: HttpRequest) -> None:
    user = request.user if request.user.is_authenticated else None
    if user is not None:
        revoke_session_by_key(request.session.session_key, reason="signed_out")
        _audit_auth("auth.signed_out", "تسجيل الخروج", user=user, request=request)
    logout(request)


# ── Session tracking (NFR-SEC-05) ─────────────────────────────────────────


def session_fingerprint(session_key: str | None) -> str:
    return hashlib.sha256((session_key or "").encode()).hexdigest()


def _parse_user_agent(ua: str) -> tuple[str, str]:
    """Enough of a user agent to recognise your own session in a list.

    Not a device-fingerprinting library and not trying to be: the purpose is
    for a person to spot the session they do not recognise and revoke it.
    """
    lowered = ua.lower()
    if "windows" in lowered:
        device = "Windows"
    elif "iphone" in lowered or "ipad" in lowered:
        device = "iOS"
    elif "android" in lowered:
        device = "Android"
    elif "mac os" in lowered or "macintosh" in lowered:
        device = "macOS"
    elif "linux" in lowered:
        device = "Linux"
    else:
        device = "Unknown device"

    if "edg/" in lowered:
        browser = "Edge"
    elif "chrome/" in lowered and "chromium" not in lowered:
        browser = "Chrome"
    elif "firefox/" in lowered:
        browser = "Firefox"
    elif "safari/" in lowered:
        browser = "Safari"
    else:
        browser = "Unknown browser"

    return device, browser


def track_session(request: HttpRequest, user: User) -> UserSession:
    from apps.common.middleware import client_ip

    device, browser = _parse_user_agent(request.META.get("HTTP_USER_AGENT", ""))
    now = timezone.now()

    session, _ = UserSession.objects.update_or_create(
        session_key_fingerprint=session_fingerprint(request.session.session_key),
        defaults={
            "user": user,
            "device": device,
            "browser": browser,
            "ip": client_ip(request),
            "last_seen_at": now,
            "revoked_at": None,
            "revoked_reason": "",
        },
    )
    return session


def touch_session(request: HttpRequest) -> None:
    UserSession.objects.filter(
        session_key_fingerprint=session_fingerprint(request.session.session_key),
        revoked_at__isnull=True,
    ).update(last_seen_at=timezone.now())


def list_sessions(user: User, *, current_key: str | None = None) -> list[dict[str, object]]:
    """A user's live sessions, the current one first and never revocable.

    The current session is flagged rather than filtered out, because seeing
    "this device" in the list is what makes the rest of the list legible.
    """
    current_fp = session_fingerprint(current_key) if current_key else None
    rows = [
        {
            "id": str(s.pk),
            "userId": str(s.user_id),
            "device": s.device,
            "browser": s.browser,
            "ip": str(s.ip or ""),
            "location": s.location,
            "locationAr": s.location_ar,
            "startedAt": s.started_at,
            "lastSeenAt": s.last_seen_at,
            "current": s.session_key_fingerprint == current_fp,
        }
        for s in user.sessions.filter(revoked_at__isnull=True).order_by("-last_seen_at")
    ]
    # Current session first, then most recently seen. The ordering is part of
    # the contract: listSessions() on the frontend relies on it.
    rows.sort(key=lambda r: (not r["current"], r["lastSeenAt"]))
    return rows


def revoke_session(user: User, session_id: str, *, current_key: str | None = None) -> None:
    session = user.sessions.filter(pk=session_id, revoked_at__isnull=True).first()
    if session is None:
        raise NotFound("No such active session")

    if current_key and session.session_key_fingerprint == session_fingerprint(current_key):
        raise Conflict(
            "That is the session you are using now. Sign out instead.",
            message_ar="هذه هي الجلسة الحالية. استخدم تسجيل الخروج.",
        )

    _revoke(session, reason="user_revoked")


def revoke_session_by_key(session_key: str | None, *, reason: str) -> None:
    session = UserSession.objects.filter(
        session_key_fingerprint=session_fingerprint(session_key), revoked_at__isnull=True
    ).first()
    if session:
        _revoke(session, reason=reason)


def _revoke(session: UserSession, *, reason: str) -> None:
    from django.contrib.sessions.models import Session

    session.revoked_at = timezone.now()
    session.revoked_reason = reason
    session.save(update_fields=["revoked_at", "revoked_reason"])

    # Deleting the Django session row is what actually ends it; the tracking
    # row is a record, not the mechanism. Matching by fingerprint means
    # scanning, so this is bounded to the user's own live sessions.
    for row in Session.objects.filter(expire_date__gte=timezone.now()).iterator():
        if session_fingerprint(row.session_key) == session.session_key_fingerprint:
            row.delete()
            break


def revoke_all_sessions(user: User, *, reason: str, except_key: str | None = None) -> int:
    keep = session_fingerprint(except_key) if except_key else None
    count = 0
    for session in user.sessions.filter(revoked_at__isnull=True):
        if keep and session.session_key_fingerprint == keep:
            continue
        _revoke(session, reason=reason)
        count += 1
    return count


# ── Role changes ──────────────────────────────────────────────────────────


@transaction.atomic
def change_role(user: User, *, role: str, actor_label: str = "") -> User:
    """Change a role and, by policy, end that user's existing sessions.

    PlatformSettings.session.invalidateOnRoleChange defaults to true, and this
    is why it matters: a session minted while someone was an approver would
    otherwise keep its approval rights until it expired.
    """
    if role not in Role.values:
        raise ValidationFailed(f"Unknown role {role}", field="role")

    before = user.role
    if before == role:
        return user

    if user.scope == "tenant" and role not in {Role.CLIENT_ADMIN, Role.CLIENT_VIEWER}:
        raise ValidationFailed(
            "A tenant portal user can only hold a client role.",
            message_ar="مستخدم البوابة يمكنه حمل أدوار العميل فقط.",
            field="role",
        )
    if user.scope == "operator" and role in {Role.CLIENT_ADMIN, Role.CLIENT_VIEWER}:
        raise ValidationFailed(
            "An operator user cannot hold a client role.",
            message_ar="مستخدم التشغيل لا يمكنه حمل دور عميل.",
            field="role",
        )

    user.role = role
    user.role_epoch += 1
    user.is_staff = role in {Role.SUPER_ADMIN, Role.OPERATOR_ADMIN}
    user.save(update_fields=["role", "role_epoch", "is_staff", "updated_at"])

    if settings.SESSION_INVALIDATE_ON_ROLE_CHANGE:
        revoke_all_sessions(user, reason="role_changed")

    from apps.audit.services import record

    record(
        category="auth",
        action="user.role_changed",
        action_ar="تغيير دور المستخدم",
        object_type="user",
        object_id=str(user.pk),
        tenant_id=str(user.tenant_id) if user.tenant_id else None,
        before=before,
        after=role,
    )
    return user


def suspend_user(user: User, *, reason: str = "") -> User:
    user.status = UserStatus.SUSPENDED
    user.save(update_fields=["status", "updated_at"])
    revoke_all_sessions(user, reason="suspended")

    from apps.audit.services import record

    record(
        category="auth",
        action="user.suspended",
        action_ar="إيقاف المستخدم",
        object_type="user",
        object_id=str(user.pk),
        tenant_id=str(user.tenant_id) if user.tenant_id else None,
        detail={"reason": reason} if reason else None,
    )
    return user


def reactivate_user(user: User) -> User:
    user.status = UserStatus.ACTIVE
    user.save(update_fields=["status", "updated_at"])

    from apps.audit.services import record

    record(
        category="auth",
        action="user.reactivated",
        action_ar="إعادة تنشيط المستخدم",
        object_type="user",
        object_id=str(user.pk),
        tenant_id=str(user.tenant_id) if user.tenant_id else None,
    )
    return user


# ── Invitations and password reset ────────────────────────────────────────


def invite_user(
    *,
    email: str,
    name: str,
    role: str,
    scope: str,
    tenant_id: str | None,
    name_ar: str = "",
    invited_by: User | None = None,
    ttl_days: int = 7,
) -> tuple[Invitation, str]:
    email = email.strip().lower()

    if scope == "tenant" and not tenant_id:
        raise ValidationFailed("A portal user must belong to a tenant", field="tenantId")
    if scope == "operator" and tenant_id:
        raise ValidationFailed("An operator user is not scoped to a tenant", field="tenantId")

    # An invitation creates the person, not just the token. Without a row
    # here an invited colleague is invisible on the user list until they
    # happen to accept — so the administrator who sent it has no way to see
    # that they did, to chase them, or to withdraw it. The row carries no
    # usable password and cannot sign in (`accept_invitation` sets one), and
    # the status is what the list renders.
    existing = User.objects.filter(email=email).first()
    if existing is not None and existing.status != UserStatus.INVITED:
        raise Conflict(f"{email} already has an account", field="email")

    if existing is None:
        user = User(
            email=email,
            name=name,
            name_ar=name_ar,
            role=role,
            scope=scope,
            tenant_id=tenant_id,
            status=UserStatus.INVITED,
        )
        user.set_unusable_password()
        user.save()
    else:
        # Re-inviting somebody who has not accepted is how an invitation is
        # resent: the details are corrected to whatever was sent this time,
        # and the old token stops working because a new one replaces it.
        existing.name = name or existing.name
        existing.name_ar = name_ar or existing.name_ar
        existing.role = role
        existing.scope = scope
        existing.tenant_id = tenant_id
        existing.save(
            update_fields=["name", "name_ar", "role", "scope", "tenant", "updated_at"]
        )
        Invitation.objects.filter(email=email, accepted_at__isnull=True).delete()

    token = crypto.new_token()
    invitation = Invitation.objects.create(
        email=email,
        name=name,
        name_ar=name_ar,
        role=role,
        scope=scope,
        tenant_id=tenant_id,
        token_fingerprint=crypto.token_fingerprint(token),
        invited_by=invited_by,
        expires_at=timezone.now() + timedelta(days=ttl_days),
    )

    from apps.audit.services import record

    record(
        category="auth",
        action="user.invited",
        action_ar="دعوة مستخدم",
        object_type="invitation",
        object_id=str(invitation.pk),
        tenant_id=tenant_id,
        after=f"{email} as {role}",
    )
    return invitation, token


@transaction.atomic
def accept_invitation(token: str, *, password: str) -> User:
    invitation = Invitation.objects.filter(
        token_fingerprint=crypto.token_fingerprint(token)
    ).first()
    if invitation is None or invitation.spent:
        raise NotFound(
            "That invitation link is no longer valid.",
            message_ar="رابط الدعوة لم يعد صالحاً.",
        )

    assert_password_allowed(
        password,
        user=User(email=invitation.email, name=invitation.name),
        field="password",
    )

    # Role, scope and tenant come from the invitation, never from the request:
    # accepting an invitation must not be a way to choose your own role.
    #
    # The account already exists — `invite_user` created it as `invited` so
    # the administrator could see it — so this activates that row rather
    # than making a second one. An invitation issued before that was true
    # has no row, and is still honoured by creating one.
    user = User.objects.filter(email=invitation.email).first()
    is_staff = invitation.role in {Role.SUPER_ADMIN, Role.OPERATOR_ADMIN}

    if user is None:
        user = User.objects.create_user(
            email=invitation.email,
            password=password,
            name=invitation.name,
            name_ar=invitation.name_ar,
            role=invitation.role,
            scope=invitation.scope,
            tenant_id=invitation.tenant_id,
            status=UserStatus.ACTIVE,
            is_staff=is_staff,
        )
    else:
        if user.status != UserStatus.INVITED:
            raise Conflict(
                "That account has already been set up.",
                message_ar="تمّ إعداد هذا الحساب مسبقاً.",
            )
        user.set_password(password)
        user.role = invitation.role
        user.scope = invitation.scope
        user.tenant_id = invitation.tenant_id
        user.status = UserStatus.ACTIVE
        user.is_staff = is_staff
        user.save(
            update_fields=[
                "password", "password_changed_at", "role", "scope", "tenant",
                "status", "is_staff", "updated_at",
            ]
        )

    invitation.accepted_at = timezone.now()
    invitation.save(update_fields=["accepted_at"])
    return user


def request_password_reset(email: str, *, request: HttpRequest | None = None) -> str | None:
    """Mint a reset token, or quietly do nothing for an unknown address.

    Returns None when there is no such account. The endpoint responds
    identically either way, because a reset form that reveals which addresses
    are registered is an account-enumeration oracle.
    """
    from apps.common.middleware import client_ip

    user = User.objects.filter(email=email.strip().lower()).first()
    if user is None or user.status == UserStatus.SUSPENDED:
        return None

    token = crypto.new_token()
    PasswordResetToken.objects.create(
        user=user,
        token_fingerprint=crypto.token_fingerprint(token),
        expires_at=timezone.now() + timedelta(hours=2),
        requested_ip=client_ip(request) if request else None,
    )
    return token


def assert_password_allowed(password: str, *, user: User, field: str) -> None:
    """Apply ``AUTH_PASSWORD_VALIDATORS`` before a password is accepted.

    Django's validators are not a model constraint and not a hook on
    :meth:`set_password` — they run where something calls
    :func:`validate_password`, which in a normal Django project is a form.
    This project has no forms: every password arrives as JSON at an endpoint,
    so without this the twelve-character minimum, the common-password list
    and the all-numeric check configured in settings govern nothing but the
    `createsuperuser` prompt. A policy that is declared and not enforced is
    worse than no policy, because the settings file reads as an assurance.

    Raised as a :class:`ValidationFailed` carrying the validators' own
    English wording, which names the rule that was broken — "This password
    is too short. It must contain at least 12 characters." is actionable in
    a way that "invalid password" is not. ``field`` is the form field the
    message belongs beside, so the screen can put it there.
    """
    from django.contrib.auth.password_validation import validate_password
    from django.core.exceptions import ValidationError as DjangoValidationError

    try:
        validate_password(password, user=user)
    except DjangoValidationError as exc:
        raise ValidationFailed(
            " ".join(exc.messages),
            message_ar="كلمة المرور الجديدة لا تستوفي سياسة كلمات المرور.",
            field=field,
        ) from exc


@transaction.atomic
def reset_password(token: str, *, password: str) -> User:
    row = PasswordResetToken.objects.filter(
        token_fingerprint=crypto.token_fingerprint(token)
    ).first()
    if row is None or row.spent:
        raise NotFound(
            "That reset link is no longer valid.",
            message_ar="رابط إعادة التعيين لم يعد صالحاً.",
        )

    user = row.user
    assert_password_allowed(password, user=user, field="password")
    user.set_password(password)
    user.save(update_fields=["password", "password_changed_at", "updated_at"])

    row.used_at = timezone.now()
    row.save(update_fields=["used_at"])

    # Every other session is ended: a password reset is the one moment where
    # "somebody else may be holding a session" is the likeliest explanation.
    revoke_all_sessions(user, reason="password_reset")

    from apps.audit.services import record

    record(
        category="auth",
        action="auth.password_reset",
        action_ar="إعادة تعيين كلمة المرور",
        object_type="user",
        object_id=str(user.pk),
        tenant_id=str(user.tenant_id) if user.tenant_id else None,
    )
    return user


def change_password(user: User, *, current: str, new: str, request: HttpRequest) -> None:
    if not user.check_password(current):
        raise ValidationFailed(
            "Your current password is not correct.",
            message_ar="كلمة المرور الحالية غير صحيحة.",
            field="currentPassword",
        )
    assert_password_allowed(new, user=user, field="newPassword")
    user.set_password(new)
    user.save(update_fields=["password", "password_changed_at", "updated_at"])
    revoke_all_sessions(user, reason="password_changed", except_key=request.session.session_key)
    _audit_auth("auth.password_changed", "تغيير كلمة المرور", user=user, request=request)


# ── Admin gate ────────────────────────────────────────────────────────────


def assert_admin_access(user: User) -> None:
    """ADR-001 consequence: the Django admin is internal and role-gated.

    "Django Admin must be access-restricted to super_admin and
    operator_admin, MFA-gated, and never exposed to Tenant users."
    """
    if user.scope != "operator" or user.role not in {Role.SUPER_ADMIN, Role.OPERATOR_ADMIN}:
        raise PermissionDenied("The back office is restricted to operator administrators")
    if policy_requires_mfa(user) and not user.mfa_enrolled:
        raise PermissionDenied("Enrol a second factor before using the back office")


# ── Audit helper ──────────────────────────────────────────────────────────


def _audit_auth(
    action: str,
    action_ar: str,
    *,
    user: User | None,
    request: HttpRequest,
    detail: dict[str, object] | None = None,
) -> None:
    """Write an auth audit event, even when nobody is authenticated yet.

    A failed sign-in has no principal, so one is synthesised for the write —
    otherwise the most security-relevant events would be the ones missing
    from the audit trail.
    """
    from apps.audit.services import record
    from apps.common.middleware import client_ip

    principal = Principal(
        actor_type="user" if user else "system",
        actor_id=str(user.pk) if user else None,
        actor_label=user.email if user else "anonymous",
        role=user.role if user else None,
        scope=user.scope if user else "system",
        tenant_id=str(user.tenant_id) if user and user.tenant_id else None,
        cross_tenant=user is None or user.tenant_id is None,
        correlation_id=getattr(request, "correlation_id", ""),
        source_ip=client_ip(request),
    )
    with use_principal(principal):
        record(
            category="auth",
            action=action,
            action_ar=action_ar,
            object_type="user",
            object_id=str(user.pk) if user else "anonymous",
            tenant_id=str(user.tenant_id) if user and user.tenant_id else None,
            detail=detail,
        )
