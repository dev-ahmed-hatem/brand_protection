"""What a client may do for themselves, and where that stops.

Three new portal endpoints come with the self-service tier: a client registers
a domain to be monitored, stops monitoring one, and lodges the authority that
unblocks takedown submission. Each is a second endpoint for an act the console
already has, which is the pattern ``Wiring_Status.md`` already records for
``classify``: the operator's version requires a capability no tenant role
holds, so the control the portal needs would otherwise be refused on every
press.

What makes the narrow versions safe is not the capability. It is that
``portal_scope`` takes the tenant from the session and would ignore one in the
payload — so the tests that matter are the ones proving a client cannot reach
another client's inventory, cannot exceed their own package, and cannot grant
themselves anything the operator's version would have withheld.
"""

from __future__ import annotations

import pytest
from django.test import Client

from apps.assets.models import Asset
from apps.common.context import system_context, tenant_context


def signed_in_as(user) -> Client:
    from tests.test_api_contract import enrol, signed_in

    enrol(user)
    return signed_in(user)


@pytest.fixture
def unauthorised_tenant(db, packages):
    """A tenant with no brand authorisation on record.

    The shared `tenant_a` fixture records one, which is right for every test
    about a working client. The self-service flow starts from the other state —
    a tenant that exists and may not yet file anything — and that is the state
    these tests are about.
    """
    from apps.tenancy.services import create_tenant, set_lifecycle

    with system_context("test fixture"):
        tenant = create_tenant(
            name="Delta Holdings",
            name_ar="دلتا القابضة",
            short_name="Delta",
            sector="Testing",
            sector_ar="اختبار",
            package_tier="pro",
        )
        set_lifecycle(tenant, "active")
    return tenant


@pytest.fixture
def unauthorised_admin(db, unauthorised_tenant):
    from apps.accounts.models import User, UserStatus
    from apps.comms.services import ensure_preferences

    with system_context("test fixture"):
        user = User.objects.create_user(
            email="admin@delta.example",
            password="TestPassword!2026",
            name="Delta Admin",
            name_ar="مدير دلتا",
            role="client_admin",
            scope="tenant",
            tenant=unauthorised_tenant,
            status=UserStatus.ACTIVE,
        )
        ensure_preferences(user)
    return user


def add_asset(client: Client, **body):
    payload = {"value": "alnoor-example.com", "assetType": "domain"}
    payload.update(body)
    return client.post(
        "/api/v1/portal/assets", data=payload, content_type="application/json"
    )


# -- Registering an asset ----------------------------------------------------


@pytest.mark.django_db
def test_a_client_admin_can_register_a_domain_to_be_monitored(client_admin_a, tenant_a):
    """FR-TEN-07. Without this a self-registered client would have signed up to
    monitor a domain and then been unable to say which one."""
    response = add_asset(signed_in_as(client_admin_a))

    assert response.status_code == 200, response.content
    body = response.json()
    assert body["normalisedValue"] == "alnoor-example.com"
    assert body["isActive"] is True

    asset = Asset.unsafe.get(pk=body["id"])
    assert asset.tenant_id == tenant_a.pk


@pytest.mark.django_db
def test_the_tenant_comes_from_the_session_not_the_payload(
    client_admin_a, tenant_a, tenant_b
):
    """A tenant named in the body is not a tenant this endpoint will use.

    `portal_scope` reads it from the session; the schema has no field for one,
    and an extra key in the JSON is ignored rather than honoured.
    """
    response = add_asset(
        signed_in_as(client_admin_a),
        tenantId=str(tenant_b.pk),
        tenant=str(tenant_b.pk),
    )

    assert response.status_code == 200, response.content
    asset = Asset.unsafe.get(pk=response.json()["id"])
    assert asset.tenant_id == tenant_a.pk
    assert not Asset.unsafe.filter(tenant=tenant_b).exists()


@pytest.mark.django_db
def test_a_client_viewer_may_read_the_inventory_and_not_change_it(client_viewer_a):
    """Matching how this matrix treats `remediation.confirm` and
    `asset.classify_own`: reading an inventory and changing it are different
    rights."""
    client = signed_in_as(client_viewer_a)

    assert client.get("/api/v1/portal/assets").status_code == 200
    assert add_asset(client).status_code == 403


@pytest.mark.django_db
def test_an_operator_cannot_use_the_portal_endpoint(analyst):
    """An operator has no single tenant to be scoped to, and widening silently
    would mean portal screens with every client's data mixed together."""
    response = add_asset(signed_in_as(analyst))

    assert response.status_code == 403, response.content


@pytest.mark.django_db
def test_the_package_limit_is_enforced_for_a_client_as_for_an_operator(
    basic_tenant, packages
):
    """FR-QTA-04 at the point of use. The client gets their package's limits,
    not an exemption from them."""
    from apps.accounts.models import User, UserStatus
    from apps.comms.services import ensure_preferences

    with system_context("test fixture"):
        owner = User.objects.create_user(
            email="small@basic.example",
            password="TestPassword!2026",
            name="Small Client",
            name_ar="عميل",
            role="client_admin",
            scope="tenant",
            tenant=basic_tenant,
            status=UserStatus.ACTIVE,
        )
        ensure_preferences(owner)

    client = signed_in_as(owner)

    # Basic allows five domains.
    for n in range(5):
        assert add_asset(client, value=f"client-{n}.example").status_code == 200

    refused = add_asset(client, value="one-too-many.example")
    assert refused.status_code == 409, refused.content
    assert "limit" in refused.json()["message"].lower()


@pytest.mark.django_db
def test_a_value_that_is_not_a_domain_is_refused(client_admin_a):
    """`normalise` folds a value; it does not judge it.

    That was adequate while an operator typed it from a form they had read. A
    client types their own, and "my company website" normalises to exactly
    that — which would then become three thousand RDAP lookups per scan against
    a registry, forever, for nothing.
    """
    response = add_asset(signed_in_as(client_admin_a), value="my company website")

    assert response.status_code == 422, response.content
    assert response.json()["field"] == "value"
    assert "not a domain name" in response.json()["message"]


@pytest.mark.django_db
def test_a_url_is_folded_to_its_host_rather_than_refused(client_admin_a):
    """A client pasting the address bar is the expected case, not an error."""
    response = add_asset(
        signed_in_as(client_admin_a), value="https://www.Alnoor-Example.com/login?x=1"
    )

    assert response.status_code == 200, response.content
    assert response.json()["normalisedValue"] == "alnoor-example.com"


@pytest.mark.django_db
def test_a_brand_term_is_free_text(client_admin_a):
    """"Bank Al-Noor" is a legitimate brand term and not a domain."""
    response = add_asset(
        signed_in_as(client_admin_a), value="Bank Al-Noor", assetType="brand_term"
    )

    assert response.status_code == 200, response.content


@pytest.mark.django_db
def test_registering_the_same_domain_twice_is_refused(client_admin_a):
    client = signed_in_as(client_admin_a)

    assert add_asset(client).status_code == 200
    again = add_asset(client)

    assert again.status_code == 409, again.content
    assert "already monitored" in again.json()["message"]


# -- Removing one ------------------------------------------------------------


@pytest.mark.django_db
def test_removing_an_asset_deactivates_it_and_keeps_its_history(
    client_admin_a, tenant_a
):
    """A client who stops watching a domain has not asked for last month's
    phishing case to stop having happened."""
    client = signed_in_as(client_admin_a)
    asset_id = add_asset(client).json()["id"]

    response = client.delete(f"/api/v1/portal/assets/{asset_id}")

    assert response.status_code == 200, response.content
    assert response.json()["isActive"] is False

    asset = Asset.unsafe.get(pk=asset_id)
    assert asset.is_active is False  # still there


@pytest.mark.django_db
def test_another_clients_asset_cannot_be_removed(client_admin_b, tenant_a, asset_a):
    """A refusal would confirm the asset exists."""
    response = signed_in_as(client_admin_b).delete(
        f"/api/v1/portal/assets/{asset_a.pk}"
    )

    assert response.status_code == 404, response.content

    with tenant_context(str(tenant_a.pk)):
        asset_a.refresh_from_db()
    assert asset_a.is_active is True


# -- Brand authorisation (FR-TEN-06) -----------------------------------------


def lodge(client: Client, **body):
    payload = {
        "authorisingParty": "Bank Al-Noor Legal Department",
        "documentName": "brand-authorisation-2027.pdf",
        "documentSha256": "a" * 64,
        "effectiveFrom": "2026-12-01",
        "expiresAt": "2027-12-01",
    }
    payload.update(body)
    return client.post(
        "/api/v1/portal/brand-authorisation",
        data=payload,
        content_type="application/json",
    )


@pytest.mark.django_db
def test_a_tenant_with_no_authorisation_says_so_rather_than_erroring(
    unauthorised_admin
):
    """The portal's first-run checklist reads this. It is the order things
    happen in, not a fault."""
    response = signed_in_as(unauthorised_admin).get(
        "/api/v1/portal/brand-authorisation"
    )

    assert response.status_code == 200, response.content
    assert response.json() == {"recorded": False, "maySubmitTakedowns": False}


@pytest.mark.django_db
def test_lodging_authority_unblocks_submission(unauthorised_admin, unauthorised_tenant):
    client = signed_in_as(unauthorised_admin)

    assert client.get("/api/v1/portal/brand-authorisation").json()[
        "maySubmitTakedowns"
    ] is False

    response = lodge(client)
    assert response.status_code == 200, response.content
    assert response.json()["valid"] is True

    after = client.get("/api/v1/portal/brand-authorisation").json()
    assert after["recorded"] is True
    assert after["maySubmitTakedowns"] is True
    assert after["documentSha256"] == "a" * 64

    from apps.tenancy.services import assert_may_submit_takedowns, get_tenant

    tenant_id = str(unauthorised_tenant.pk)
    with system_context("test"), tenant_context(tenant_id):
        assert_may_submit_takedowns(get_tenant(tenant_id))


@pytest.mark.django_db
def test_an_expired_authorisation_does_not_unblock_submission(unauthorised_admin):
    """The question asked at submission is "was this authorised *on this
    date*", which a boolean cannot answer after it expires."""
    client = signed_in_as(unauthorised_admin)

    lodge(client, effectiveFrom="2024-01-01", expiresAt="2025-01-01")

    body = client.get("/api/v1/portal/brand-authorisation").json()
    assert body["recorded"] is True
    assert body["maySubmitTakedowns"] is False
    assert body["valid"] is False


@pytest.mark.django_db
def test_a_client_viewer_cannot_lodge_authority(client_viewer_a):
    assert lodge(signed_in_as(client_viewer_a)).status_code == 403


@pytest.mark.django_db
def test_a_malformed_date_is_refused_before_anything_is_written(unauthorised_admin):
    """Typed as dates rather than strings: as `str` they reach a DateField
    unparsed, the row saves, and `is_valid()` then compares a string to a date
    and raises after the write has already happened."""
    from apps.tenancy.models import BrandAuthorisation

    response = lodge(signed_in_as(unauthorised_admin), effectiveFrom="the first of never")

    assert response.status_code == 422, response.content
    assert not BrandAuthorisation.objects.exists()


@pytest.mark.django_db
def test_another_clients_authorisation_is_not_visible(
    unauthorised_admin, client_admin_a, tenant_a
):
    """`tenant_a` has one on record; Delta does not, and must not see it."""
    response = signed_in_as(unauthorised_admin).get(
        "/api/v1/portal/brand-authorisation"
    )

    assert response.status_code == 200
    assert response.json()["recorded"] is False


@pytest.mark.django_db
def test_lodging_is_audited_against_the_person_who_did_it(unauthorised_admin):
    """Both onboarding paths record the same thing: that a document exists, with
    its hash, by a named person, at a recorded time."""
    from apps.audit.models import AuditEvent

    lodge(signed_in_as(unauthorised_admin))

    recorded = AuditEvent.objects.filter(action="brand_authorisation.recorded")
    assert recorded.count() == 1
    assert recorded.first().actor_id == str(unauthorised_admin.pk)
