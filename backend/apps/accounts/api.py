"""Authentication, the signed-in principal, and user administration.

The sign-in endpoints are deliberately unauthenticated and deliberately
chatty about *what to do next* while saying nothing about *why* a failure
happened: the response distinguishes "password accepted, second factor
needed" from "password accepted, enrol a factor first", because the console
routes to different screens — but every credential failure returns the same
message, because which of "no such account", "wrong password" and "suspended"
applies is not something an unauthenticated caller is entitled to learn.
"""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.http import HttpRequest

from apps.common.auth import current_user, operator_scope, session_auth
from apps.common.enums import Locale, Role
from apps.common.errors import NotFound, PermissionDenied, ValidationFailed
from apps.common.schemas import CamelRouter, CamelSchema, Ok

from . import registration, services
from .models import MfaDevice, User, UserStatus
from .permissions import capabilities_for, has, require

auth_router = CamelRouter()
me_router = CamelRouter(auth=session_auth)
users_router = CamelRouter(auth=session_auth)


# ── Schemas ───────────────────────────────────────────────────────────────


class SignInIn(CamelSchema):
    email: str
    password: str


class SignInOut(CamelSchema):
    status: str  # authenticated | mfa_required | mfa_enrolment_required
    methods: list[str] = []
    #: Where the console should go next, so routing is a server decision
    #: rather than something each client re-derives.
    next: str = ""


class TotpVerifyIn(CamelSchema):
    code: str


class EnrolStartOut(CamelSchema):
    device_id: str
    secret: str
    uri: str


class EnrolConfirmIn(CamelSchema):
    device_id: str
    code: str


class EnrolConfirmOut(CamelSchema):
    recovery_codes: list[str]
    #: Where this account belongs now that the sign-in is complete.
    next: str = "/console"


class RegisterIn(CamelSchema):
    """A self-service sign-up (FR-TEN-07).

    Everything the flow needs in one submission. Asking for the organisation
    and the domain after verification would be a second form on the far side of
    an email round trip, which is where sign-ups are abandoned — and none of it
    is trusted any further than an operator trusts the same values typed into
    the onboarding form.
    """

    email: str
    name: str
    password: str
    organisation: str
    organisation_ar: str = ""
    sector: str = ""
    #: The domain they want monitored. Registered as their first asset, which
    #: is the point of the whole flow. Optional, because the portal's first-run
    #: screen asks again and a typo here should not be a dead end.
    primary_domain: str = ""
    locale: str = "en"


class VerifyEmailIn(CamelSchema):
    token: str


class ResendVerificationIn(CamelSchema):
    email: str


class ForgotPasswordIn(CamelSchema):
    email: str


class ResetPasswordIn(CamelSchema):
    token: str
    password: str


class ChangePasswordIn(CamelSchema):
    current_password: str
    new_password: str


class DisableMfaIn(CamelSchema):
    """Turning the second factor off takes the current password.

    Not theatre: this is the one settings action that permanently lowers the
    account's own defences, and it is the action an attacker at an unlocked
    laptop would reach for first.
    """

    password: str


class UserOut(CamelSchema):
    """Mirrors PlatformUser in frontend/src/lib/types.ts."""

    id: str
    name: str
    name_ar: str
    initials: str
    email: str
    role: str
    scope: str
    tenant_id: str | None
    status: str
    mfa_enrolled: bool
    mfa_method: str | None
    last_sign_in_at: Any = None
    #: Null for an account that has never had a usable password set — an
    #: invitation not yet accepted — and for rows written before the column
    #: existed. The profile screen says "not recorded" rather than inventing a
    #: date, which is what it used to render.
    password_changed_at: Any = None
    created_at: Any = None
    locale: str
    timezone: str


class MeOut(CamelSchema):
    user: UserOut
    #: For rendering only. Every endpoint checks for itself (FR-RBAC-02), and
    #: the frontend data layer says the same: hiding a control is never the
    #: control.
    capabilities: list[str]
    tenant: dict[str, Any] | None = None
    unread_notifications: int = 0
    #: How many single-use backup codes are left. The codes themselves are
    #: shown once at enrolment and stored only as keyed hashes, so a count is
    #: the most a security screen can honestly offer.
    recovery_codes_remaining: int = 0
    #: The second-factor policy as it applies to THIS account:
    #: ``{enrolled, required, enforcedBy, canDisable}``. A security screen
    #: needs all four to render one row honestly — whether the factor is on,
    #: whether anything compels it, who set that rule so the lock can be
    #: explained, and whether this user is allowed to turn it off.
    mfa: dict[str, Any] = {}


class SessionOut(CamelSchema):
    id: str
    user_id: str
    device: str
    browser: str
    ip: str
    location: str
    location_ar: str
    started_at: Any
    last_seen_at: Any
    current: bool


class MfaDeviceOut(CamelSchema):
    id: str
    user_id: str
    label: str
    method: str
    added_at: Any
    last_used_at: Any = None
    primary: bool


class AcceptInviteIn(CamelSchema):
    token: str
    password: str


class InviteIn(CamelSchema):
    email: str
    name: str
    name_ar: str = ""
    role: str
    scope: str = "operator"
    tenant_id: str | None = None


class RoleChangeIn(CamelSchema):
    role: str


class ProfileIn(CamelSchema):
    name: str | None = None
    name_ar: str | None = None
    locale: str | None = None
    timezone: str | None = None


def mfa_state(user: User) -> dict[str, Any]:
    """The second-factor policy as it lands on one account.

    ``enforcedBy`` is what lets the settings screen say *why* a control is
    locked rather than just greying it out. A row that reads "on, and your
    organisation requires it" is a different message from "on, and we will
    not tell you why you cannot change it".
    """
    available = services.mfa_available()
    return {
        # Whether a second factor is on offer here at all. Distinct from
        # `required`, which is a floor among people who could have one: off,
        # the screen says the deployment does not use one rather than
        # offering an enrolment the endpoint would refuse.
        "available": available,
        "enrolled": user.mfa_enrolled,
        "required": services.policy_requires_mfa(user),
        "enforcedBy": services.mfa_enforced_by(user),
        "canDisable": (
            available
            and user.mfa_enrolled
            and not services.policy_requires_mfa(user)
        ),
    }


def user_out(user: User) -> dict[str, Any]:
    return {
        "id": str(user.pk),
        "name": user.name,
        "nameAr": user.name_ar,
        "initials": user.initials,
        "email": user.email,
        "role": user.role,
        "scope": user.scope,
        "tenantId": str(user.tenant_id) if user.tenant_id else None,
        "status": user.status,
        "mfaEnrolled": user.mfa_enrolled,
        "mfaMethod": user.mfa_method,
        "lastSignInAt": user.last_sign_in_at,
        "passwordChangedAt": user.password_changed_at,
        "createdAt": user.created_at,
        "locale": user.locale,
        "timezone": user.timezone,
    }


# ── Sign-in (unauthenticated) ─────────────────────────────────────────────


@auth_router.post("/sign-in", response=SignInOut, auth=None)
def sign_in(request: HttpRequest, payload: SignInIn):  # type: ignore[no-untyped-def]
    result = services.begin_sign_in(
        request, email=payload.email, password=payload.password
    )

    return {
        "status": result.status,
        "methods": list(result.methods),
        "next": _landing(result.status, result.user),
    }


def _landing(status: str, user: User | None) -> str:
    """Where this account belongs once the sign-in is finished.

    A tenant user has no console: every screen there is cross-tenant by
    construction, so sending them to one would mean a page of refusals
    before they found the portal. Scope decides it, not the caller — a
    destination the client could choose is one the client could choose
    wrongly.
    """
    if status != "authenticated":
        return "/login/mfa" if status == "mfa_required" else "/login/mfa/enroll"
    return "/console" if user is None or user.is_operator else "/portal"


@auth_router.get("/dev-sign-in", auth=None, include_in_schema=False)
def dev_sign_in(request: HttpRequest, locale: str = "en"):  # type: ignore[no-untyped-def]
    """Sign in as a seeded account with no credential, then go to its landing page.

    A development and demonstration door, refused unless ``DEBUG`` and
    ``DEV_AUTH_BYPASS`` are both on — see ``services.dev_sign_in``. Kept out
    of the published OpenAPI schema, because it is not part of the product's
    API contract and should not read as though it were.

    A redirect rather than a JSON body on purpose: this is meant to be a
    bookmark. Visiting it in the browser lands you in the console or the
    portal according to the account's scope, with a real session cookie set
    by the Next.js proxy on the way back.

        /api/v1/auth/dev-sign-in?as=layla          operator console
        /api/v1/auth/dev-sign-in?as=hessa          client portal
        /api/v1/auth/dev-sign-in?as=hessa&locale=ar  …in Arabic

    ``as`` is read from the query string directly rather than declared as a
    parameter, because it is a Python keyword and cannot be an argument name.
    """
    from django.shortcuts import redirect

    user = services.dev_sign_in(request, who=request.GET.get("as", ""))

    # English unless the link asks otherwise, rather than the account's own
    # preference: a bookmark should land in the same place every time, and
    # the locale is one path segment away once you are in.
    lang = locale if locale in {"en", "ar"} else "en"
    return redirect(f"/{lang}{_landing('authenticated', user)}")


@auth_router.post("/mfa/verify", response=SignInOut, auth=None)
def verify_mfa(request: HttpRequest, payload: TotpVerifyIn):  # type: ignore[no-untyped-def]
    user = services.complete_sign_in_with_totp(request, code=payload.code)
    return {
        "status": "authenticated",
        "methods": [],
        "next": _landing("authenticated", user),
    }


@auth_router.get("/policy", response=dict, auth=None)
def sign_in_policy(request: HttpRequest):  # type: ignore[no-untyped-def]
    """The session and MFA policy, readable without a session.

    Unauthenticated deliberately: the screen that most needs this is the one
    explaining why a session ended, and that screen is by definition reached
    without a session. Nothing here is a secret — how long a session lasts and
    whether a second factor is mandatory are properties of the product, the
    same ones the sign-in screen states in prose. The platform view of
    settings (where the master key lives, the capture sandbox, mail policy)
    stays behind ``operations.view``.
    """
    from django.conf import settings as dj

    return {
        "session": {
            "absoluteHours": dj.SESSION_ABSOLUTE_HOURS,
            "idleMinutes": dj.SESSION_IDLE_MINUTES,
            "invalidateOnRoleChange": dj.SESSION_INVALIDATE_ON_ROLE_CHANGE,
        },
        "mfa": {
            "operatorRequired": dj.MFA_OPERATOR_REQUIRED,
            "tenantRequired": dj.MFA_TENANT_REQUIRED,
            "methods": ["totp"],
        },
    }


@auth_router.get("/pending", response=dict, auth=None)
def pending(request: HttpRequest):  # type: ignore[no-untyped-def]
    """Who is part-way through signing in.

    The second-factor screen has to name the account the code is for — a user
    with an operator account and a tenant account cannot otherwise tell which
    one they are completing. Only the display identity is returned, and only
    to the session that already passed the password step; a caller with no
    pending sign-in gets the standard authentication-required envelope.
    """
    user = services.pending_user(request)
    return {
        "name": user.name,
        "nameAr": user.name_ar,
        "initials": user.initials,
        "email": user.email,
        "mfaEnrolled": user.mfa_enrolled,
        "methods": [user.mfa_method] if user.mfa_enrolled else [],
    }


@auth_router.post("/mfa/enrol/start", response=EnrolStartOut, auth=None)
def start_enrolment(request: HttpRequest):  # type: ignore[no-untyped-def]
    """Begin TOTP enrolment for a part-way-through sign-in.

    Reachable without a session because a mandatory first enrolment happens
    *before* one is granted. The pending state in the session is what
    identifies who is enrolling, so this cannot be used to enrol a factor on
    somebody else's account.
    """
    user = services.pending_user(request)
    enrolment = services.begin_totp_enrolment(user)
    return {
        "deviceId": enrolment.device_id,
        "secret": enrolment.secret,
        "uri": enrolment.uri,
    }


@auth_router.post("/mfa/enrol/confirm", response=EnrolConfirmOut, auth=None)
def confirm_enrolment(request: HttpRequest, payload: EnrolConfirmIn):  # type: ignore[no-untyped-def]
    user = services.pending_user(request)
    codes = services.confirm_totp_enrolment(
        request, user, device_id=payload.device_id, code=payload.code
    )
    return {"recoveryCodes": codes, "next": _landing("authenticated", user)}


@auth_router.post("/forgot-password", response=Ok, auth=None)
def forgot_password(request: HttpRequest, payload: ForgotPasswordIn):  # type: ignore[no-untyped-def]
    """Always answers the same way.

    A reset form that reveals which addresses are registered is an
    account-enumeration oracle, so the response is identical whether or not
    the address exists.
    """
    token = services.request_password_reset(payload.email, request=request)

    if token:
        from adapters.base import mail_transport
        from adapters.mail.base import OutboundMail
        from apps.common.links import app_url
        from apps.comms.services import _mailbox  # noqa: PLC2701

        mailbox = _mailbox("general")
        if mailbox is not None:
            # Absolute, and carrying a locale: a path in an email resolves
            # against the recipient's mail provider, and a locale-less path
            # is redirected by the frontend proxy to one that may not exist.
            link = app_url("/reset-password", token=token)
            mail_transport().send(
                OutboundMail(
                    from_address=mailbox.address,
                    to=(payload.email.strip().lower(),),
                    subject=f"Reset your {settings.BRAND['name']} password",
                    body=(
                        "Use this link within two hours to set a new password:\n\n"
                        f"{link}\n\n"
                        "If you did not ask for this, nothing has changed and "
                        "you can ignore this message."
                    ),
                )
            )

    return {"ok": True}


@auth_router.post("/reset-password", response=Ok, auth=None)
def reset_password(request: HttpRequest, payload: ResetPasswordIn):  # type: ignore[no-untyped-def]
    services.reset_password(payload.token, password=payload.password)
    return {"ok": True}


@auth_router.post("/accept-invitation", response=SignInOut, auth=None)
def accept_invitation(request: HttpRequest, payload: AcceptInviteIn):  # type: ignore[no-untyped-def]
    """Set a password against an invitation token, then sign in.

    Unauthenticated, like the reset path and for the same reason: the token
    is the credential. The invitation decides the role, the scope and the
    tenant — accepting one must not be a way to choose your own.

    Signing in afterwards rather than returning to the sign-in screen: the
    person has just proved they hold the invitation and chosen a password,
    and asking them to type it again immediately is ceremony. It goes
    through the same :func:`start_session` the password path uses, so an
    operator account lands on the enrolment step it is compelled to
    complete rather than on a full session (NFR-SEC-04).
    """
    user = services.accept_invitation(payload.token, password=payload.password)
    result = services.start_session(request, user)
    return {
        "status": result.status,
        "methods": list(result.methods),
        "next": _landing(result.status, result.user),
    }


# -- Self-service registration (FR-TEN-07) ---------------------------------
#
# Three unauthenticated endpoints. The reasoning behind each refusal, each
# throttle and each deliberately uninformative response is in
# apps/accounts/registration.py; what is here is the HTTP shape.


@auth_router.post("/register", response=Ok, auth=None)
def register(request: HttpRequest, payload: RegisterIn):  # type: ignore[no-untyped-def]
    """Record a registration and send the verification link.

    Always answers the same way, like `forgot-password` and for the same
    reason: a sign-up form that replies "that address is taken" is an
    account-enumeration oracle, and on this platform the accounts are the
    client list. A caller cannot tell a new address from one that already has
    an account, or either from a throttle.

    What *is* reported is the password policy and a missing required field.
    Those are facts about the form just submitted rather than about who else
    exists, so stating them reveals nothing and saves a round trip.
    """
    token = registration.register(
        registration.RegistrationRequest(
            email=payload.email,
            name=payload.name,
            password=payload.password,
            organisation=payload.organisation,
            organisation_ar=payload.organisation_ar,
            sector=payload.sector,
            primary_domain=payload.primary_domain,
            locale=payload.locale,
        ),
        request=request,
    )

    if token:
        registration.send_verification(
            payload.email.strip().lower(), token, locale=payload.locale
        )

    return {"ok": True}


@auth_router.post("/verify-email", response=SignInOut, auth=None)
def verify_email(request: HttpRequest, payload: VerifyEmailIn):  # type: ignore[no-untyped-def]
    """Prove a registration, provision the tenant, and sign the client in.

    Signing in rather than returning to the sign-in screen, for the same reason
    `accept-invitation` does: the person has just proved they hold the address
    and chose a password minutes ago, and asking them to type it again is
    ceremony. It goes through the same `start_session`, so the MFA policy
    applies exactly as it would on any other sign-in.
    """
    provisioned = registration.verify(payload.token)
    result = services.start_session(request, provisioned.user)

    return {
        "status": result.status,
        "methods": list(result.methods),
        "next": _landing(result.status, result.user),
    }


@auth_router.post("/resend-verification", response=Ok, auth=None)
def resend_verification(request: HttpRequest, payload: ResendVerificationIn):  # type: ignore[no-untyped-def]
    """Send a fresh verification link for a pending registration.

    Same uninformative answer as `register`, with one more reason: this
    endpoint sends mail to an address the caller named, so without a cap it is
    a way to have us repeatedly email somebody. Three sends per registration,
    and the response does not change once that is reached.
    """
    token = registration.resend(payload.email, request=request)
    if token:
        registration.send_verification(payload.email.strip().lower(), token)

    return {"ok": True}


@auth_router.post("/sign-out", response=Ok, auth=None)
def sign_out(request: HttpRequest):  # type: ignore[no-untyped-def]
    services.sign_out(request)
    return {"ok": True}


@auth_router.get("/session", response=MeOut, auth=None)
def session_state(request: HttpRequest):  # type: ignore[no-untyped-def]
    """Who the caller is, for the console to bootstrap from.

    Unauthenticated rather than session-gated so the frontend can ask "am I
    signed in?" and get a 401 with the standard envelope rather than a
    redirect it has to interpret.
    """
    return me(request)


# ── The signed-in principal ───────────────────────────────────────────────


@me_router.get("", response=MeOut)
def me(request: HttpRequest):  # type: ignore[no-untyped-def]
    from apps.comms.services import unread_count

    user = current_user(request)

    tenant = None
    if user.tenant_id:
        from apps.common.context import tenant_context
        from apps.tenancy.api import tenant_summary
        from apps.tenancy.services import get_tenant

        with tenant_context(str(user.tenant_id)):
            tenant = tenant_summary(get_tenant(str(user.tenant_id)))

    return {
        "user": user_out(user),
        "capabilities": capabilities_for(),
        "tenant": tenant,
        "unreadNotifications": unread_count(user),
        "recoveryCodesRemaining": user.recovery_codes.filter(
            used_at__isnull=True
        ).count(),
        "mfa": mfa_state(user),
    }


@me_router.patch("", response=UserOut)
def update_profile(request: HttpRequest, payload: ProfileIn):  # type: ignore[no-untyped-def]
    """Update your own profile. Role, scope and tenant are not editable here.

    Deliberately: a profile endpoint that accepted a role would be a
    privilege-escalation path, and the three fields that decide reach are all
    changed through :func:`change_role` by somebody authorised to.
    """
    user = current_user(request)
    fields: list[str] = []

    if payload.name is not None and payload.name.strip():
        user.name = payload.name.strip()
        fields.append("name")
    if payload.name_ar is not None:
        user.name_ar = payload.name_ar.strip()
        fields.append("name_ar")
    if payload.locale is not None:
        if payload.locale not in Locale.values:
            raise ValidationFailed(f"Unknown locale {payload.locale}", field="locale")
        user.locale = payload.locale
        fields.append("locale")
    if payload.timezone is not None and payload.timezone.strip():
        user.timezone = payload.timezone.strip()
        fields.append("timezone")

    if fields:
        user.save(update_fields=[*fields, "updated_at"])

        from apps.audit.services import record

        record(
            category="auth",
            action="user.profile_updated",
            action_ar="تحديث الملف الشخصي",
            object_type="user",
            object_id=str(user.pk),
            tenant_id=str(user.tenant_id) if user.tenant_id else None,
            after=", ".join(fields),
        )

    return user_out(user)


@me_router.post("/change-password", response=Ok)
def change_password(request: HttpRequest, payload: ChangePasswordIn):  # type: ignore[no-untyped-def]
    services.change_password(
        current_user(request),
        current=payload.current_password,
        new=payload.new_password,
        request=request,
    )
    return {"ok": True}


@me_router.get("/sessions", response=list[SessionOut])
def my_sessions(request: HttpRequest):  # type: ignore[no-untyped-def]
    return services.list_sessions(
        current_user(request), current_key=request.session.session_key
    )


@me_router.delete("/sessions/{session_id}", response=Ok)
def revoke_my_session(request: HttpRequest, session_id: str):  # type: ignore[no-untyped-def]
    services.revoke_session(
        current_user(request), session_id, current_key=request.session.session_key
    )
    return {"ok": True}


@me_router.post("/sessions/revoke-others", response=Ok)
def revoke_other_sessions(request: HttpRequest):  # type: ignore[no-untyped-def]
    count = services.revoke_all_sessions(
        current_user(request),
        reason="user_revoked_all",
        except_key=request.session.session_key,
    )
    return {"ok": True, "revoked": count}


@me_router.get("/mfa-devices", response=list[MfaDeviceOut])
def my_mfa_devices(request: HttpRequest):  # type: ignore[no-untyped-def]
    user = current_user(request)
    return [
        {
            "id": str(device.pk),
            "userId": str(device.user_id),
            "label": device.label,
            "method": device.method,
            "addedAt": device.added_at,
            "lastUsedAt": device.last_used_at,
            "primary": device.is_primary,
        }
        for device in user.mfa_devices.filter(confirmed_at__isnull=False)
    ]


@me_router.post("/mfa-devices", response=EnrolStartOut)
def add_mfa_device(request: HttpRequest, label: str = "Authenticator"):  # type: ignore[no-untyped-def]
    enrolment = services.begin_totp_enrolment(current_user(request), label=label)
    return {
        "deviceId": enrolment.device_id,
        "secret": enrolment.secret,
        "uri": enrolment.uri,
    }


@me_router.post("/mfa-devices/confirm", response=EnrolConfirmOut)
def confirm_mfa_device(request: HttpRequest, payload: EnrolConfirmIn):  # type: ignore[no-untyped-def]
    codes = services.confirm_totp_enrolment(
        request, current_user(request), device_id=payload.device_id, code=payload.code
    )
    return {"recoveryCodes": codes}


@me_router.post("/recovery-codes", response=EnrolConfirmOut)
def reissue_recovery_codes(request: HttpRequest):  # type: ignore[no-untyped-def]
    """A fresh set of recovery codes for your own account.

    Returned once, in plaintext, and stored only as keyed hashes — the same
    contract as enrolment, and the reason the screen that shows them says
    there is no second chance to read them.
    """
    codes = services.reissue_recovery_codes(request, current_user(request))
    return {"recoveryCodes": codes}


@me_router.delete("/mfa-devices/{device_id}", response=Ok)
def remove_mfa_device(request: HttpRequest, device_id: str):  # type: ignore[no-untyped-def]
    """Remove a second factor, refusing to leave a compelled account bare.

    An operator user must hold MFA (NFR-SEC-04), and a tenant user whose
    client has raised its own floor must too, so removing the LAST device is
    refused for them rather than silently leaving the account
    non-compliant.

    The question asked here is `policy_requires_mfa`, not `mfa_required_for`.
    The second is true of anyone who holds a factor at all — asking it would
    make the last device unremovable for everybody, including the users who
    chose to add one and are free to change their mind. Those users turn it
    off through POST /me/mfa/disable, which re-verifies their password.
    """
    user = current_user(request)
    device = user.mfa_devices.filter(pk=device_id).first()
    if device is None:
        raise NotFound("No such device")

    remaining = user.mfa_devices.filter(confirmed_at__isnull=False).exclude(
        pk=device_id
    ).count()

    if remaining == 0 and services.policy_requires_mfa(user):
        raise ValidationFailed(
            "Multi-factor authentication is required for your role. Add "
            "another device before removing this one.",
            message_ar="التحقق بخطوتين مطلوب لدورك. أضف جهازاً آخر قبل الحذف.",
            field="deviceId",
        )

    device.delete()

    if remaining == 0:
        user.mfa_enrolled = False
        user.save(update_fields=["mfa_enrolled", "updated_at"])
    elif device.is_primary:
        promoted = user.mfa_devices.filter(confirmed_at__isnull=False).first()
        if promoted:
            MfaDevice.objects.filter(pk=promoted.pk).update(is_primary=True)

    from apps.audit.services import record

    record(
        category="auth",
        action="user.mfa_device_removed",
        action_ar="حذف جهاز تحقق",
        object_type="mfa_device",
        object_id=str(device_id),
        tenant_id=str(user.tenant_id) if user.tenant_id else None,
    )
    return {"ok": True}


@me_router.post("/mfa/disable", response=dict)
def disable_my_mfa(request: HttpRequest, payload: DisableMfaIn):  # type: ignore[no-untyped-def]
    """Turn the second factor off, where the account is free to.

    Distinct from DELETE /me/mfa-devices/{id}, which replaces one device
    among several. This removes the factor itself — every device and every
    unused recovery code — and is refused outright for an account that is
    compelled to hold one. The service re-verifies the password and revokes
    the user's other sessions; see accounts.services.disable_mfa.
    """
    user = current_user(request)
    services.disable_mfa(request, user, password=payload.password)
    user.refresh_from_db()
    return mfa_state(user)


@me_router.get("/notification-preferences", response=list[dict])
def my_notification_preferences(request: HttpRequest):  # type: ignore[no-untyped-def]
    from apps.comms.services import preference_rows

    return preference_rows(current_user(request))


@me_router.patch("/notification-preferences/{key}", response=Ok)
def set_notification_preference(  # type: ignore[no-untyped-def]
    request: HttpRequest, key: str, in_app: bool | None = None, email: bool | None = None
):
    from apps.comms.services import set_preference

    set_preference(current_user(request), key=key, in_app=in_app, email=email)
    return {"ok": True}


# ── User administration (FR-ADM-09) ───────────────────────────────────────


@users_router.get("", response=list[UserOut])
def list_users(  # type: ignore[no-untyped-def]
    request: HttpRequest,
    scope: str | None = None,
    tenant: str | None = None,
    role: str | None = None,
    status: str | None = None,
    q: str | None = None,
):
    """List users, with the filter semantics ``listUsers`` declares.

    A client_admin manages only their own portal users, so their view is
    narrowed to their own tenant here regardless of what they asked for.
    """
    user = current_user(request)
    require("users.manage")

    qs = User.objects.all()

    if user.role == Role.CLIENT_ADMIN:
        qs = qs.filter(tenant_id=user.tenant_id, scope="tenant")
    else:
        if scope:
            qs = qs.filter(scope=scope)
        if tenant:
            qs = qs.filter(tenant_id=tenant)

    if role:
        qs = qs.filter(role=role)
    if status:
        qs = qs.filter(status=status)
    if q:
        from django.db.models import Q

        needle = q.strip()
        qs = qs.filter(
            Q(name__icontains=needle)
            | Q(email__icontains=needle)
            | Q(name_ar__icontains=needle)
        )

    return [user_out(u) for u in qs.select_related("tenant")]


@users_router.get("/{user_id}", response=UserOut)
def get_user(request: HttpRequest, user_id: str):  # type: ignore[no-untyped-def]
    require("users.manage")
    actor = current_user(request)

    target = User.objects.filter(pk=user_id).first()
    if target is None:
        raise NotFound(f"No user {user_id}")

    _assert_may_administer(actor, target)
    return user_out(target)


@users_router.post("", response=dict)
def invite(request: HttpRequest, payload: InviteIn):  # type: ignore[no-untyped-def]
    """Invite a user. The inviter fixes the role, scope and tenant.

    A client_admin may invite only into their own tenant and only with client
    roles — checked here rather than trusted from the payload, because the
    payload is the thing being checked.
    """
    require("users.manage")
    actor = current_user(request)

    scope = payload.scope
    tenant_id = payload.tenant_id
    role = payload.role

    if actor.role == Role.CLIENT_ADMIN:
        scope = "tenant"
        tenant_id = str(actor.tenant_id)
        if role not in {Role.CLIENT_ADMIN, Role.CLIENT_VIEWER}:
            raise PermissionDenied(
                "A client administrator can only invite client roles",
                detail={"role": role},
            )
    elif role not in Role.values:
        raise ValidationFailed(f"Unknown role {role}", field="role")
    elif role == Role.SUPER_ADMIN and not has("platform.configure"):
        raise PermissionDenied("Only a super administrator can invite another")

    invitation, token = services.invite_user(
        email=payload.email,
        name=payload.name,
        name_ar=payload.name_ar,
        role=role,
        scope=scope,
        tenant_id=tenant_id,
        invited_by=actor,
    )

    delivered = registration.send_invitation(invitation, token)

    return {
        "id": str(invitation.pk),
        "email": invitation.email,
        "role": invitation.role,
        "expiresAt": invitation.expires_at,
        "delivered": delivered,
        # The token, but only where there is nowhere for an email to go.
        #
        # This used to be returned unconditionally, and the comment said why:
        # the mock transport delivers to an in-memory list, so without it an
        # invitation could not be completed in a demonstration. That is still
        # true of a demonstration and was never true of a deployment — an
        # invitation token in an API response is a credential in a log, a
        # browser history and whatever the console's own error reporting
        # captures, for an account that has not been created yet.
        #
        # So it travels when DEBUG is on, which is where the mock lives, and
        # the console falls back to showing the link only when `delivered` is
        # false. On a deployment with real mail both of those are the same
        # answer: the invitation went out and nobody needs to copy anything.
        **({"inviteToken": token} if settings.DEBUG else {}),
    }


@users_router.patch("/{user_id}/role", response=UserOut)
def set_role(request: HttpRequest, user_id: str, payload: RoleChangeIn):  # type: ignore[no-untyped-def]
    require("users.manage")
    actor = current_user(request)

    target = User.objects.filter(pk=user_id).first()
    if target is None:
        raise NotFound(f"No user {user_id}")

    _assert_may_administer(actor, target)

    if target.pk == actor.pk:
        raise PermissionDenied(
            "You cannot change your own role.",
            message_ar="لا يمكنك تغيير دورك الخاص.",
        )
    if payload.role == Role.SUPER_ADMIN and not has("platform.configure"):
        raise PermissionDenied("Only a super administrator can grant that role")

    return user_out(services.change_role(target, role=payload.role))


@users_router.post("/{user_id}/suspend", response=UserOut)
def suspend(request: HttpRequest, user_id: str, reason: str = ""):  # type: ignore[no-untyped-def]
    require("users.manage")
    actor = current_user(request)

    target = User.objects.filter(pk=user_id).first()
    if target is None:
        raise NotFound(f"No user {user_id}")

    _assert_may_administer(actor, target)
    if target.pk == actor.pk:
        raise PermissionDenied(
            "You cannot suspend your own account.",
            message_ar="لا يمكنك إيقاف حسابك الخاص.",
        )

    return user_out(services.suspend_user(target, reason=reason))


@users_router.post("/{user_id}/reactivate", response=UserOut)
def reactivate(request: HttpRequest, user_id: str):  # type: ignore[no-untyped-def]
    require("users.manage")
    actor = current_user(request)

    target = User.objects.filter(pk=user_id).first()
    if target is None:
        raise NotFound(f"No user {user_id}")

    _assert_may_administer(actor, target)
    return user_out(services.reactivate_user(target))


@users_router.get("/{user_id}/sessions", response=list[SessionOut])
def user_sessions(request: HttpRequest, user_id: str):  # type: ignore[no-untyped-def]
    require("users.manage")
    actor = current_user(request)

    target = User.objects.filter(pk=user_id).first()
    if target is None:
        raise NotFound(f"No user {user_id}")

    _assert_may_administer(actor, target)
    return services.list_sessions(target)


def _assert_may_administer(actor: User, target: User) -> None:
    """A client_admin administers only their own tenant's portal users.

    Checked on every user-administration endpoint rather than once in a
    filter, because a filter protects a list and does nothing for a lookup by
    id — which is exactly where an IDOR lives.
    """
    if actor.role != Role.CLIENT_ADMIN:
        return
    if target.scope != "tenant" or str(target.tenant_id) != str(actor.tenant_id):
        raise NotFound(f"No user {target.pk}")


@users_router.get("/{user_id}/audit", response=list[dict])
def user_audit(request: HttpRequest, user_id: str, limit: int = 50):  # type: ignore[no-untyped-def]
    """Recent authentication events for one user."""
    require("audit.view")
    actor = current_user(request)

    target = User.objects.filter(pk=user_id).first()
    if target is None:
        raise NotFound(f"No user {user_id}")
    _assert_may_administer(actor, target)

    from apps.audit.queries import search

    with operator_scope(
        request,
        str(target.tenant_id) if target.tenant_id else None,
        reason=f"user audit for {target.email}",
    ):
        return search(actor_id=str(target.pk), limit=limit)


@users_router.get("/statuses/options", response=list[str], auth=session_auth)
def status_options(request: HttpRequest):  # type: ignore[no-untyped-def]
    return list(UserStatus.values)
