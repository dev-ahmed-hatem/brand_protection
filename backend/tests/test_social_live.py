"""The live social adapter: six sources, each with a different way of failing.

Nothing here touches the network. HTTP goes through an ``httpx.MockTransport``
that records every request, following ``test_feeds_live.py`` — and recording the
requests is again the point rather than a convenience, because most of what this
adapter does is *not* make a call: an unconfigured source must refuse before it
asks, and a cached search must not ask twice.

The behaviour these tests exist to pin down is the distinction the whole channel
rests on. A platform that *cannot* be read and a platform that was read and had
nothing are different facts, and only the second is a finding. Collapsing them
marks a real impersonator as clear, and nobody looks again at a name that came
back clear.
"""

from __future__ import annotations

import httpx
import pytest
from django.core.cache import cache

from adapters.base import AdapterUnavailable
from adapters.social.base import SocialProvider
from adapters.social.live import LiveSocialProvider, _platform_of

YT_SEARCH = {
    "items": [
        {"id": {"channelId": "UCfake001"}, "snippet": {"title": "STC Pay Official"}},
        {"id": {"channelId": "UCfake002"}, "snippet": {"title": "STC Pay Support"}},
    ]
}

YT_CHANNELS = {
    "items": [
        {
            "id": "UCfake001",
            "snippet": {
                "title": "STC Pay Official",
                "customUrl": "@stcpayofficial",
                "description": "Official account of STC Pay. DM for support.",
                "publishedAt": "2026-09-01T10:00:00Z",
                "thumbnails": {"high": {"url": "https://example.invalid/a.png"}},
                "country": "SA",
            },
            "statistics": {"subscriberCount": "48213", "videoCount": "17"},
        }
    ]
}

APPSTORE = {
    "results": [
        {
            "trackId": 1234567890,
            "trackName": "STC Pay Wallet",
            "bundleId": "com.fake.stcpay",
            "trackViewUrl": "https://apps.apple.com/sa/app/stc-pay-wallet/id1234567890",
            "artworkUrl512": "https://example.invalid/icon.png",
            "description": "Send money instantly.",
            "userRatingCount": 412,
            "releaseDate": "2026-03-02T00:00:00Z",
            "sellerName": "Fake Payments LLC",
            "version": "1.4.0",
        }
    ]
}

BRAVE = {
    "web": {
        "results": [
            {
                "url": "https://www.instagram.com/stcpay.ksa/",
                "title": "STC Pay KSA (@stcpay.ksa)",
                "description": "Official account. DM for support.",
            },
            {
                "url": "https://www.instagram.com/p/ABC123/",
                "title": "A post, not an account",
                "description": "",
            },
            {
                "url": "https://www.tiktok.com/@stcpay.care",
                "title": "STC Pay Care",
                "description": "",
            },
        ]
    }
}


@pytest.fixture(autouse=True)
def _clean_cache():
    """The adapter's caches are process-wide, so they leak between tests."""
    cache.clear()
    yield
    cache.clear()


@pytest.fixture(autouse=True)
def _generous_budget(settings):
    settings.SOCIAL_BUDGET_PER_MINUTE = 100


def build(table: dict[str, httpx.Response] | None = None, default_status: int = 404):
    """A provider whose HTTP goes to a recording stub."""
    asked: list[str] = []
    responses = table or {}

    def handle(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        asked.append(url)
        for prefix, response in responses.items():
            if url.startswith(prefix):
                return response
        return httpx.Response(default_status, json={"error": {"message": "not found"}})

    provider = LiveSocialProvider()
    provider._client = httpx.Client(transport=httpx.MockTransport(handle))
    provider._sources = None  # rebuilt against the stubbed client
    return provider, asked


# ── The contract ──────────────────────────────────────────────────────────


def test_live_provider_satisfies_the_social_protocol():
    provider, _ = build()
    assert isinstance(provider, SocialProvider)
    assert provider.synthetic is False, "a live answer must never carry the mock's flag"


# ── Unconfigured is not empty (FR-API-07) ─────────────────────────────────


def test_an_unconfigured_source_is_skipped_with_a_reason_not_silence(settings):
    """The FEED-01 rule, on the social path.

    An empty result for a source nobody asked is indistinguishable from asking
    and finding nothing, and only the second is a finding.
    """
    settings.YOUTUBE_API_KEY = ""
    settings.WEB_SEARCH_API_KEY = ""
    provider, asked = build()

    batch = provider.search_profiles("STC Pay", platforms=("youtube",), limit=5)

    assert batch.records == ()
    assert batch.partial is True, "a source that could not be read makes the batch partial"
    assert "YOUTUBE_API_KEY" in batch.notes["youtube"]
    assert asked == [], "an unconfigured source must refuse before it asks"


def test_an_unconfigured_source_names_the_variable_to_set(settings):
    settings.WEB_SEARCH_API_KEY = ""
    provider, _ = build()
    batch = provider.search_profiles("STC Pay", platforms=("facebook",), limit=5)
    assert "WEB_SEARCH_API_KEY" in batch.notes["web_search"]


def test_one_source_failing_does_not_stop_the_others(settings):
    """A YouTube quota exhausted at eleven must not stop the App Store.

    This is the half of FR-API-07 that is about continuing, rather than about
    reporting: the pass carries on with whatever did answer, and says which.
    """
    settings.YOUTUBE_API_KEY = ""
    provider, _ = build({"https://itunes.apple.com/search": httpx.Response(200, json=APPSTORE)})

    batch = provider.search_profiles("STC Pay", platforms=("youtube", "app_store"), limit=5)

    assert [r.platform for r in batch.records] == ["app_store"]
    assert batch.partial is True
    assert batch.sources == ("app_store",)
    assert "YOUTUBE_API_KEY" in batch.notes["youtube"]


# ── The App Store: the one source needing no credential ───────────────────


def test_the_app_store_needs_no_credential_at_all():
    provider, asked = build(
        {"https://itunes.apple.com/search": httpx.Response(200, json=APPSTORE)}
    )
    batch = provider.search_profiles("STC Pay", platforms=("app_store",), limit=5)

    assert len(batch.records) == 1
    record = batch.records[0]
    assert record.platform == "app_store"
    assert record.handle == "com.fake.stcpay"
    assert record.account_id == "1234567890"
    assert record.display_name == "STC Pay Wallet"
    assert record.followers == 412
    assert record.raw["seller"] == "Fake Payments LLC"
    assert record.created_at is not None
    assert any("itunes.apple.com" in url for url in asked)


def test_the_app_store_storefront_is_configurable(settings):
    """A Saudi tenant cares about the Saudi storefront, not the American one."""
    settings.APPSTORE_COUNTRY = "sa"
    provider, asked = build(
        {"https://itunes.apple.com/search": httpx.Response(200, json=APPSTORE)}
    )
    provider.search_profiles("STC Pay", platforms=("app_store",), limit=5)
    assert "country=sa" in asked[0]


def test_an_app_store_403_defers_rather_than_reporting_nothing():
    provider, _ = build({"https://itunes.apple.com/search": httpx.Response(403)})
    batch = provider.search_profiles("STC Pay", platforms=("app_store",), limit=5)
    assert batch.records == ()
    assert batch.partial is True
    assert "rate limiting" in batch.notes["app_store"].lower()


# ── YouTube: the quota is the binding constraint ──────────────────────────


def test_youtube_reads_statistics_as_well_as_titles(settings):
    """Two calls, not one.

    ``search.list`` returns ids and titles; the follower count, the creation
    date and the description — which are what FR-SOC-06 requires as evidence and
    FR-SOC-07 scores — only come from ``channels.list``.
    """
    settings.YOUTUBE_API_KEY = "test-key"
    provider, asked = build(
        {
            "https://www.googleapis.com/youtube/v3/search": httpx.Response(200, json=YT_SEARCH),
            "https://www.googleapis.com/youtube/v3/channels": httpx.Response(
                200, json=YT_CHANNELS
            ),
        }
    )

    batch = provider.search_profiles("STC Pay", platforms=("youtube",), limit=5)

    assert len(batch.records) == 1
    record = batch.records[0]
    assert record.handle == "stcpayofficial"
    assert record.account_id == "UCfake001"
    assert record.followers == 48213
    assert record.posts == 17
    assert record.created_at is not None
    assert len([u for u in asked if "/search" in u]) == 1
    assert len([u for u in asked if "/channels" in u]) == 1


def test_a_youtube_search_is_cached_so_the_daily_quota_survives(settings):
    """``search.list`` costs 100 of 10,000 units a day — a hundred searches.

    A second scan of the same brand that re-spent the quota would exhaust it by
    mid-morning, so the cache here is a correctness property rather than a
    performance one.
    """
    settings.YOUTUBE_API_KEY = "test-key"
    provider, asked = build(
        {
            "https://www.googleapis.com/youtube/v3/search": httpx.Response(200, json=YT_SEARCH),
            "https://www.googleapis.com/youtube/v3/channels": httpx.Response(
                200, json=YT_CHANNELS
            ),
        }
    )

    first = provider.search_profiles("STC Pay", platforms=("youtube",), limit=5)
    calls_after_first = len(asked)
    second = provider.search_profiles("STC Pay", platforms=("youtube",), limit=5)

    assert [r.handle for r in first.records] == [r.handle for r in second.records]
    assert len(asked) == calls_after_first, "the second search must not ask again"


def test_a_youtube_403_is_the_quota_and_says_so(settings):
    settings.YOUTUBE_API_KEY = "test-key"
    provider, _ = build(
        {"https://www.googleapis.com/youtube/v3/search": httpx.Response(403)}
    )
    batch = provider.search_profiles("STC Pay", platforms=("youtube",), limit=5)
    assert batch.partial is True
    assert "quota" in batch.notes["youtube"].lower()


# ── Scoped web search: the only route to four platforms ───────────────────


def test_web_search_turns_result_urls_back_into_platforms_and_handles(settings):
    settings.WEB_SEARCH_API_KEY = "test-key"
    settings.WEB_SEARCH_PROVIDER = "brave"
    provider, asked = build(
        {"https://api.search.brave.com": httpx.Response(200, json=BRAVE)}
    )

    batch = provider.search_profiles("STC Pay", platforms=("instagram",), limit=5)

    assert [(r.platform, r.handle) for r in batch.records] == [
        ("instagram", "stcpay.ksa")
    ]
    assert batch.records[0].discovered_via == "websearch"
    from urllib.parse import unquote_plus

    assert 'site:instagram.com' in unquote_plus(asked[0])
    # Quoted, so the engine matches the phrase rather than the words.
    assert '"STC Pay"' in unquote_plus(asked[0])


def test_web_search_discards_results_from_another_platform(settings):
    """A provider may honour ``site:`` loosely. A result from the wrong platform
    is not a near miss — it is a different platform's account, and attributing
    it to the one we asked about would put a TikTok handle on an Instagram
    finding."""
    settings.WEB_SEARCH_API_KEY = "test-key"
    provider, _ = build({"https://api.search.brave.com": httpx.Response(200, json=BRAVE)})
    batch = provider.search_profiles("STC Pay", platforms=("instagram",), limit=5)
    assert all(r.platform == "instagram" for r in batch.records)


def test_web_search_ignores_a_post_url(settings):
    """``instagram.com/p/ABC123`` is a post, not an account."""
    settings.WEB_SEARCH_API_KEY = "test-key"
    provider, _ = build({"https://api.search.brave.com": httpx.Response(200, json=BRAVE)})
    batch = provider.search_profiles("STC Pay", platforms=("instagram",), limit=5)
    assert all(r.handle not in {"p", "abc123"} for r in batch.records)


def test_an_unknown_web_search_provider_is_refused_by_name(settings):
    settings.WEB_SEARCH_API_KEY = "test-key"
    settings.WEB_SEARCH_PROVIDER = "altavista"
    provider, _ = build()
    batch = provider.search_profiles("STC Pay", platforms=("instagram",), limit=5)
    assert "altavista" in batch.notes["web_search"]


def test_google_programmable_search_needs_an_engine_id_as_well_as_a_key(settings):
    settings.WEB_SEARCH_API_KEY = "test-key"
    settings.WEB_SEARCH_PROVIDER = "google"
    settings.GOOGLE_PSE_CX = ""
    provider, _ = build()
    batch = provider.search_profiles("STC Pay", platforms=("instagram",), limit=5)
    assert "GOOGLE_PSE_CX" in batch.notes["web_search"]


def test_a_rejected_web_search_credential_says_which_variable(settings):
    settings.WEB_SEARCH_API_KEY = "wrong"
    provider, _ = build({"https://api.search.brave.com": httpx.Response(401)})
    batch = provider.search_profiles("STC Pay", platforms=("instagram",), limit=5)
    assert "WEB_SEARCH_API_KEY" in batch.notes["web_search"]


# ── Lookup, and the login wall ────────────────────────────────────────────


def test_a_probe_refuses_the_login_walled_platforms_rather_than_guessing(settings):
    """The single most important refusal in this module.

    Instagram and Facebook answer 200 for a handle that exists and 200 for one
    that does not, so a public retrieval cannot tell them apart. Returning
    "no such account" would mark a real impersonator as clear.
    """
    settings.META_APP_TOKEN = ""
    settings.IG_BUSINESS_ACCOUNT_ID = ""
    provider, asked = build()

    with pytest.raises(AdapterUnavailable) as caught:
        provider.lookup_profile("instagram", "stcpay.ksa")

    assert "login wall" in str(caught.value).lower()
    assert asked == [], "nothing is retrieved when the answer could not be read"


def test_a_404_from_a_probeable_platform_is_a_real_absence():
    provider, _ = build({"https://t.me/": httpx.Response(404)})
    assert provider.lookup_profile("telegram", "stcpaysupport") is None


def test_a_body_that_says_not_found_under_a_200_is_also_an_absence():
    provider, _ = build(
        {"https://www.tiktok.com/": httpx.Response(200, text="<h1>Couldn't find this account</h1>")}
    )
    assert provider.lookup_profile("tiktok", "stcpay.care") is None


def test_a_probe_that_finds_a_page_reports_the_handle_it_asked_about():
    provider, asked = build(
        {"https://t.me/": httpx.Response(200, text="<title>STC Pay Support</title>")}
    )
    record = provider.lookup_profile("telegram", "stcpaysupport")
    assert record is not None
    assert record.platform == "telegram"
    assert record.handle == "stcpaysupport"
    assert record.display_name == "STC Pay Support"
    assert record.discovered_via == "probe"
    assert asked == ["https://t.me/stcpaysupport"]


def test_a_platform_no_source_can_answer_raises_rather_than_returning_none(settings):
    """An unanswered question must never read as a negative answer."""
    settings.X_BEARER_TOKEN = ""
    provider, _ = build()
    with pytest.raises(AdapterUnavailable):
        provider.lookup_profile("x", "stcpay")


def test_meta_distinguishes_no_such_user_from_not_a_business_account(settings):
    """Meta answers 400 for both, and they are different facts.

    "No such user" is an absence. "That account is not a business or creator
    account" means the account may well exist and we simply cannot see it —
    which is an unavailability, not a clearance.
    """
    settings.META_APP_TOKEN = "token"
    settings.IG_BUSINESS_ACCOUNT_ID = "17841400000000000"

    absent, _ = build(
        {
            "https://graph.facebook.com": httpx.Response(
                400, json={"error": {"message": "User does not exist."}}
            )
        }
    )
    assert absent.lookup_profile("instagram", "stcpay.ksa") is None

    opaque, _ = build(
        {
            "https://graph.facebook.com": httpx.Response(
                400, json={"error": {"message": "Not a business account"}}
            )
        }
    )
    with pytest.raises(AdapterUnavailable):
        opaque.lookup_profile("instagram", "stcpay.ksa")


def test_x_says_the_free_tier_cannot_do_this(settings):
    """"It returned nothing" and "we are not paying for this" look identical
    from the outside, so the adapter says which."""
    settings.X_BEARER_TOKEN = "token"
    provider, _ = build({"https://api.twitter.com": httpx.Response(403)})
    with pytest.raises(AdapterUnavailable) as caught:
        provider.lookup_profile("x", "stcpay")
    assert "free tier" in str(caught.value).lower()


# ── Deduplication ─────────────────────────────────────────────────────────


def test_the_better_informed_duplicate_wins(settings):
    """The same channel arrives from native search and from a scoped web search.

    The native record carries a follower count where the web one carries a
    title, and a scoring rule that reads a follower count would otherwise fire
    or not depending on which source happened to be listed first.
    """
    settings.YOUTUBE_API_KEY = "test-key"
    settings.WEB_SEARCH_API_KEY = "test-key"
    provider, _ = build(
        {
            "https://www.googleapis.com/youtube/v3/search": httpx.Response(200, json=YT_SEARCH),
            "https://www.googleapis.com/youtube/v3/channels": httpx.Response(
                200, json=YT_CHANNELS
            ),
            "https://api.search.brave.com": httpx.Response(
                200,
                json={
                    "web": {
                        "results": [
                            {
                                "url": "https://www.youtube.com/@stcpayofficial",
                                "title": "STC Pay Official",
                                "description": "",
                            }
                        ]
                    }
                },
            ),
        }
    )

    batch = provider.search_profiles("STC Pay", platforms=("youtube",), limit=5)

    assert len(batch.records) == 1, "one account, one record"
    assert batch.records[0].followers == 48213, "the richer record survived"


# ── The capability matrix (FR-SOC-08) ─────────────────────────────────────


def test_the_matrix_names_the_variable_missing_for_each_platform(settings):
    settings.YOUTUBE_API_KEY = ""
    settings.WEB_SEARCH_API_KEY = ""
    settings.META_APP_TOKEN = ""
    settings.IG_BUSINESS_ACCOUNT_ID = ""
    settings.X_BEARER_TOKEN = ""
    provider, _ = build()

    matrix = provider.capabilities()

    assert matrix["app_store"]["covered"] is True, "needs no credential at all"
    assert matrix["instagram"]["covered"] is False
    assert "META_APP_TOKEN" in matrix["instagram"]["missing"]
    assert "WEB_SEARCH_API_KEY" in matrix["facebook"]["missing"]
    assert "X_BEARER_TOKEN" in matrix["x"]["missing"]


def test_health_is_degraded_rather_than_green_on_partial_coverage(settings):
    """A single green dot over partial coverage is how a client comes to
    believe they are watched on six platforms when they are watched on one."""
    settings.YOUTUBE_API_KEY = ""
    settings.WEB_SEARCH_API_KEY = ""
    settings.META_APP_TOKEN = ""
    settings.X_BEARER_TOKEN = ""
    provider, _ = build()

    health = provider.health()

    assert health.status == "degraded"
    assert "app_store" in health.detail
    assert "instagram" in health.detail


# ── URL parsing ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://www.instagram.com/stcpay.ksa/", ("instagram", "stcpay.ksa")),
        ("https://www.facebook.com/stcpaysupport", ("facebook", "stcpaysupport")),
        ("https://twitter.com/STCPay", ("x", "stcpay")),
        ("https://x.com/stcpay_official", ("x", "stcpay_official")),
        ("https://www.tiktok.com/@stcpay.care", ("tiktok", "stcpay.care")),
        ("https://www.youtube.com/@STCPayOfficial", ("youtube", "stcpayofficial")),
        ("https://sa.linkedin.com/company/stc-pay", ("linkedin", "stc-pay")),
        ("https://t.me/stcpaysupport", ("telegram", "stcpaysupport")),
        ("https://apps.apple.com/sa/app/stc-pay/id1234567890", ("app_store", "1234567890")),
        ("https://www.instagram.com/p/ABC123/", ("", "")),
        ("https://www.facebook.com/groups/12345", ("", "")),
        ("https://example.com/stcpay", ("", "")),
        ("", ("", "")),
    ],
)
def test_platform_of(url, expected):
    assert _platform_of(url) == expected


def test_an_opaque_id_keeps_its_case_where_a_handle_does_not():
    """A YouTube channel id is case-significant: lowercasing ``UCabc`` yields a
    string that resolves to nothing, so the finding would carry an address
    nobody can open. A handle is case-insensitive and folds."""
    assert _platform_of("https://www.youtube.com/channel/UCabc123XyZ") == (
        "youtube",
        "UCabc123XyZ",
    )
    assert _platform_of("https://play.google.com/store/apps/details?id=com.STCPay.Fake") == (
        "google_play",
        "com.STCPay.Fake",
    )
    assert _platform_of("https://www.instagram.com/STCPay.KSA/") == (
        "instagram",
        "stcpay.ksa",
    )
