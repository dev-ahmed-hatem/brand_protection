"""The live feed adapter: RDAP, DNS, TLS, ASN and reputation.

Nothing here touches the network. HTTP goes through an ``httpx.MockTransport``
that records every request, and DNS is stubbed at ``_answers``, which is the
single place the adapter talks to a resolver. Recording the requests is the
point rather than a convenience: most of what this adapter is for is *not*
making a call, and a cache that silently stopped working would otherwise pass
every assertion about the value it returns.

The behaviour these tests exist to pin down is the one in the module docstring:
a lookup that was never made must never read as "not registered". A scan that
quietly un-raises findings because a registry rate-limited it is the failure
mode that would be discovered in a client meeting.
"""

from __future__ import annotations

import json

import httpx
import pytest
from django.core.cache import cache

from adapters.base import AdapterUnavailable
from adapters.feeds.base import FeedProvider
from adapters.feeds.live import LiveFeedProvider, _vcard_value

BOOTSTRAP = {
    "services": [
        [["com", "net"], ["https://rdap.verisign.example/com/v1"]],
        [["sa"], ["https://rdap.nic.example.sa"]],
        [["com.sa"], ["https://rdap.saudinic.example"]],
    ]
}

REGISTERED = {
    "objectClassName": "domain",
    "ldhName": "aramco-login.com",
    "status": ["client transfer prohibited"],
    "events": [
        {"eventAction": "registration", "eventDate": "2026-11-28T10:04:11Z"},
        {"eventAction": "expiration", "eventDate": "2027-11-28T10:04:11Z"},
        {"eventAction": "last changed", "eventDate": "2026-11-29T08:00:00Z"},
    ],
    "entities": [
        {
            "roles": ["registrar"],
            "vcardArray": ["vcard", [["version", {}, "text", "4.0"],
                                     ["fn", {}, "text", "NameSilo, LLC"]]],
        },
        {
            "roles": ["registrant"],
            "vcardArray": [
                "vcard",
                [
                    ["version", {}, "text", "4.0"],
                    ["fn", {}, "text", "REDACTED FOR PRIVACY"],
                    ["adr", {}, "text", ["", "", "", "", "", "", "NL"]],
                ],
            ],
        },
    ],
    "nameservers": [{"ldhName": "NS1.CLOUDFLARE.COM"}, {"ldhName": "ns2.cloudflare.com."}],
}


@pytest.fixture(autouse=True)
def _clean_cache():
    """The adapter's caches are process-wide, so they leak between tests."""
    cache.clear()
    yield
    cache.clear()


@pytest.fixture(autouse=True)
def _small_budget(settings):
    """A budget small enough to exhaust in a test without 60 fake lookups."""
    settings.RDAP_BUDGET_PER_MINUTE = 10


def build(responses: dict[str, httpx.Response] | None = None, default_status: int = 404):
    """A provider whose HTTP goes to a recording stub.

    Returns the provider and the list of URLs it asked for, in order.
    """
    asked: list[str] = []
    table = responses or {}

    def handle(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        asked.append(url)
        if url.startswith("https://data.iana.org/"):
            return httpx.Response(200, json=BOOTSTRAP)
        for prefix, response in table.items():
            if url.startswith(prefix):
                return response
        return httpx.Response(default_status, json={"errorCode": default_status})

    provider = LiveFeedProvider()
    provider._client = httpx.Client(transport=httpx.MockTransport(handle))
    return provider, asked


def stub_dns(provider: LiveFeedProvider, answers: dict[tuple[str, str], tuple[str, ...]]):
    """Replace the single point where the adapter talks to a resolver."""
    asked: list[tuple[str, str]] = []

    def _answers(host: str, rdtype: str) -> tuple[str, ...]:
        asked.append((host, rdtype))
        return answers.get((host, rdtype), ())

    provider._answers = _answers  # type: ignore[method-assign]
    return asked


# ── The contract ──────────────────────────────────────────────────────────


def test_live_provider_satisfies_the_feed_protocol():
    provider, _ = build()
    assert isinstance(provider, FeedProvider)
    assert provider.synthetic is False, "a live answer must never carry the mock's flag"


# ── RDAP (FR-DOM-06) ──────────────────────────────────────────────────────


def test_a_404_is_an_answer_not_a_failure():
    """Most of a 3,000-permutation space does not exist. That is the answer."""
    provider, _ = build()
    answer = provider.lookup_rdap("aramco-login.com")

    assert answer.registered is False
    assert answer.synthetic is False


def test_registration_data_is_parsed_in_full():
    provider, _ = build(
        {"https://rdap.verisign.example": httpx.Response(200, json=REGISTERED)}
    )
    answer = provider.lookup_rdap("aramco-login.com")

    assert answer.registered is True
    assert answer.registrar == "NameSilo, LLC"
    assert answer.registered_at is not None
    assert answer.registered_at.year == 2026
    assert answer.expires_at is not None and answer.expires_at.year == 2027
    assert answer.updated_at is not None
    # Lower-cased and de-dotted, because two spellings of one nameserver would
    # break the shared-infrastructure clustering that links related cases.
    assert answer.nameservers == ("ns1.cloudflare.com", "ns2.cloudflare.com")
    assert answer.raw["source"] == "rdap"


def test_a_withheld_registrant_is_recorded_as_withheld_not_as_a_name():
    """A redacted registrant is an observation, and it is a scoring factor."""
    provider, _ = build(
        {"https://rdap.verisign.example": httpx.Response(200, json=REGISTERED)}
    )
    answer = provider.lookup_rdap("aramco-login.com")

    assert answer.registrant_redacted is True
    assert answer.registrant == "", "the placeholder must not be stored as a name"
    assert answer.country == "NL"


def test_a_disclosed_registrant_is_kept():
    payload = json.loads(json.dumps(REGISTERED))
    payload["entities"][1]["vcardArray"][1][1] = ["fn", {}, "text", "Gulf Holdings Ltd"]
    provider, _ = build({"https://rdap.verisign.example": httpx.Response(200, json=payload)})

    answer = provider.lookup_rdap("aramco-login.com")

    assert answer.registrant_redacted is False
    assert answer.registrant == "Gulf Holdings Ltd"


def test_rfc_9537_redaction_members_are_honoured():
    """A registry can redact without putting a placeholder in the name."""
    payload = json.loads(json.dumps(REGISTERED))
    payload["entities"][1]["vcardArray"][1][1] = ["fn", {}, "text", "Gulf Holdings Ltd"]
    payload["redacted"] = [{"name": {"type": "Registrant Name"}}]
    provider, _ = build({"https://rdap.verisign.example": httpx.Response(200, json=payload)})

    answer = provider.lookup_rdap("aramco-login.com")

    assert answer.registrant_redacted is True
    assert answer.registrant == ""


def test_a_malformed_vcard_does_not_take_out_the_lookup():
    """Real registry data contains malformed cards. One must not lose the rest."""
    assert _vcard_value({"vcardArray": "nonsense"}, "fn") == ""
    assert _vcard_value({}, "fn") == ""
    assert _vcard_value({"vcardArray": ["vcard", [["fn"]]]}, "fn") == ""


# ── The cost controls ─────────────────────────────────────────────────────


def test_an_unregistered_answer_is_cached_so_the_registry_is_asked_once():
    """The negative cache is the single largest cost control in the adapter.

    Most of a permutation space is unregistered, and that answer barely changes
    between two scans. Asking again every scan is what breaches a free tier.
    """
    provider, asked = build()
    provider.lookup_rdap("aramco-login.com")
    rdap_calls = [url for url in asked if "rdap." in url]

    provider.lookup_rdap("aramco-login.com")

    assert [url for url in asked if "rdap." in url] == rdap_calls, (
        "the second lookup must be served from cache"
    )


def test_registration_data_is_cached_too():
    provider, asked = build(
        {"https://rdap.verisign.example": httpx.Response(200, json=REGISTERED)}
    )
    first = provider.lookup_rdap("aramco-login.com")
    before = len([url for url in asked if "rdap." in url])

    second = provider.lookup_rdap("aramco-login.com")

    assert len([url for url in asked if "rdap." in url]) == before
    assert second.registrar == first.registrar


def test_the_bootstrap_is_fetched_once_for_many_domains():
    provider, asked = build()
    for name in ("one.com", "two.com", "three.com"):
        provider.lookup_rdap(name)

    assert len([url for url in asked if url.startswith("https://data.iana.org/")]) == 1


def test_spending_the_budget_defers_work_rather_than_denying_registration():
    """FR-SCH-06. The failure mode this adapter must not have.

    If an exhausted budget returned "not registered", a rate limit would
    silently un-raise every finding behind it, and the scan would record
    success.
    """
    provider, _ = build({"https://rdap.verisign.example": httpx.Response(200, json=REGISTERED)})

    with pytest.raises(AdapterUnavailable) as caught:
        for index in range(12):
            provider.lookup_rdap(f"look-alike-{index}.com")

    assert "budget" in str(caught.value).lower()


def test_a_rate_limited_registry_defers_rather_than_answering():
    """429 is the registry saying "ask later", never "it does not exist"."""
    provider, _ = build({"https://rdap.verisign.example": httpx.Response(429)})

    with pytest.raises(AdapterUnavailable) as caught:
        provider.lookup_rdap("aramco-login.com")

    assert "rate limiting" in str(caught.value)


def test_a_broken_registry_defers_rather_than_answering():
    provider, _ = build({"https://rdap.verisign.example": httpx.Response(500)})

    with pytest.raises(AdapterUnavailable):
        provider.lookup_rdap("aramco-login.com")


def test_malformed_registry_json_defers_rather_than_answering():
    provider, _ = build(
        {"https://rdap.verisign.example": httpx.Response(200, content=b"<html>down</html>")}
    )

    with pytest.raises(AdapterUnavailable):
        provider.lookup_rdap("aramco-login.com")


def test_an_unreachable_bootstrap_defers_rather_than_guessing_an_endpoint():
    def handle(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route to host")

    provider = LiveFeedProvider()
    provider._client = httpx.Client(transport=httpx.MockTransport(handle))

    with pytest.raises(AdapterUnavailable):
        provider.lookup_rdap("aramco-login.com")


# ── Registry selection ────────────────────────────────────────────────────


def test_the_most_specific_registry_wins():
    """`com.sa` and `sa` can both be published; the specific one is authoritative."""
    provider, _ = build()
    assert provider._rdap_base("bank.com.sa") == "https://rdap.saudinic.example"
    assert provider._rdap_base("bank.sa") == "https://rdap.nic.example.sa"
    assert provider._rdap_base("bank.com") == "https://rdap.verisign.example/com/v1"


def test_a_tld_with_no_rdap_service_falls_back_to_delegation_and_says_so():
    """The one inference in the adapter, and it is labelled in the evidence."""
    provider, _ = build()
    stub_dns(provider, {("bank.zz", "NS"): ("ns1.example.net",)})

    answer = provider.lookup_rdap("bank.zz")

    assert answer.registered is True
    assert answer.raw["source"] == "dns-inference"
    assert answer.registrar == "", "an inference must not invent a registrar"
    assert answer.registered_at is None, "an inference must not invent a date"


def test_an_undelegated_name_on_a_tld_with_no_rdap_reads_as_unregistered():
    provider, _ = build()
    stub_dns(provider, {})

    answer = provider.lookup_rdap("bank.zz")

    assert answer.registered is False
    assert answer.raw["source"] == "dns-inference"


# ── DNS (FR-DOM-07) ───────────────────────────────────────────────────────


def test_dns_records_are_collected_and_the_mx_preference_is_dropped():
    provider, _ = build()
    stub_dns(
        provider,
        {
            ("live.example", "A"): ("203.0.113.10",),
            ("live.example", "MX"): ("10 mx1.live.example", "20 mx2.live.example"),
            ("live.example", "NS"): ("ns1.example.net",),
            ("live.example", "TXT"): ('"v=spf1 -all"',),
        },
    )

    answer = provider.resolve_dns("live.example")

    assert answer.resolves is True
    assert answer.a_records == ("203.0.113.10",)
    assert answer.mx_records == ("mx1.live.example", "mx2.live.example")
    assert answer.txt_records == ("v=spf1 -all",)
    assert answer.synthetic is False


def test_a_name_that_does_not_resolve_is_an_answer():
    """`registered_no_dns` is a hosting state FR-DOM-09 names, not a failure."""
    provider, _ = build()
    stub_dns(provider, {("parked.example", "NS"): ("ns1.example.net",)})

    answer = provider.resolve_dns("parked.example")

    assert answer.resolves is False
    assert answer.ns_records == ("ns1.example.net",)


def test_a_cname_only_name_still_counts_as_resolving():
    provider, _ = build()
    stub_dns(provider, {("edge.example", "CNAME"): ("cdn.provider.net",)})

    answer = provider.resolve_dns("edge.example")

    assert answer.resolves is True
    assert answer.cname == "cdn.provider.net"


def test_a_resolver_that_never_answers_defers_rather_than_saying_no_dns():
    """The DNS half of the rule the RDAP half already follows.

    ``does_not_resolve`` is a scoring factor. Returning it for a lookup that
    timed out would push a live look-alike below the raise threshold, which is
    a missed finding that nothing downstream can detect.
    """
    provider, _ = build()
    # None, not (): nobody answered, as distinct from "no such record".
    provider._answers = lambda host, rdtype: None  # type: ignore[method-assign]

    with pytest.raises(AdapterUnavailable) as caught:
        provider.resolve_dns("slow.example")

    assert "did not complete" in str(caught.value)


def test_a_timed_out_secondary_lookup_under_scores_rather_than_deferring():
    """MX, NS and TXT only ever add weight, so losing one is the safe failure."""
    provider, _ = build()

    def _answers(host: str, rdtype: str):
        if rdtype == "A":
            return ("203.0.113.10",)
        return None  # every enrichment lookup times out

    provider._answers = _answers  # type: ignore[method-assign]
    answer = provider.resolve_dns("live.example")

    assert answer.resolves is True
    assert answer.mx_records == ()
    assert answer.ns_records == ()


def test_an_incomplete_delegation_lookup_does_not_become_unregistered():
    """The inference rests on one lookup; without it there is no evidence."""
    provider, _ = build()
    provider._answers = lambda host, rdtype: None  # type: ignore[method-assign]

    with pytest.raises(AdapterUnavailable) as caught:
        provider.lookup_rdap("bank.zz")

    assert "did not complete" in str(caught.value)


def test_dns_answers_are_cached():
    provider, _ = build()
    asked = stub_dns(provider, {("live.example", "A"): ("203.0.113.10",)})
    provider.resolve_dns("live.example")
    first = len(asked)

    provider.resolve_dns("live.example")

    assert len(asked) == first


# ── Network ───────────────────────────────────────────────────────────────


def test_asn_and_country_come_from_one_dns_pair():
    provider, _ = build()
    stub_dns(
        provider,
        {
            ("10.113.0.203.origin.asn.cymru.com", "TXT"): (
                '"13335 | 104.16.0.0/12 | US | arin | 2010-07-14"',
            ),
            ("AS13335.asn.cymru.com", "TXT"): ('"13335 | US | arin | | Cloudflare, Inc."',),
        },
    )

    answer = provider.lookup_network("203.0.113.10")

    assert answer.asn == "AS13335"
    assert answer.as_name == "Cloudflare, Inc."
    assert answer.country == "US"


def test_an_ipv6_address_returns_an_empty_answer_rather_than_a_wrong_one():
    provider, _ = build()
    answer = provider.lookup_network("2001:db8::1")

    assert answer.asn == ""
    assert answer.synthetic is False


# ── TLS ───────────────────────────────────────────────────────────────────


def test_an_unreachable_host_records_no_certificate_without_raising():
    """A look-alike that refuses a handshake is still worth scoring."""
    provider, _ = build()

    answer = provider.inspect_tls("127.0.0.1")

    assert answer.has_certificate is False
    assert answer.synthetic is False


# ── Reputation ────────────────────────────────────────────────────────────


def test_an_unconfigured_reputation_source_says_unknown_not_harmless(settings):
    """A-17. An absent source must contribute nothing, not a clean verdict."""
    settings.VIRUSTOTAL_API_KEY = ""
    provider, asked = build()

    answer = provider.check_reputation("https://aramco-login.com/")

    assert answer.verdict == "unknown"
    assert asked == [], "no key must mean no call"


def test_a_malicious_verdict_is_read_off_the_analysis_stats(settings):
    settings.VIRUSTOTAL_API_KEY = "test-key"
    provider, _ = build(
        {
            "https://www.virustotal.com": httpx.Response(
                200,
                json={
                    "data": {
                        "attributes": {
                            "last_analysis_stats": {
                                "malicious": 9,
                                "suspicious": 2,
                                "harmless": 61,
                                "undetected": 0,
                            }
                        }
                    }
                },
            )
        }
    )

    answer = provider.check_reputation("https://aramco-login.com/")

    assert answer.verdict == "malicious"
    assert answer.detections == 11
    assert answer.total_engines == 72


def test_a_url_nobody_has_submitted_is_unknown_not_harmless(settings):
    settings.VIRUSTOTAL_API_KEY = "test-key"
    provider, _ = build({"https://www.virustotal.com": httpx.Response(404)})

    assert provider.check_reputation("https://aramco-login.com/").verdict == "unknown"


# ── Collection, when its sources are not configured ───────────────────────
#
# The collection half is built (adapters/feeds/collection.py and
# tests/test_feeds_collection.py). What these two cover is the state a fresh
# deployment is in: built, and pointed at nothing. The refusal has to survive
# that, because an empty batch would advance the cursor over a source never
# opened — which records a successful read of a feed that was never configured.


@pytest.mark.parametrize(
    ("call", "setting"),
    [
        (lambda p: p.fetch_certificate_transparency(), "CT_LOG_URL"),
        (lambda p: p.fetch_newly_registered_domains(), "NRD_SOURCE_DIR"),
        (lambda p: p.discover_subdomains("example.com"), "CRT_SH_URL"),
    ],
)
def test_an_unconfigured_source_refuses_and_names_the_setting(call, setting, settings):
    setattr(settings, setting, "")
    provider, _ = build()

    with pytest.raises(AdapterUnavailable) as caught:
        call(provider)

    assert setting in str(caught.value)


def test_health_names_the_unconfigured_sources_in_both_languages(settings):
    """FR-API-07 — an operator must be able to tell quiet from absent.

    "Quiet" and "absent" look identical from a status word, so the sources
    themselves are named: the answer to "why is nothing arriving" is a
    configuration value rather than a colour.
    """
    settings.CT_LOG_URL = ""
    settings.NRD_SOURCE_DIR = ""
    provider, _ = build()
    health = provider.health()

    assert health.synthetic is False
    assert health.status == "degraded"
    assert "ct" in health.detail and "nrd" in health.detail
    assert "not configured" in health.detail
    assert health.detail_ar, "the integrations screen is bilingual"
    assert health.rate_limit_total == 10


def test_health_is_available_once_every_source_is_configured(settings, tmp_path):
    settings.CT_LOG_URL = "https://ct.example/log"
    settings.CRT_SH_URL = "https://crt.example"
    settings.NRD_SOURCE_DIR = str(tmp_path)

    provider, _ = build()
    health = provider.health()

    assert health.status == "available"
    assert "CT, crt.sh and NRD configured" in health.detail
