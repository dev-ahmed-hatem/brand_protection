"""Self-service sign-up, end to end (FR-TEN-07).

Three unauthenticated endpoints, which is what almost every test here is about.
Anyone on the internet can call them, so the properties worth pinning down are
the ones that stop them being useful to somebody who is not a prospective
client:

* registering **creates no account**, because an unverified claim that somebody
  controls an address must not let them occupy it;
* registering **says nothing about who is registered**, because a sign-up form
  that answers "that address is taken" enumerates the client list;
* resending is **capped**, because it mails an address the caller named.

And then the part that is the actual product: a verified registration produces
a tenant with a data encryption key, a client administrator who can sign in, and
the domain they named registered as a monitored asset — with takedown submission
still blocked, because nobody has lodged authority to act on that brand.
"""

from __future__ import annotations

import pytest
from django.test import Client
from django.utils import timezone

from apps.accounts import registration
from apps.accounts.models import Registration, User
from apps.common.context import system_context
from apps.tenancy.models import Tenant

GOOD_PASSWORD = "Quarry-Lantern-8821"


def payload(**overrides):
    body = {
        "email": "hessa@alnoor-example.com",
        "name": "Hessa Al-Mutairi",
        "password": GOOD_PASSWORD,
        "organisation": "Bank Al-Noor",
        "organisationAr": "بنك النور",
        "sector": "Retail banking",
        "primaryDomain": "alnoor-example.com",
        "locale": "en",
    }
    body.update(overrides)
    return body


def register(client: Client | None = None, **overrides):
    return (client or Client()).post(
        "/api/v1/auth/register",
        data=payload(**overrides),
        content_type="application/json",
    )


def token_for(email: str) -> str:
    """Mint a usable token by re-issuing one through the resend path.

    The real token is only ever in the email. Reading the fingerprint back out
    of the row would not help — it is a one-way hash, which is the point — so
    the test takes the same route a client does when the first mail did not
    arrive.
    """
    return registration.resend(email)


@pytest.fixture
def packages_and_mailbox(packages, mailboxes):
    """A deployment that can accept a registration and send an email."""
    return packages


# -- Registering -------------------------------------------------------------


@pytest.mark.django_db
def test_registering_records_a_claim_and_creates_no_account(packages_and_mailbox):
    """An unverified registration must not be a user.

    Creating one would let anybody occupy an address they do not own, and
    permanently: the real owner could then never register it.
    """
    response = register()

    assert response.status_code == 200, response.content
    assert response.json() == {"ok": True}

    assert Registration.objects.count() == 1
    row = Registration.objects.get()
    assert row.email == "hessa@alnoor-example.com"
    assert row.organisation == "Bank Al-Noor"
    assert row.primary_domain == "alnoor-example.com"
    assert row.verified_at is None

    assert not User.objects.filter(email="hessa@alnoor-example.com").exists()
    assert not Tenant.objects.filter(name="Bank Al-Noor").exists()


@pytest.mark.django_db
def test_the_password_is_hashed_before_it_is_stored(packages_and_mailbox):
    """A registration table holding plaintext for two days is a worse place to
    keep a password than the user table, and people reuse them."""
    register()

    stored = Registration.objects.get().password_hash
    assert GOOD_PASSWORD not in stored
    assert stored.startswith("argon2") or "$" in stored


@pytest.mark.django_db
def test_an_address_that_already_has_an_account_gets_the_same_answer(
    packages_and_mailbox, client_admin_a
):
    """The enumeration oracle this endpoint must not be.

    On this platform the accounts are the client list, so "that address is
    taken" tells a caller who our clients are.
    """
    response = register(email=client_admin_a.email)

    assert response.status_code == 200
    assert response.json() == {"ok": True}
    # Nothing was recorded, and nothing said so.
    assert not Registration.objects.filter(email=client_admin_a.email).exists()


@pytest.mark.django_db
def test_a_weak_password_is_refused_with_the_rule_it_broke(packages_and_mailbox):
    """Reported in detail, unlike the address checks.

    The password policy is a fact about the form just submitted rather than
    about who else exists, so stating it reveals nothing and saves a round
    trip. "This password is too short. It must contain at least 12
    characters." is actionable in a way that "invalid" is not.
    """
    response = register(password="short")

    assert response.status_code == 422, response.content
    body = response.json()
    assert body["field"] == "password"
    assert "12 characters" in body["message"]
    assert Registration.objects.count() == 0


@pytest.mark.django_db
def test_a_password_that_looks_like_the_email_is_refused(packages_and_mailbox):
    """UserAttributeSimilarityValidator can only do this if it is given the
    attributes, which is why `register` builds an unsaved User to check
    against rather than passing None."""
    response = register(password="hessa@alnoor-example.com")

    assert response.status_code == 422, response.content
    assert response.json()["field"] == "password"


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("field", "value"),
    [("email", "not-an-email"), ("name", "   "), ("organisation", "")],
)
def test_a_missing_required_field_names_itself(packages_and_mailbox, field, value):
    response = register(**{field: value})

    assert response.status_code == 422, response.content
    assert response.json()["field"] == field


@pytest.mark.django_db
def test_registrations_from_one_address_are_capped(packages_and_mailbox):
    """A second registration for a pending address is almost always somebody
    who did not receive the first, which is what resending is for."""
    for _ in range(registration.MAX_PER_EMAIL):
        assert register().status_code == 200

    assert register().status_code == 200  # same answer
    assert Registration.objects.count() == registration.MAX_PER_EMAIL


# -- Verifying ---------------------------------------------------------------


@pytest.mark.django_db
def test_verifying_provisions_a_tenant_an_administrator_and_the_domain(
    packages_and_mailbox,
):
    """The whole product, in one call.

    A client who signed up to watch a domain has: a tenant with a data
    encryption key, an account they can sign in to, and that domain registered
    as a monitored asset.
    """
    register()
    token = token_for("hessa@alnoor-example.com")

    client = Client()
    response = client.post(
        "/api/v1/auth/verify-email",
        data={"token": token},
        content_type="application/json",
    )

    assert response.status_code == 200, response.content
    assert response.json()["status"] == "authenticated"
    # A tenant user has no console; the scope decides, not the caller.
    assert response.json()["next"] == "/portal"

    tenant = Tenant.objects.get(name="Bank Al-Noor")
    assert tenant.lifecycle == "onboarding"
    assert tenant.package.tier == "basic"
    assert tenant.locale == "en"
    # Provisioned in the same transaction: a tenant without one cannot store
    # evidence, and discovering that at capture time is a scan that fails for a
    # reason nobody configured.
    assert tenant.keys.filter(is_active=True).exists()

    user = User.objects.get(email="hessa@alnoor-example.com")
    assert user.role == "client_admin"
    assert user.scope == "tenant"
    assert user.tenant_id == tenant.pk
    assert user.status == "active"
    assert user.check_password(GOOD_PASSWORD)

    from apps.assets.models import Asset

    asset = Asset.unsafe.get(tenant=tenant)
    assert asset.normalised_value == "alnoor-example.com"
    assert asset.asset_type == "domain"
    assert asset.is_active


@pytest.mark.django_db
def test_a_verified_client_still_cannot_file_a_takedown(packages_and_mailbox):
    """FR-TEN-06, and it is the right posture rather than an oversight.

    We cannot act against a brand we cannot show we were authorised to
    represent, and the place that would be discovered is a provider's abuse
    desk. The portal asks for the document as a step to complete.
    """
    from apps.common.errors import Conflict
    from apps.tenancy.services import assert_may_submit_takedowns

    register()
    registration.verify(token_for("hessa@alnoor-example.com"))

    tenant = Tenant.objects.get(name="Bank Al-Noor")
    assert tenant.may_submit_takedowns() is False

    with pytest.raises(Conflict) as blocked:
        assert_may_submit_takedowns(tenant)

    assert "authorisation" in str(blocked.value).lower()


@pytest.mark.django_db
def test_a_verified_tenant_is_scanned_despite_being_in_onboarding(
    packages_and_mailbox,
):
    """Scanning runs in `onboarding`, and that is the point.

    A client who signed up to watch a domain sees results in minutes. The
    lifecycle says nobody has reviewed the account; it does not say the
    platform is idle.
    """
    register()
    provisioned = registration.verify(token_for("hessa@alnoor-example.com"))

    assert provisioned.tenant.is_scanning is True

    from apps.tenancy.services import scanning_tenant_ids

    with system_context("test"):
        assert str(provisioned.tenant.pk) in scanning_tenant_ids()


@pytest.mark.django_db
def test_verifying_twice_is_idempotent(packages_and_mailbox):
    """Mail clients prefetch links. A client whose antivirus opened the link
    before they did must not be told their registration is invalid."""
    register()
    token = token_for("hessa@alnoor-example.com")

    first = registration.verify(token)
    second = registration.verify(token)

    assert first.tenant.pk == second.tenant.pk
    assert Tenant.objects.filter(name="Bank Al-Noor").count() == 1
    assert User.objects.filter(email="hessa@alnoor-example.com").count() == 1


@pytest.mark.django_db
def test_an_unknown_token_is_refused_without_a_hint(packages_and_mailbox):
    response = Client().post(
        "/api/v1/auth/verify-email",
        data={"token": "nonsense"},
        content_type="application/json",
    )

    assert response.status_code == 404, response.content
    assert "not valid" in response.json()["message"]


@pytest.mark.django_db
def test_an_expired_token_says_so_and_provisions_nothing(packages_and_mailbox):
    register()
    token = token_for("hessa@alnoor-example.com")
    Registration.objects.update(expires_at=timezone.now())

    response = Client().post(
        "/api/v1/auth/verify-email",
        data={"token": token},
        content_type="application/json",
    )

    assert response.status_code == 404, response.content
    assert "expired" in response.json()["message"]
    assert not Tenant.objects.filter(name="Bank Al-Noor").exists()


@pytest.mark.django_db
def test_verifying_spends_every_other_pending_registration_for_that_address(
    packages_and_mailbox,
):
    """A second link, sent before the first was followed, must not still arrive
    at a flow that now has an account to collide with."""
    register()
    register()
    assert Registration.objects.count() == 2

    newest = Registration.objects.order_by("-created_at").first()
    registration.verify(token_for("hessa@alnoor-example.com"))

    others = Registration.objects.exclude(pk=newest.pk)
    assert all(row.spent for row in others)


@pytest.mark.django_db
def test_an_address_invited_after_registering_cannot_also_self_provision(
    packages_and_mailbox, tenant_a, operator_admin
):
    """The account that exists wins, and the registrant signs in."""
    from apps.common.errors import Conflict

    register(email="newcomer@alnoor.example")
    token = token_for("newcomer@alnoor.example")

    with system_context("test"):
        User.objects.create(
            email="newcomer@alnoor.example",
            name="Newcomer",
            role="client_viewer",
            scope="tenant",
            tenant=tenant_a,
            status="active",
        )

    with pytest.raises(Conflict) as refused:
        registration.verify(token)

    assert "already exists" in str(refused.value)


# -- A bad domain must not cost an account -----------------------------------


@pytest.mark.django_db
def test_an_unusable_domain_does_not_fail_the_provisioning(packages_and_mailbox):
    """The portal's first-run screen asks again, which is a better place to
    correct a typo than an error page after an email link."""
    register(primaryDomain="not a domain at all /// ")
    provisioned = registration.verify(token_for("hessa@alnoor-example.com"))

    assert provisioned.tenant is not None
    assert provisioned.user is not None
    # The tenant exists and the client can sign in; the asset does not.
    from apps.assets.models import Asset

    assert not Asset.unsafe.filter(tenant=provisioned.tenant).exists()


@pytest.mark.django_db
def test_registering_without_a_domain_is_allowed(packages_and_mailbox):
    register(primaryDomain="")
    provisioned = registration.verify(token_for("hessa@alnoor-example.com"))

    assert provisioned.asset is None
    assert provisioned.tenant is not None


# -- Colliding organisation names --------------------------------------------


@pytest.mark.django_db
def test_two_clients_with_the_same_organisation_name_both_get_a_tenant(
    packages_and_mailbox,
):
    """`create_tenant` refuses a duplicate short name, and in the operator flow
    that refusal is right — a human chose it. Here nobody chose it, so a
    collision is the platform's problem rather than the registrant's."""
    register(email="one@first.example")
    registration.verify(token_for("one@first.example"))

    register(email="two@second.example")
    registration.verify(token_for("two@second.example"))

    tenants = Tenant.objects.filter(name="Bank Al-Noor")
    assert tenants.count() == 2
    assert len({t.short_name for t in tenants}) == 2


# -- Resending ---------------------------------------------------------------


@pytest.mark.django_db
def test_resending_rotates_the_token_so_only_the_newest_link_works(
    packages_and_mailbox,
):
    """A client who receives two emails and clicks the older one would
    otherwise be told, correctly but uselessly, that it is invalid."""
    register()
    first = token_for("hessa@alnoor-example.com")
    second = token_for("hessa@alnoor-example.com")

    assert first != second
    registration.verify(second)

    # The superseded one is now a stranger.
    from apps.common.errors import NotFound

    with pytest.raises(NotFound):
        registration.verify(first)


@pytest.mark.django_db
def test_resending_is_capped(packages_and_mailbox):
    """Without this the endpoint is a way to have us mail somebody repeatedly."""
    register()

    issued = [token_for("hessa@alnoor-example.com") for _ in range(5)]

    # One send at registration, then MAX_SENDS - 1 more.
    assert sum(1 for t in issued if t) == registration.MAX_SENDS - 1
    assert issued[-1] == ""


@pytest.mark.django_db
def test_resending_for_an_unknown_address_answers_the_same(packages_and_mailbox):
    response = Client().post(
        "/api/v1/auth/resend-verification",
        data={"email": "nobody@nowhere.example"},
        content_type="application/json",
    )

    assert response.status_code == 200
    assert response.json() == {"ok": True}


@pytest.mark.django_db
def test_resending_after_verification_does_nothing(packages_and_mailbox):
    register()
    registration.verify(token_for("hessa@alnoor-example.com"))

    assert registration.resend("hessa@alnoor-example.com") == ""


# -- The email itself --------------------------------------------------------


@pytest.mark.django_db
def test_the_verification_email_carries_an_absolute_localised_link(
    packages_and_mailbox, settings
):
    """A path in an email resolves against the recipient's mail provider, and a
    locale-less path is redirected by the frontend proxy to one that may not
    exist."""
    settings.PUBLIC_APP_URL = "https://portal.example"
    from adapters.base import mail_transport, reset_adapter_cache

    reset_adapter_cache()
    transport = mail_transport()
    transport.outbox.clear()

    register(locale="ar")

    sent = transport.outbox.messages[-1]
    assert sent.mail.to == ("hessa@alnoor-example.com",)
    assert "https://portal.example/ar/verify-email?token=" in sent.mail.body
    assert sent.mail.language == "ar"


@pytest.mark.django_db
def test_a_mail_failure_does_not_lose_the_registration(packages_and_mailbox, settings):
    """The row exists and the resend endpoint exists; failing the request would
    leave the caller believing nothing happened while a row says otherwise."""
    settings.MAIL_TRANSPORT = "adapters.mail.mock.UnavailableMailTransport"
    from adapters.base import reset_adapter_cache

    reset_adapter_cache()

    response = register()

    assert response.status_code == 200
    assert Registration.objects.count() == 1

    reset_adapter_cache()


# -- Housekeeping ------------------------------------------------------------


@pytest.mark.django_db
def test_purging_removes_dead_registrations_and_keeps_verified_ones(
    packages_and_mailbox,
):
    """An unverified row holds a password hash and an address for an account
    that was never created — personal data with no purpose once the link is
    dead (NFR-PRV-01). A verified row is the provenance of a tenant that still
    exists."""
    from datetime import timedelta

    register(email="dead@nowhere.example")
    register(email="alive@somewhere.example")
    registration.verify(token_for("alive@somewhere.example"))

    Registration.objects.filter(email="dead@nowhere.example").update(
        expires_at=timezone.now() - timedelta(days=60)
    )

    deleted = registration.purge_expired()

    assert deleted == 1
    assert Registration.objects.filter(email="alive@somewhere.example").exists()
    assert not Registration.objects.filter(email="dead@nowhere.example").exists()
