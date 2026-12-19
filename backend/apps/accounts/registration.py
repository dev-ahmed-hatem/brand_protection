"""Self-service sign-up: register, verify, resend (FR-TEN-07).

Three unauthenticated endpoints' worth of logic, and every decision here is
about the fact that they are unauthenticated. Anyone on the internet can call
them, so each one is either rate-limited, enumeration-safe, or both.

**Registering creates no account.** It creates a :class:`Registration`, which is
a claim that somebody controls an address. Creating a user from an unverified
claim would let anybody occupy an address they do not own — permanently, since
the real owner could then never register it. The account and the tenant come
into existence when the claim is proved, in
``apps.tenancy.onboarding.provision_from_registration``.

**Registering tells the caller nothing about who is registered.** The response
is identical whether the address is new, already registered, or already has a
pending registration — the same rule the password-reset endpoint follows, for
the same reason. A sign-up form that answers "that address is taken" is an
account-enumeration oracle, and on this platform the accounts are the client
list.

**The password is hashed on arrival.** A registration table holding plaintext
for a day is a worse place to keep a password than the user table, and people
reuse them. It is hashed with the configured hasher, which means the hash moves
to the user row unchanged on verification: the registrant's password is never
known to us at any point.

**Resending is bounded.** The endpoint sends mail to an address the caller
named, which is a way to have us repeatedly email somebody if it is not
capped. Three sends per registration, and the response is the same once the
cap is reached.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.db import transaction
from django.http import HttpRequest
from django.utils import timezone

from apps.common import crypto
from apps.common.context import system_context
from apps.common.errors import NotFound, ValidationFailed

from .models import Registration, User

logger = logging.getLogger(__name__)

#: How long a verification link works for.
#:
#: Longer than a password reset's two hours, because a reset is something you
#: asked for a moment ago and a sign-up may be interrupted — a client who
#: registers at the end of the day and opens the mail the next morning should
#: not have to start again. Short enough that an address is not held
#: indefinitely by somebody who typed it by mistake.
VERIFICATION_TTL = timedelta(hours=48)

#: Verification emails per registration, including the first.
MAX_SENDS = 3

#: Registrations accepted from one address inside the window. Low, because a
#: second registration for an address that already has a pending one is almost
#: always somebody who did not receive the first — which is what the resend
#: endpoint is for.
MAX_PER_EMAIL = 3
REGISTRATION_WINDOW = timedelta(hours=24)

#: Registrations accepted from one address of the network per window. The
#: coarse control: it does not stop a determined signup flood, and it does stop
#: the trivial one.
MAX_PER_IP = 10


@dataclass(frozen=True, slots=True)
class RegistrationRequest:
    """What a sign-up form sends. Validated before anything is written."""

    email: str
    name: str
    password: str
    organisation: str
    organisation_ar: str = ""
    sector: str = ""
    primary_domain: str = ""
    locale: str = "en"


def register(payload: RegistrationRequest, *, request: HttpRequest | None = None) -> str:
    """Record a registration and return the verification token.

    Returns an empty string when nothing was recorded — an address that already
    has an account, or a caller past a throttle. The endpoint answers
    identically either way; only the presence of a token decides whether an
    email goes out, and the caller cannot see which happened.

    Validation that *is* reported: the password policy and the shape of the
    required fields. Those are about the form the caller just submitted rather
    than about who else exists, so refusing them in detail reveals nothing and
    saves a round trip.
    """
    email = payload.email.strip().lower()
    name = " ".join(payload.name.split())
    organisation = " ".join(payload.organisation.split())

    if not email or "@" not in email:
        raise ValidationFailed(
            "Enter the email address you want the account to use.",
            message_ar="أدخل البريد الإلكتروني الذي سيُستخدم للحساب.",
            field="email",
        )
    if not name:
        raise ValidationFailed(
            "Enter your name.", message_ar="أدخل اسمك.", field="name"
        )
    if not organisation:
        raise ValidationFailed(
            "Enter the name of the organisation this account is for.",
            message_ar="أدخل اسم الجهة التي يخص هذا الحساب.",
            field="organisation",
        )

    # The password policy is applied here, against an unsaved user carrying the
    # values the validators actually compare against: UserAttributeSimilarity
    # rejects a password that looks like the email or the name, and it can only
    # do that if it is given them.
    from .services import assert_password_allowed

    assert_password_allowed(
        payload.password,
        user=User(email=email, name=name),
        field="password",
    )

    if not _within_limits(email, request):
        return ""

    if User.objects.filter(email=email).exists():
        # Silently. An account exists; saying so would answer a question the
        # caller is not entitled to ask. They can sign in, or reset.
        logger.info("registration for an address that already has an account")
        return ""

    token = crypto.new_token()
    with system_context("self-service registration"):
        Registration.objects.create(
            email=email,
            name=name,
            password_hash=make_password(payload.password),
            organisation=organisation,
            organisation_ar=" ".join(payload.organisation_ar.split()),
            sector=" ".join(payload.sector.split()),
            primary_domain=payload.primary_domain.strip().lower(),
            locale=payload.locale if payload.locale in {"en", "ar"} else "en",
            token_fingerprint=crypto.token_fingerprint(token),
            expires_at=timezone.now() + VERIFICATION_TTL,
            requested_ip=_client_ip(request),
        )

    return token


def _within_limits(email: str, request: HttpRequest | None) -> bool:
    since = timezone.now() - REGISTRATION_WINDOW

    recent = Registration.objects.filter(email=email, created_at__gte=since)
    if recent.count() >= MAX_PER_EMAIL:
        logger.info("registration throttled by address")
        return False

    ip = _client_ip(request)
    from_ip = Registration.objects.filter(requested_ip=ip, created_at__gte=since)
    if ip and from_ip.count() >= MAX_PER_IP:
        logger.info("registration throttled by network address")
        return False

    return True


def _client_ip(request: HttpRequest | None) -> str | None:
    if request is None:
        return None
    from apps.common.middleware import client_ip

    return client_ip(request)


@transaction.atomic
def verify(token: str):  # type: ignore[no-untyped-def]
    """Prove a registration and provision everything it implies.

    Returns the ``Provisioned`` record from
    ``apps.tenancy.onboarding``: the tenant, the client administrator, and the
    monitored asset for the domain they named.

    The token is consumed here. A second call with the same token returns the
    same result rather than failing — mail clients prefetch links, and a client
    whose antivirus opened the link before they did should not be told their
    registration is invalid.
    """
    row = (
        Registration.objects.select_for_update()
        .filter(token_fingerprint=crypto.token_fingerprint(token))
        .first()
    )
    if row is None:
        raise NotFound(
            "That verification link is not valid. Register again, or sign in if "
            "you have already completed this.",
            message_ar=(
                "رابط التحقق غير صالح. سجّل من جديد، أو سجّل الدخول إن كنت قد "
                "أكملت التسجيل مسبقاً."
            ),
        )

    if row.verified_at is not None:
        # Already done. Provisioning is idempotent on the row, so this returns
        # what the first verification produced.
        from apps.tenancy.onboarding import provision_from_registration

        with system_context("self-service verification"):
            return provision_from_registration(row)

    if row.expires_at <= timezone.now():
        raise NotFound(
            "That verification link has expired. Register again and a new one "
            "will be sent.",
            message_ar="انتهت صلاحية رابط التحقق. سجّل من جديد ليُرسل رابط جديد.",
        )

    from apps.tenancy.onboarding import provision_from_registration

    with system_context("self-service verification"):
        provisioned = provision_from_registration(row)

        row.verified_at = timezone.now()
        row.tenant = provisioned.tenant
        row.save(update_fields=["verified_at", "tenant"])

        # Every other pending registration for this address is spent at the
        # same time. Leaving them live would mean a second link, sent before
        # this one was followed, still arriving at a flow that now has an
        # account to collide with.
        Registration.objects.filter(email=row.email, verified_at__isnull=True).exclude(
            pk=row.pk
        ).update(expires_at=timezone.now())

    return provisioned


def resend(email: str, *, request: HttpRequest | None = None) -> str:
    """A fresh token for a pending registration, or an empty string.

    Empty for an address with no pending registration, one that is already
    verified, or one past the send cap. The endpoint answers identically in
    every case: this is the same enumeration oracle as the sign-up form, with
    the added property that a caller could otherwise use it to have us mail
    somebody three times a minute.

    The token is rotated rather than reused, so the link in the newest email is
    the only one that works — a client who receives two and clicks the older
    one would otherwise be told, correctly but uselessly, that it is invalid.
    """
    cleaned = email.strip().lower()
    row = (
        Registration.objects.filter(
            email=cleaned, verified_at__isnull=True, expires_at__gt=timezone.now()
        )
        .order_by("-created_at")
        .first()
    )
    if row is None or row.sends >= MAX_SENDS:
        return ""

    token = crypto.new_token()
    with system_context("self-service registration resend"):
        row.token_fingerprint = crypto.token_fingerprint(token)
        row.expires_at = timezone.now() + VERIFICATION_TTL
        row.sends += 1
        row.save(update_fields=["token_fingerprint", "expires_at", "sends"])

    return token


def send_verification(registration_email: str, token: str, *, locale: str = "en") -> bool:
    """Email the verification link. Returns whether the transport accepted it.

    A failure is logged and not raised. The registration is already recorded and
    the resend endpoint exists; failing the request would leave the caller
    believing nothing happened while a row says otherwise, and a second attempt
    would then hit the duplicate-address branch and tell them nothing at all.
    """
    from adapters.base import mail_transport
    from adapters.mail.base import OutboundMail
    from apps.common.links import app_url
    from apps.comms.services import _mailbox  # noqa: PLC2701

    mailbox = _mailbox("general")
    if mailbox is None:
        logger.warning("no general mailbox configured; verification email not sent")
        return False

    link = app_url("/verify-email", locale=locale, token=token)
    hours = int(VERIFICATION_TTL.total_seconds() // 3600)

    if locale == "ar":
        subject = f"أكمل تسجيلك في {settings.BRAND['name_ar_phrase']}"
        body = (
            "شكراً لتسجيلك. افتح الرابط التالي لتأكيد بريدك الإلكتروني "
            f"وتفعيل حسابك خلال {hours} ساعة:\n\n"
            f"{link}\n\n"
            "إن لم تكن أنت من سجّل، تجاهل هذه الرسالة ولن يُنشأ أي حساب."
        )
    else:
        subject = f"Confirm your {settings.BRAND['name']} registration"
        body = (
            "Thank you for registering. Open this link within "
            f"{hours} hours to confirm your email address and activate your "
            "account:\n\n"
            f"{link}\n\n"
            "If you did not register, ignore this message — no account will be "
            "created, and nothing further will be sent."
        )

    try:
        result = mail_transport().send(
            OutboundMail(
                from_address=mailbox.address,
                to=(registration_email,),
                subject=subject,
                body=body,
                language=locale,
            )
        )
    except Exception:  # noqa: BLE001 - see the docstring
        logger.warning("verification email could not be sent", exc_info=True)
        return False

    if not result.accepted:
        logger.warning(
            "verification email was refused by the transport",
            extra={"error": result.error},
        )
    return result.accepted


def send_invitation(invitation, token: str) -> bool:  # type: ignore[no-untyped-def]
    """Email an invitation link. Returns whether the transport accepted it.

    ``invite_user`` sent nothing at all before this: it created the person and
    the token, and the endpoint handed the raw token back in the response for
    an operator to copy out of the JSON and get to the invitee by some other
    means. That was honest about the mock transport and is not a way to run an
    invitation flow.

    A failure is reported rather than raised. The invitation row exists and the
    account is waiting; failing the request would leave an operator believing
    nothing happened while a row says otherwise, and the second attempt would
    then refuse as a duplicate. The console shows the link when ``delivered``
    comes back false.

    The link carries the invitee's own language where the invitation knows it,
    because every frontend route lives under ``/[locale]`` and a link that
    omits one is redirected rather than served.
    """
    from adapters.base import mail_transport
    from adapters.mail.base import OutboundMail
    from apps.common.links import app_url
    from apps.comms.services import _mailbox  # noqa: PLC2701

    mailbox = _mailbox("general")
    if mailbox is None:
        logger.warning("no general mailbox configured; invitation email not sent")
        return False

    locale = "ar" if getattr(invitation, "scope", "") == "tenant" and _tenant_locale(
        invitation
    ) == "ar" else "en"
    link = app_url("/accept-invite", locale=locale, token=token)
    inviter = getattr(invitation.invited_by, "name", "") or "the operations team"

    if locale == "ar":
        subject = f"دعوة للانضمام إلى {settings.BRAND['name_ar_phrase']}"
        body = (
            f"دعاك {inviter} للانضمام إلى {settings.BRAND['name_ar_phrase']} "
            "لحماية العلامة التجارية.\n\n"
            "افتح الرابط التالي لتعيين كلمة المرور وتفعيل حسابك:\n\n"
            f"{link}\n\n"
            f"ينتهي هذا الرابط في {invitation.expires_at:%Y-%m-%d %H:%M} بالتوقيت العالمي.\n"
            "إن لم تكن تتوقع هذه الدعوة، تجاهل الرسالة."
        )
    else:
        subject = f"You have been invited to {settings.BRAND['name']}"
        body = (
            f"{inviter} has invited you to {settings.BRAND['name']}, the brand "
            "protection platform.\n\n"
            "Open this link to set a password and activate your account:\n\n"
            f"{link}\n\n"
            f"The link expires on {invitation.expires_at:%Y-%m-%d %H:%M} UTC.\n"
            "If you were not expecting this invitation, ignore this message."
        )

    try:
        result = mail_transport().send(
            OutboundMail(
                from_address=mailbox.address,
                to=(invitation.email,),
                subject=subject,
                body=body,
                language=locale,
            )
        )
    except Exception:  # noqa: BLE001 - see the docstring
        logger.warning("invitation email could not be sent", exc_info=True)
        return False

    return result.accepted


def _tenant_locale(invitation) -> str:  # type: ignore[no-untyped-def]
    tenant = getattr(invitation, "tenant", None)
    return getattr(tenant, "locale", "en") if tenant is not None else "en"


def purge_expired(*, older_than: timedelta = timedelta(days=30)) -> int:
    """Delete unverified registrations well past their expiry.

    They hold a password hash and an email address for an account that was
    never created, which is personal data with no purpose once the link is
    dead (NFR-PRV-01, data minimisation). Verified rows are kept: they are the
    provenance of a tenant, and the tenant is still here.
    """
    cutoff = timezone.now() - older_than
    deleted, _ = Registration.objects.filter(
        verified_at__isnull=True, expires_at__lt=cutoff
    ).delete()
    return deleted
