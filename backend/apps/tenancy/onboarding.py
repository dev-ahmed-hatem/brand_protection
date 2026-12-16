"""Provisioning a tenant from a self-service registration (FR-TEN-07).

The operator-led path has always existed: an ``operator_admin`` fills in the
onboarding form, the tenant is created, a ``client_admin`` is invited. This is
the same destination reached from the other end — a client signs up, proves
they control the address, and a tenant exists.

**What is the same, deliberately.** The tenant is created by ``create_tenant``,
so it gets the same lifecycle, the same data encryption key in the same
transaction, and the same audit record. The CC lists are bootstrapped the same
way. The ``client_admin`` is an ordinary user row with an ordinary role. There
is no second kind of tenant, and nothing downstream can tell which door a client
came through — which is the property that keeps this from becoming a parallel
implementation that drifts.

**What is different, and why each difference exists.**

*The package is the smallest one.* A registrant has agreed to nothing and paid
nothing; the cadence and asset count they get are what the platform can afford
to give away. An operator raises it when there is a contract behind the
account, and that raise is an audited quota override (FR-QTA-02).

*The lifecycle is ``onboarding``, not ``active``.* Scanning runs in
``onboarding`` — a client who signed up to watch a domain sees results in
minutes, which is the whole point — but the state says plainly that nobody has
reviewed this account. Moving it to ``active`` is an operator's decision.

*Takedown submission stays blocked.* FR-TEN-06 requires a brand-seed
authorisation record before anything is filed on a brand's behalf, and a
self-registered client has lodged none. This is not an obstacle to work around:
we cannot act against a brand we cannot show we were authorised to represent,
and the one place that would be discovered is a provider's abuse desk. The
portal asks for the document as a step to complete rather than reporting it as
an error.

*The domain they named is not assumed to be theirs.* It is registered as a
monitored asset, which is a statement about what we watch rather than about who
owns it. Monitoring a domain requires no authority — it is public DNS — and the
authority question arrives at submission, where the brand seed answers it.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from django.db import transaction

from apps.common.catalogues import SELF_SERVICE_TIER
from apps.common.enums import AssetType, Role
from apps.common.errors import Conflict

from .models import Tenant

logger = logging.getLogger(__name__)

#: Longest a short name may be, from the model. Derived rather than imported as
#: a constant because the model is the authority on its own column.
_SHORT_NAME_MAX = 40


@dataclass(frozen=True, slots=True)
class Provisioned:
    """What a verified registration produced."""

    tenant: Tenant
    user: object  # apps.accounts.models.User
    asset: object | None  # apps.assets.models.Asset


@transaction.atomic
def provision_from_registration(registration) -> Provisioned:  # type: ignore[no-untyped-def]
    """Create the tenant, the client administrator and the first asset.

    One transaction, because a tenant with no administrator is a tenant nobody
    can reach and a user with no tenant is an account that 404s on every portal
    screen. Either half without the other is worse than neither.

    Idempotent on the registration: verifying a token twice — which a mail
    client that prefetches links will do by itself — returns what the first
    verification produced instead of creating a second tenant.
    """
    from apps.accounts.models import User

    from . import services

    if registration.tenant_id is not None:
        tenant = Tenant.objects.filter(pk=registration.tenant_id).first()
        existing = User.objects.filter(email=registration.email).first()
        if tenant is not None and existing is not None:
            asset = _primary_asset(tenant, registration.primary_domain)
            return Provisioned(tenant=tenant, user=existing, asset=asset)

    if User.objects.filter(email=registration.email).exists():
        # Reached when the address was registered through this flow and then
        # invited by an operator, or registered twice before either was
        # verified. The account that exists wins; the registrant signs in.
        raise Conflict(
            "An account already exists for that address. Sign in instead, or "
            "use the password reset link if you have forgotten it.",
            message_ar=(
                "يوجد حساب بهذا البريد الإلكتروني بالفعل. سجّل الدخول، أو "
                "استخدم رابط إعادة تعيين كلمة المرور."
            ),
            field="email",
        )

    tenant = _create_tenant(registration)
    services.bootstrap_tenant(tenant)
    user = _create_administrator(registration, tenant)
    asset = _create_primary_asset(registration, tenant)

    return Provisioned(tenant=tenant, user=user, asset=asset)


def _create_tenant(registration) -> Tenant:  # type: ignore[no-untyped-def]
    from . import services

    return services.create_tenant(
        name=registration.organisation,
        name_ar=registration.organisation_ar or registration.organisation,
        short_name=unique_short_name(registration.organisation),
        sector=registration.sector or "Not stated",
        sector_ar="",
        package_tier=SELF_SERVICE_TIER,
        locale=registration.locale,
        # The package's own minimum cadence governs regardless; naming daily
        # here keeps a Basic tenant from being created asking for hourly and
        # then being refused by `enforce_cadence_allowed` on its first scan.
        default_cadence="daily",
    )


def _create_administrator(registration, tenant: Tenant):  # type: ignore[no-untyped-def]
    from apps.accounts.models import User, UserStatus
    from apps.comms.services import ensure_preferences

    user = User.objects.create(
        email=registration.email,
        name=registration.name,
        role=Role.CLIENT_ADMIN,
        scope="tenant",
        tenant=tenant,
        status=UserStatus.ACTIVE,
        locale=registration.locale,
        timezone=tenant.timezone,
        # Already proved: they followed a link sent to this address.
        # `password_changed_at` is stamped here rather than by `set_password`
        # because the hash was computed when they registered, which is when
        # they last chose it.
        password=registration.password_hash,
        password_changed_at=registration.created_at,
    )
    ensure_preferences(user)

    from apps.audit.services import record

    record(
        category="auth",
        action="account.self_registered",
        action_ar="تسجيل ذاتي لحساب",
        object_type="user",
        object_id=str(user.pk),
        tenant_id=str(tenant.pk),
        after=f"{user.email} as client_admin of {tenant.name}",
    )
    return user


def _create_primary_asset(registration, tenant: Tenant):  # type: ignore[no-untyped-def]
    """Register the domain they signed up to watch.

    Failure here does not fail the provisioning. A domain that will not
    normalise — a typo, an address with a path in it — must not cost somebody
    their account; the portal's first-run screen asks for it again, which is a
    better place to correct a typo than an error page after an email link.
    """
    domain = (registration.primary_domain or "").strip()
    if not domain:
        return None

    from apps.assets.services import create_asset
    from apps.common.context import tenant_context

    try:
        with tenant_context(str(tenant.pk)):
            return create_asset(
                tenant,
                label=f"{tenant.name} primary domain",
                asset_type=AssetType.DOMAIN,
                value=domain,
            )
    except Exception:  # noqa: BLE001 - a bad domain must not cost the account
        logger.warning(
            "could not register the primary domain from a registration",
            extra={"tenant": str(tenant.pk), "domain": domain},
            exc_info=True,
        )
        return None


def _primary_asset(tenant: Tenant, domain: str):  # type: ignore[no-untyped-def]
    from apps.assets.models import Asset
    from apps.common.context import tenant_context

    if not domain:
        return None
    with tenant_context(str(tenant.pk)):
        return (
            Asset.objects.for_tenant(str(tenant.pk))
            .filter(asset_type=AssetType.DOMAIN)
            .order_by("created_at")
            .first()
        )


def unique_short_name(organisation: str) -> str:
    """A short name nobody else holds, derived from the organisation's.

    ``create_tenant`` refuses a duplicate, and in the operator-led flow that
    refusal is correct: a human chose the name and should be told it is taken.
    Here nobody chose it — it was derived — so a collision is the platform's
    problem rather than the registrant's, and a numeric suffix is the answer.

    Unbounded in principle, bounded in practice by the column width; the
    fallback is the only branch that can produce an unreadable name, and it is
    reached only after a hundred organisations have picked names that collide
    in their first forty characters.
    """
    cleaned = " ".join((organisation or "").split())[:_SHORT_NAME_MAX].strip()
    base = cleaned or "Client"

    if not Tenant.objects.filter(short_name=base).exists():
        return base

    for suffix in range(2, 100):
        tail = f"-{suffix}"
        candidate = f"{base[: _SHORT_NAME_MAX - len(tail)]}{tail}"
        if not Tenant.objects.filter(short_name=candidate).exists():
            return candidate

    from apps.common import crypto

    return f"{base[:_SHORT_NAME_MAX - 7]}-{crypto.new_token(3)[:6]}"
