"""Shared fixtures.

The fixtures build tenants and users through the real service layer rather
than with ``baker.make``, for the same reason the seed command runs the real
pipeline: a tenant created by poking rows into tables has no data encryption
key, no audit chain and no package limits, and a test built on one proves
things about a state production can never be in.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from django.utils import timezone

from apps.common.context import Principal, system_context, tenant_context, use_principal


@pytest.fixture(autouse=True)
def _no_ambient_principal():
    """Every test starts with no principal bound.

    Autouse and deliberate: the scoping layer's whole contract is that an
    unbound context yields zero rows, so a test suite that quietly ran as a
    superuser would never exercise it. Tests that need a principal enter one
    explicitly.
    """
    from apps.common.context import ANONYMOUS, _principal

    token = _principal.set(ANONYMOUS)
    yield
    _principal.reset(token)


@pytest.fixture
def packages(db):
    from apps.tenancy.models import Package, PackageLimit

    created = {}
    for tier, limits in {
        "basic": {"domains": "5", "handles": "5", "takedowns": "10", "interval": "daily"},
        "pro": {"domains": "25", "handles": "20", "takedowns": "50", "interval": "every_6h"},
        "enterprise": {
            "domains": "100", "handles": "100", "takedowns": "unlimited",
            "interval": "hourly",
        },
    }.items():
        package = Package.objects.create(tier=tier, name=tier.title(), name_ar=tier)
        for name, value in limits.items():
            PackageLimit.objects.create(
                package=package, limit_name=name, limit_value=value
            )
        created[tier] = package
    return created


@pytest.fixture
def scoring_rules(db):
    from apps.scoring.services import seed_scoring_rules

    seed_scoring_rules()


@pytest.fixture
def mailboxes(db):
    from apps.comms.models import Mailbox

    return [
        Mailbox.objects.create(
            address=f"{purpose}@operator.example",
            label=purpose.title(),
            purpose=purpose,
            transport="mock",
        )
        for purpose in ("takedown", "escalation", "reports", "general")
    ]


def _make_tenant(short_name: str, tier: str = "pro", **overrides):
    from apps.tenancy.services import create_tenant, record_brand_authorisation, set_lifecycle

    with system_context("test fixture"):
        tenant = create_tenant(
            name=f"{short_name} Holdings",
            name_ar=f"{short_name} القابضة",
            short_name=short_name,
            sector="Testing",
            sector_ar="اختبار",
            package_tier=tier,
            **overrides,
        )
        set_lifecycle(tenant, "active")

        with tenant_context(str(tenant.pk)):
            record_brand_authorisation(
                tenant,
                authorising_party=f"{short_name} Legal",
                document_name="authorisation.pdf",
                effective_from=date(2026, 1, 1),
                expires_at=date(2028, 1, 1),
            )
    return tenant


@pytest.fixture
def tenant_a(db, packages):
    return _make_tenant("Alpha", "enterprise")


@pytest.fixture
def tenant_b(db, packages):
    return _make_tenant("Beta", "pro")


@pytest.fixture
def basic_tenant(db, packages):
    return _make_tenant("Gamma", "basic")


def _make_user(email: str, role: str, tenant=None, **extra):
    from apps.accounts.models import User, UserStatus

    return User.objects.create_user(
        email=email,
        password="TestPassword!2026",
        name=email.split("@")[0].replace(".", " ").title(),
        name_ar="مستخدم",
        role=role,
        scope="tenant" if tenant else "operator",
        tenant=tenant,
        status=UserStatus.ACTIVE,
        mfa_enrolled=not tenant,
        **extra,
    )


@pytest.fixture
def analyst(db):
    return _make_user("analyst@operator.example", "analyst")


@pytest.fixture
def other_analyst(db):
    return _make_user("analyst2@operator.example", "analyst")


@pytest.fixture
def approver(db):
    return _make_user("approver@operator.example", "approver")


@pytest.fixture
def other_approver(db):
    return _make_user("approver2@operator.example", "approver")


@pytest.fixture
def operator_admin(db):
    return _make_user("opadmin@operator.example", "operator_admin", is_staff=True)


@pytest.fixture
def super_admin(db):
    return _make_user("super@operator.example", "super_admin", is_staff=True)


@pytest.fixture
def client_admin_a(db, tenant_a):
    return _make_user("admin@alpha.example", "client_admin", tenant_a)


@pytest.fixture
def client_viewer_a(db, tenant_a):
    return _make_user("viewer@alpha.example", "client_viewer", tenant_a)


@pytest.fixture
def client_admin_b(db, tenant_b):
    return _make_user("admin@beta.example", "client_admin", tenant_b)


def principal_for(user, *, tenant_id=None, cross_tenant=False):
    """A principal matching what the middleware would resolve for this user."""
    return Principal(
        actor_type="user",
        actor_id=str(user.pk),
        actor_label=user.name,
        role=user.role,
        scope=user.scope,
        tenant_id=(
            str(tenant_id)
            if tenant_id
            else (str(user.tenant_id) if user.tenant_id else None)
        ),
        cross_tenant=cross_tenant,
        correlation_id="test",
    )


@pytest.fixture
def acting():
    """Act as a user, optionally scoped to a tenant.

    Usage::

        with acting(analyst, tenant_a):
            ...
    """

    def _acting(user, tenant=None, *, cross_tenant=False):
        return use_principal(
            principal_for(
                user,
                tenant_id=str(tenant.pk) if tenant is not None else None,
                cross_tenant=cross_tenant,
            )
        )

    return _acting


@pytest.fixture
def asset_a(db, tenant_a):
    from apps.assets.services import create_asset

    with system_context("test fixture"), tenant_context(str(tenant_a.pk)):
        return create_asset(
            tenant_a,
            label="Primary domain",
            asset_type="domain",
            value="alpha-holdings.com",
        )


@pytest.fixture
def case_a(db, tenant_a, scoring_rules):
    """One case in tenant A, created through the real case service."""
    from apps.cases.services import identity_key, open_or_update_case

    with system_context("test fixture"), tenant_context(str(tenant_a.pk)):
        outcome = open_or_update_case(
            tenant=tenant_a,
            identity=identity_key(
                asset_type="domain", normalised_identifier="alpha-login.com"
            ),
            identifier="alpha-login.com",
            severity="high",
            abuse_type="cloned_login",
            hosting_state="live_login_form",
            source="nrd",
            score=72,
        )
        return outcome.case


@pytest.fixture
def case_b(db, tenant_b, scoring_rules):
    from apps.cases.services import identity_key, open_or_update_case

    with system_context("test fixture"), tenant_context(str(tenant_b.pk)):
        outcome = open_or_update_case(
            tenant=tenant_b,
            identity=identity_key(
                asset_type="domain", normalised_identifier="beta-login.com"
            ),
            identifier="beta-login.com",
            severity="critical",
            abuse_type="phishing",
            hosting_state="live_login_form",
            source="ct",
            score=88,
        )
        return outcome.case


@pytest.fixture
def playbook(db):
    from apps.takedown.models import Playbook

    return Playbook.objects.create(
        provider="Test registrar",
        kind="registrar",
        channel="email",
        destination="abuse@registrar.example",
        applies_to=[],
        requires_brand_seed=True,
        escalate_after_days=3,
        language="en",
    )


@pytest.fixture
def evidence_a(db, tenant_a, case_a):
    """A small evidence chain on case A, written through the real store."""
    from apps.evidence.services import store_artifact

    with system_context("test fixture"), tenant_context(str(tenant_a.pk)):
        return [
            store_artifact(
                case=case_a,
                kind=kind,
                data=payload,
                content_type="application/json",
                agent_version="test/1.0",
            )
            for kind, payload in (
                ("headers", b'{"server": "nginx"}'),
                ("dns", b'{"a": ["203.0.113.4"]}'),
                ("rdap", b'{"registrar": "Test"}'),
            )
        ]


@pytest.fixture
def frozen_now():
    return timezone.now()


@pytest.fixture
def past():
    return timezone.now() - timedelta(days=3)
