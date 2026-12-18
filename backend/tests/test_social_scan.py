"""The social pass end to end, against a stubbed provider.

The adapter is tested in ``test_social_live.py``; this is about what the *scan*
does with what the adapter returns. The provider here is a plain stub rather
than the mock adapter, because these tests are about specific shapes — a profile
whose display name copies the brand, one whose name is nothing like it, one the
tenant has already told us is theirs — and the mock's deterministic randomness
cannot be asked for a particular shape.

Four properties are worth protecting, and each one is a way the channel could be
quietly wrong rather than loudly broken:

* An account the client told us is theirs is never raised against them
  (FR-SOC-05). The failure mode is a client opening the portal to find their own
  verified Instagram listed as an impersonation of itself.
* A name that is merely in the same market is not an impersonation. Apple's
  search for "STC Pay" returns WhatsApp; without the name floor the first social
  scan a client sees raises a case against WhatsApp.
* The same handle on two platforms is two cases. Merging them halves the number
  in the client's report.
* A source that could not be read makes the run ``partial``, never
  ``succeeded``. A clean green pass over platforms nobody looked at is the one
  result that is worse than an error.
"""

from __future__ import annotations

import pytest

from adapters.base import AdapterUnavailable
from adapters.social.base import ProfileBatch, ProfileRecord
from apps.common.context import system_context, tenant_context
from apps.common.enums import AssetType, HostingState
from apps.detection import social
from apps.detection.models import Candidate, Finding, ScanRun


class StubProvider:
    """A social provider that answers exactly what a test asks it to."""

    name = "stub-social"
    synthetic = False

    def __init__(
        self,
        *,
        search: list[ProfileRecord] | None = None,
        lookups: dict[tuple[str, str], ProfileRecord | None] | None = None,
        partial: bool = False,
        notes: dict[str, str] | None = None,
        covered: tuple[str, ...] = ("instagram",),
        unavailable: tuple[str, ...] = (),
    ) -> None:
        self.search_records = search or []
        self.lookups = lookups or {}
        self.partial = partial
        self.notes = notes or {}
        self.covered = covered
        self.unavailable = unavailable
        self.lookup_calls: list[tuple[str, str]] = []

    def health(self):  # pragma: no cover - not under test here
        raise NotImplementedError

    def search_profiles(self, term, *, platforms=(), limit=25):
        return ProfileBatch(
            records=tuple(self.search_records),
            partial=self.partial,
            notes=dict(self.notes),
            sources=("stub",),
        )

    def lookup_profile(self, platform, handle):
        self.lookup_calls.append((platform, handle))
        if platform in self.unavailable:
            raise AdapterUnavailable(self.name, f"{platform} is unavailable")
        return self.lookups.get((platform, handle))

    def capabilities(self):
        return {
            platform: {
                "search": True, "lookup": True, "sources": ["stub"],
                "missing": [], "covered": platform in self.covered,
            }
            for platform in (*self.covered, *self.unavailable)
        }


def profile(
    platform: str = "instagram",
    handle: str = "stcpay.ksa",
    display_name: str = "STC Pay KSA",
    **extra,
) -> ProfileRecord:
    return ProfileRecord(
        platform=platform,
        handle=handle,
        display_name=display_name,
        account_id=extra.pop("account_id", "900100"),
        profile_url=extra.pop("profile_url", f"https://www.instagram.com/{handle}/"),
        bio=extra.pop("bio", ""),
        followers=extra.pop("followers", 1200),
        discovered_via=extra.pop("discovered_via", "search"),
        source=extra.pop("source", "stub"),
        **extra,
    )


@pytest.fixture
def brand_asset(tenant_a):
    """A brand term for the tenant, which is what a social pass sweeps."""
    from apps.assets.services import create_asset

    with system_context("test setup"), tenant_context(str(tenant_a.pk)):
        return create_asset(
            tenant=tenant_a,
            asset_type=AssetType.BRAND_TERM,
            value="stcpay",
            label="STC Pay",
        )


@pytest.fixture(autouse=True)
def _no_capture(settings):
    """Capture is exercised in test_capture_live; here it would only be noise."""
    settings.CAPTURE_PROVIDER = "adapters.capture.mock.MockCaptureProvider"


def run(tenant, provider, **kwargs):
    from adapters.base import reset_adapter_cache

    reset_adapter_cache()
    with system_context("test"), tenant_context(str(tenant.pk)):
        import apps.detection.social as module

        original = module.social_provider
        module.social_provider = lambda: provider  # type: ignore[assignment]
        try:
            return module.run_social_scan(tenant, handle_cap=4, **kwargs)
        finally:
            module.social_provider = original  # type: ignore[assignment]


# ── The happy path ────────────────────────────────────────────────────────


@pytest.mark.django_db
def test_a_matching_profile_becomes_a_finding_with_its_platform(
    tenant_a, brand_asset, scoring_rules
):
    provider = StubProvider(search=[profile(followers=48_000)])
    summary = run(tenant_a, provider)

    with system_context("check"), tenant_context(str(tenant_a.pk)):
        finding = Finding.objects.for_tenant(str(tenant_a.pk)).get(platform="instagram")

    assert summary.raised == 1
    assert finding.identifier == "stcpay.ksa"
    assert finding.account_id == "900100"
    assert finding.platform == "instagram"
    assert finding.hosting_state == HostingState.NOT_APPLICABLE, (
        "a profile has no hosting state; `unregistered` would read as "
        "a claim that the account does not exist"
    )
    assert finding.enrichment["profile"]["followers"] == 48_000
    assert finding.case is not None
    assert finding.case.platform == "instagram"


@pytest.mark.django_db
def test_the_profile_metadata_is_stored_as_evidence(tenant_a, brand_asset, scoring_rules):
    """FR-SOC-06. A screenshot taken next week will not show this week's
    follower count, and the follower count is what a takedown request cites."""
    from apps.common.enums import EvidenceKind
    from apps.evidence.models import EvidenceObject

    run(tenant_a, StubProvider(search=[profile()]))

    with system_context("check"), tenant_context(str(tenant_a.pk)):
        kinds = set(
            EvidenceObject.objects.for_tenant(str(tenant_a.pk)).values_list(
                "kind", flat=True
            )
        )

    assert EvidenceKind.PROFILE_METADATA in kinds


# ── FR-SOC-05: the client's own accounts ──────────────────────────────────


@pytest.mark.django_db
def test_an_account_the_client_declared_is_never_raised_against_them(
    tenant_a, brand_asset, scoring_rules
):
    """The failure this prevents is a client opening the portal to find their
    own account listed as an impersonation of itself."""
    from apps.assets.services import create_asset

    with system_context("test setup"), tenant_context(str(tenant_a.pk)):
        create_asset(
            tenant=tenant_a,
            asset_type=AssetType.SOCIAL_HANDLE,
            value="@stcpay.ksa",
            label="Our Instagram",
        )

    summary = run(tenant_a, StubProvider(search=[profile()]))

    assert summary.raised == 0
    # Two, not one: declaring the handle makes it a sweep target as well as an
    # own account, so the pass searches for impersonations of it and rejects
    # the account itself once per asset. Both rejections are correct.
    assert summary.rejected.get(social.REJECT_IS_ASSET) == 2


@pytest.mark.django_db
def test_an_executives_own_handle_is_allowlisted_on_their_own_platform(
    tenant_a, brand_asset, scoring_rules
):
    """``Executive.official_handles`` existed and nothing read it.

    Until now an executive's real LinkedIn would have been raised as an
    impersonation of themselves.
    """
    from apps.assets.models import Executive

    with system_context("test setup"), tenant_context(str(tenant_a.pk)):
        Executive.objects.create(
            tenant=tenant_a,
            name="Sara Al-Otaibi",
            role_title="Chief Executive",
            official_handles={"linkedin": "@sara-alotaibi"},
        )

    provider = StubProvider(
        search=[
            profile(
                platform="linkedin",
                handle="sara-alotaibi",
                display_name="stcpay",
                profile_url="https://www.linkedin.com/company/sara-alotaibi",
            )
        ],
        covered=("linkedin",),
    )
    summary = run(tenant_a, provider)

    assert summary.rejected.get(social.REJECT_IS_ASSET) == 1


@pytest.mark.django_db
def test_the_same_handle_on_another_platform_is_not_allowlisted(
    tenant_a, brand_asset, scoring_rules
):
    """An executive's LinkedIn being genuine says nothing about an Instagram
    account using the same name — which is very often the impersonator."""
    from apps.assets.models import Executive

    with system_context("test setup"), tenant_context(str(tenant_a.pk)):
        Executive.objects.create(
            tenant=tenant_a,
            name="Sara Al-Otaibi",
            role_title="Chief Executive",
            official_handles={"linkedin": "@stcpay"},
        )

    summary = run(tenant_a, StubProvider(search=[profile(handle="stcpay")]))
    assert summary.raised == 1


# ── The name floor ────────────────────────────────────────────────────────


@pytest.mark.django_db
def test_an_unrelated_name_is_rejected_before_anything_expensive(
    tenant_a, brand_asset, scoring_rules
):
    """Apple's search for "STC Pay" returns WhatsApp, Snapchat and TikTok.

    Without this the first social scan a client ever sees raises a case against
    WhatsApp, and nothing else about the product matters after that.
    """
    provider = StubProvider(
        search=[profile(handle="net.whatsapp.whatsapp", display_name="WhatsApp")]
    )
    summary = run(tenant_a, provider)

    assert summary.raised == 0
    assert summary.rejected.get(social.REJECT_NAME_TOO_DIFFERENT) == 1


@pytest.mark.django_db
def test_a_name_with_words_added_still_counts_as_the_brand(
    tenant_a, brand_asset, scoring_rules
):
    """"STC Pay | Customer Care" scores poorly on edit distance *because* the
    impersonator added words, which is the opposite of reassuring."""
    provider = StubProvider(
        search=[profile(handle="care.team.0192", display_name="STC Pay | Customer Care")]
    )
    summary = run(tenant_a, provider)
    assert summary.raised == 1


# ── Identity, per platform (FR-CASE-01) ───────────────────────────────────


@pytest.mark.django_db
def test_the_same_handle_on_two_platforms_is_two_cases(
    tenant_a, brand_asset, scoring_rules
):
    """Merging them would halve the number a client reads in their report."""
    provider = StubProvider(
        search=[
            profile(platform="instagram", handle="stcpay.ksa"),
            profile(
                platform="tiktok",
                handle="stcpay.ksa",
                profile_url="https://www.tiktok.com/@stcpay.ksa",
            ),
        ],
        covered=("instagram", "tiktok"),
    )
    summary = run(tenant_a, provider)

    with system_context("check"), tenant_context(str(tenant_a.pk)):
        findings = list(
            Finding.objects.for_tenant(str(tenant_a.pk)).exclude(platform="")
        )
        identities = {f.identity_key for f in findings}
        cases = {f.case_id for f in findings}

    assert summary.raised == 2
    assert identities == {
        "social_handle:instagram:stcpay.ksa",
        "social_handle:tiktok:stcpay.ksa",
    }
    assert len(cases) == 2


@pytest.mark.django_db
def test_seeing_the_same_account_twice_updates_rather_than_duplicates(
    tenant_a, brand_asset, scoring_rules
):
    provider = StubProvider(search=[profile()])
    first = run(tenant_a, provider)
    second = run(tenant_a, provider)

    with system_context("check"), tenant_context(str(tenant_a.pk)):
        cases = {
            f.case_id
            for f in Finding.objects.for_tenant(str(tenant_a.pk)).exclude(platform="")
        }

    assert first.raised == 1
    assert second.raised == 0 and second.updated == 1
    assert len(cases) == 1, "one account, one case"


# ── Partial is not success ────────────────────────────────────────────────


@pytest.mark.django_db
def test_an_unreadable_source_makes_the_run_partial_not_succeeded(
    tenant_a, brand_asset, scoring_rules
):
    """A clean green pass over platforms nobody looked at is the one result
    that is worse than an error."""
    provider = StubProvider(
        search=[profile()],
        partial=True,
        notes={"youtube": "quota spent"},
    )
    summary = run(tenant_a, provider)

    assert summary.run.status == ScanRun.Status.PARTIAL
    assert summary.partial is True
    assert summary.notes["youtube"] == "quota spent"


@pytest.mark.django_db
def test_an_unavailable_platform_stops_being_asked_rather_than_refusing_per_handle(
    tenant_a, brand_asset, scoring_rules
):
    """Otherwise the whole handle budget is spent raising the same refusal."""
    provider = StubProvider(
        search=[], covered=(), unavailable=("telegram",)
    )
    summary = run(tenant_a, provider, platforms=("telegram",))

    assert len(provider.lookup_calls) == 1, "asked once, then gave up on the platform"
    assert summary.partial is True
    assert "telegram" in summary.notes


@pytest.mark.django_db
def test_a_handle_that_does_not_exist_is_counted_not_ignored(
    tenant_a, brand_asset, scoring_rules
):
    """The rejection counts are the half that explains what the pass did."""
    provider = StubProvider(search=[], covered=("telegram",), lookups={})
    summary = run(tenant_a, provider, platforms=("telegram",))

    assert summary.raised == 0
    assert summary.rejected.get(social.REJECT_NO_SUCH_ACCOUNT, 0) >= 1
    assert summary.candidates >= 1


# ── Scope and refusals ────────────────────────────────────────────────────


@pytest.mark.django_db
def test_a_suspended_tenant_is_not_scanned(tenant_a, brand_asset):
    """FR-TEN-05, checked in the pass rather than only in the scheduler, so a
    manual trigger cannot route around it."""
    from apps.common.errors import Conflict

    with system_context("test setup"):
        tenant_a.lifecycle = "suspended"
        tenant_a.save(update_fields=["lifecycle"])

    with pytest.raises(Conflict):
        run(tenant_a, StubProvider(search=[profile()]))


@pytest.mark.django_db
def test_a_tenant_with_no_handle_like_asset_sweeps_nothing(tenant_a, scoring_rules):
    """And records a run that says so, rather than a success over no assets."""
    summary = run(tenant_a, StubProvider(search=[profile()]))

    assert summary.run.assets_checked == 0
    assert summary.candidates == 0


@pytest.mark.django_db
def test_a_suppressed_identity_stays_silent(tenant_a, brand_asset, scoring_rules):
    from apps.assets.services import suppress

    with system_context("test setup"), tenant_context(str(tenant_a.pk)):
        suppress(
            tenant=tenant_a,
            identity_key="social_handle:instagram:stcpay.ksa",
            value="stcpay.ksa",
            reason="Reviewed and accepted",
            days=30,
        )

    summary = run(tenant_a, StubProvider(search=[profile()]))
    assert summary.rejected.get(social.REJECT_SUPPRESSED) == 1


# ── The funnel is recorded ────────────────────────────────────────────────


@pytest.mark.django_db
def test_every_candidate_is_persisted_including_the_rejections(
    tenant_a, brand_asset, scoring_rules
):
    """An operator asking "why did this find nothing" needs the reasons, and a
    rejection that was only ever a counter cannot be read back."""
    provider = StubProvider(
        search=[
            profile(),
            profile(handle="net.whatsapp.whatsapp", display_name="WhatsApp"),
        ]
    )
    run(tenant_a, provider)

    with system_context("check"), tenant_context(str(tenant_a.pk)):
        reasons = dict(
            Candidate.objects.for_tenant(str(tenant_a.pk))
            .exclude(rejected_reason="")
            .values_list("normalised_value", "rejected_reason")
        )

    assert reasons["net.whatsapp.whatsapp"] == social.REJECT_NAME_TOO_DIFFERENT


@pytest.mark.django_db
def test_the_run_records_which_adapter_produced_it(tenant_a, brand_asset, scoring_rules):
    """So a stub- or mock-built result can never be mistaken for a live one."""
    summary = run(tenant_a, StubProvider(search=[profile()]))
    assert summary.run.provider == "stub-social"
    assert summary.run.source == "social"
