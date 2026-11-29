"""Administering a tenant: the lifecycle table, and two things that were wrong.

The two:

* ``BrandAuthIn`` declared its dates as ``str``. Django coerces on the way
  into a ``DateField``, so the row saved — and then ``is_valid()`` compared
  a ``str`` to a ``date`` and raised, so the endpoint answered 500 having
  already written the record. The screen reported a failure for something
  that had happened.
* ``_LIFECYCLE_TRANSITIONS`` was reachable only by attempting a move and
  being refused, so the admin screen had no way to draw the legal ones
  without keeping its own copy of the table.
"""

from __future__ import annotations

import pytest

from apps.common.enums import TenantLifecycle
from apps.common.errors import Conflict
from apps.tenancy import services

# ── The lifecycle table, exposed ──────────────────────────────────────────


@pytest.mark.django_db
def test_permitted_lifecycles_are_the_table_not_a_guess(tenant_a):
    """Every state's options match what `set_lifecycle` will actually allow."""
    for state, expected in services._LIFECYCLE_TRANSITIONS.items():  # noqa: SLF001
        tenant_a.lifecycle = state
        assert services.permitted_lifecycles(tenant_a) == sorted(expected)


@pytest.mark.django_db
def test_a_closed_tenant_offers_nothing(tenant_a):
    """Closing is final, and the empty list is how the screen knows.

    A closed tenant may have been crypto-shredded, so reopening would mean
    a record with no readable history behind it. The honest path is a new
    tenant.
    """
    tenant_a.lifecycle = TenantLifecycle.CLOSED
    assert services.permitted_lifecycles(tenant_a) == []

    tenant_a.save(update_fields=["lifecycle"])
    with pytest.raises(Conflict):
        services.set_lifecycle(tenant_a, TenantLifecycle.ACTIVE)


@pytest.mark.django_db
def test_the_tenant_payload_carries_the_options(tenant_a, super_admin, client):
    """Over the wire, not through `tenant_summary`.

    django-ninja filters every response through its schema and drops keys
    the schema does not name, without saying so. A test that called
    `tenant_summary` directly passed while the field never reached the
    screen, which is exactly how this was missed the first time.
    """
    client.force_login(super_admin)
    response = client.get(f"/api/v1/tenants/{tenant_a.pk}")

    assert response.status_code == 200, response.content
    body = response.json()
    assert body["lifecycleOptions"] == services.permitted_lifecycles(tenant_a)
    assert body["lifecycle"] not in body["lifecycleOptions"], (
        "the state it is already in is not a move"
    )


# ── Brand authorisation ───────────────────────────────────────────────────


@pytest.mark.django_db
def test_recording_an_authorisation_answers_with_its_validity(
    tenant_a, super_admin, client
):
    client.force_login(super_admin)
    response = client.post(
        f"/api/v1/tenants/{tenant_a.pk}/brand-authorisation",
        data={
            "authorisingParty": "General Counsel",
            "documentName": "Mandate 2026-A",
            "effectiveFrom": "2026-01-01",
            "expiresAt": "2027-01-01",
        },
        content_type="application/json",
    )

    assert response.status_code == 200, response.content
    body = response.json()
    assert body["valid"] is True
    assert body["effectiveFrom"] == "2026-01-01"


@pytest.mark.django_db
def test_a_malformed_date_is_refused_and_writes_nothing(tenant_a, super_admin, client):
    """The regression. It used to save the row and then raise."""
    from apps.tenancy.models import BrandAuthorisation

    # The fixture already seeds one, so the check is that this attempt adds
    # nothing rather than that the table is empty.
    before = BrandAuthorisation.objects.filter(tenant=tenant_a).count()

    client.force_login(super_admin)
    response = client.post(
        f"/api/v1/tenants/{tenant_a.pk}/brand-authorisation",
        data={
            "authorisingParty": "General Counsel",
            "documentName": "Mandate",
            "effectiveFrom": "the first of never",
        },
        content_type="application/json",
    )

    assert response.status_code == 422
    assert BrandAuthorisation.objects.filter(tenant=tenant_a).count() == before
