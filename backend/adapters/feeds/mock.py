"""Deterministic mock collection and enrichment.

Everything is derived from a hash of the input, so the same domain always has
the same registrar, the same nameservers and the same registration date — on
every run and every machine. That is what makes a demo reproducible and a test
able to assert on a value rather than merely on a shape.

The data is drawn from a plausible Saudi-market registrar and hosting mix so a
demo reads as real work rather than as lorem ipsum. It is still synthetic, and
says so: every answer carries ``synthetic=True``, which reaches the UI.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from django.utils import timezone

from adapters.base import AdapterHealth, MockCallLog, rng_for, seed_for
from adapters.feeds.base import (
    BaseFeedProvider,
    DnsAnswer,
    FeedBatch,
    FeedRecord,
    NetworkAnswer,
    RdapAnswer,
    ReputationAnswer,
    TlsAnswer,
)

REGISTRARS = [
    "GoDaddy.com, LLC",
    "Namecheap, Inc.",
    "NameSilo, LLC",
    "PDR Ltd. d/b/a PublicDomainRegistry.com",
    "Hostinger International Ltd",
    "Dynadot LLC",
    "Tucows Domains Inc.",
    "SaudiNIC",
]

CERT_ISSUERS = [
    "Let's Encrypt R11",
    "Let's Encrypt E6",
    "ZeroSSL RSA Domain Secure Site CA",
    "Google Trust Services WE1",
    "Sectigo RSA Domain Validation Secure Server CA",
]

NAMESERVER_SETS = [
    ("ns1.cloudflare.com", "ns2.cloudflare.com"),
    ("ns1.namecheaphosting.com", "ns2.namecheaphosting.com"),
    ("ns1.hostinger.com", "ns2.hostinger.com"),
    ("ns1.digitalocean.com", "ns2.digitalocean.com", "ns3.digitalocean.com"),
    ("dns1.registrar-servers.com", "dns2.registrar-servers.com"),
]

NETWORKS = [
    ("AS13335", "Cloudflare, Inc.", "US"),
    ("AS14061", "DigitalOcean, LLC", "DE"),
    ("AS16509", "Amazon.com, Inc.", "IE"),
    ("AS47583", "Hostinger International Limited", "LT"),
    ("AS24940", "Hetzner Online GmbH", "DE"),
    ("AS200019", "Alexhost Srl", "MD"),
    ("AS39572", "AdvancedHosting", "NL"),
]

#: Subdomain labels a passive discovery sweep plausibly turns up. Weighted
#: towards the ones that actually matter: a forgotten `staging` with a live
#: certificate is the subdomain-takeover risk FR-EASM looks for.
SUBDOMAIN_LABELS = [
    "www", "mail", "api", "portal", "vpn", "staging", "dev", "test",
    "legacy", "careers", "cdn", "assets", "m", "sso", "admin", "old",
]

#: Permutation-ish look-alike shapes for synthesised feed records.
LOOKALIKE_SHAPES = [
    "{apex}-login.{tld}",
    "{apex}-secure.{tld}",
    "secure-{apex}.{tld}",
    "{apex}verify.{tld}",
    "my-{apex}.{tld}",
    "{apex}-support.{tld}",
    "{apex}online.{tld}",
    "{apex}-account.{tld}",
]

LOOKALIKE_TLDS = ["com", "net", "online", "site", "shop", "info", "co", "sa"]


class MockFeedProvider(BaseFeedProvider):
    """Synthetic CT, NRD, RDAP, DNS, TLS and reputation data."""

    name = "mock-feeds"
    synthetic = True

    def __init__(self) -> None:
        self.log = MockCallLog()

    def health(self) -> AdapterHealth:
        return AdapterHealth(
            name=self.name,
            # Honest about what it is. A mock reporting itself as `available`
            # would put a green dot on the integrations screen next to a
            # connector that does not exist yet.
            status="degraded",
            detail="Synthetic data — no live feed is configured",
            detail_ar="بيانات اصطناعية — لا يوجد مصدر بيانات حقيقي مُهيأ",
            last_success_at=timezone.now(),
            rate_limit_used=0,
            rate_limit_total=None,
            synthetic=True,
        )

    # ── Collection ────────────────────────────────────────────────────────

    def fetch_certificate_transparency(
        self, *, cursor: str = "", limit: int = 500
    ) -> FeedBatch:
        self.log.record("fetch_ct", cursor=cursor, limit=limit)
        start = int(cursor or 0)
        count = min(limit, 40)
        now = timezone.now()

        records = tuple(
            FeedRecord(
                value=self._lookalike(start + i),
                source="ct",
                observed_at=now - timedelta(minutes=(count - i) * 3),
                metadata={
                    "issuer": self._issuer(start + i),
                    "log": "argon2026h2",
                    "entryIndex": start + i,
                    "synthetic": True,
                },
            )
            for i in range(count)
        )
        return FeedBatch(records=records, next_cursor=str(start + count))

    def fetch_newly_registered_domains(
        self, *, cursor: str = "", limit: int = 500
    ) -> FeedBatch:
        self.log.record("fetch_nrd", cursor=cursor, limit=limit)
        start = int(cursor or 0)
        count = min(limit, 30)
        # Zone files are published daily, so NRD observations cluster on a
        # date rather than arriving continuously like CT entries do.
        day = timezone.now().replace(hour=4, minute=0, second=0, microsecond=0)

        records = tuple(
            FeedRecord(
                value=self._lookalike(start + i + 9_000),
                source="nrd",
                observed_at=day,
                metadata={"zoneDate": day.date().isoformat(), "synthetic": True},
            )
            for i in range(count)
        )
        return FeedBatch(records=records, next_cursor=str(start + count))

    def discover_subdomains(self, apex: str, *, limit: int = 200) -> FeedBatch:
        self.log.record("discover_subdomains", apex=apex, limit=limit)
        rng = rng_for("subdomains", apex)
        labels = rng.sample(SUBDOMAIN_LABELS, k=min(len(SUBDOMAIN_LABELS), rng.randint(4, 9)))
        now = timezone.now()

        records = tuple(
            FeedRecord(
                value=f"{label}.{apex}",
                source="ct",
                observed_at=now - timedelta(days=seed_for("sub", apex, label) % 400),
                metadata={
                    "issuer": self._issuer(f"{label}.{apex}"),
                    "passive": True,
                    "synthetic": True,
                },
            )
            for label in labels[:limit]
        )
        return FeedBatch(records=records, next_cursor="", exhausted=True)

    def _lookalike(self, index: int) -> str:
        """A synthetic look-alike host, stable for a given index."""
        rng = rng_for("lookalike", index)
        apex = rng.choice(
            ["alrajhi", "stcpay", "sabb", "mobily", "tawuniya", "aramco", "ncb", "zain"]
        )
        shape = rng.choice(LOOKALIKE_SHAPES)
        tld = rng.choice(LOOKALIKE_TLDS)
        return shape.format(apex=apex, tld=tld)

    def _issuer(self, key: object) -> str:
        return CERT_ISSUERS[seed_for("issuer", key) % len(CERT_ISSUERS)]

    # ── Enrichment ────────────────────────────────────────────────────────

    def resolve_dns(self, host: str) -> DnsAnswer:
        self.log.record("resolve_dns", host=host)
        rng = rng_for("dns", host)

        # A sixth of look-alikes are registered but never pointed anywhere,
        # which is the `registered_no_dns` hosting state FR-DOM-09 names.
        if rng.random() < 0.17:
            return DnsAnswer(
                host=host, resolves=False, checked_at=timezone.now(), synthetic=True
            )

        nameservers = NAMESERVER_SETS[seed_for("ns", host) % len(NAMESERVER_SETS)]
        ip = self._ip(host)
        has_mx = rng.random() < 0.45

        return DnsAnswer(
            host=host,
            resolves=True,
            a_records=(ip,),
            mx_records=(f"mx1.{host}",) if has_mx else (),
            ns_records=nameservers,
            cname=f"{host}.cdn.example-edge.net" if rng.random() < 0.12 else "",
            txt_records=("v=spf1 include:_spf.example.net ~all",) if has_mx else (),
            checked_at=timezone.now(),
            synthetic=True,
        )

    def _ip(self, host: str) -> str:
        rng = rng_for("ip", host)
        octets = (
            rng.randint(23, 203),
            rng.randint(0, 255),
            rng.randint(0, 255),
            rng.randint(1, 254),
        )
        return ".".join(str(o) for o in octets)

    def lookup_rdap(self, domain: str) -> RdapAnswer:
        self.log.record("lookup_rdap", domain=domain)
        rng = rng_for("rdap", domain)

        # The overwhelming majority of a permutation space is unregistered,
        # and reproducing that skew is what makes the mock useful rather than
        # merely present: it is the first and cheapest filter in the pipeline,
        # and a mock that registered everything would turn 3,000 permutations
        # per asset into 3,000 findings and make every screen meaningless.
        if rng.random() > 0.11:
            return RdapAnswer(domain=domain, registered=False, synthetic=True)

        # Look-alike domains are overwhelmingly recent — age is one of the
        # strongest scoring signals, so the mock has to reproduce the skew
        # rather than spreading registrations uniformly over years.
        days_old = int(rng.triangular(0, 900, 20))
        registered_at = timezone.now() - timedelta(days=days_old)
        redacted = rng.random() < 0.72

        return RdapAnswer(
            domain=domain,
            registered=True,
            registrar=REGISTRARS[seed_for("registrar", domain) % len(REGISTRARS)],
            registrant="" if redacted else f"{domain.split('.')[0].title()} Holdings Ltd",
            registrant_redacted=redacted,
            registered_at=registered_at,
            expires_at=registered_at + timedelta(days=365),
            updated_at=registered_at + timedelta(days=min(days_old, 30)),
            nameservers=NAMESERVER_SETS[seed_for("ns", domain) % len(NAMESERVER_SETS)],
            country=rng.choice(["US", "NL", "DE", "TR", "SG", "SA", "AE"]),
            raw={"synthetic": True, "source": self.name},
            synthetic=True,
        )

    def inspect_tls(self, host: str) -> TlsAnswer:
        self.log.record("inspect_tls", host=host)
        rng = rng_for("tls", host)

        if rng.random() < 0.22:
            return TlsAnswer(host=host, has_certificate=False, synthetic=True)

        not_before = timezone.now() - timedelta(days=rng.randint(0, 80))
        return TlsAnswer(
            host=host,
            has_certificate=True,
            issuer=self._issuer(host),
            subject=f"CN={host}",
            sans=(host, f"www.{host}"),
            not_before=not_before,
            not_after=not_before + timedelta(days=90),
            first_seen_at=not_before,
            synthetic=True,
        )

    def lookup_network(self, ip: str) -> NetworkAnswer:
        self.log.record("lookup_network", ip=ip)
        asn, as_name, country = NETWORKS[seed_for("net", ip) % len(NETWORKS)]
        return NetworkAnswer(
            ip=ip, asn=asn, as_name=as_name, country=country, synthetic=True
        )

    def check_reputation(self, url: str) -> ReputationAnswer:
        self.log.record("check_reputation", url=url)
        rng = rng_for("reputation", url)
        total = 72

        # Most look-alikes are not yet flagged by anyone — which is the whole
        # reason this platform exists, and a mock that flagged everything
        # would make the scoring engine look far better than it is.
        roll = rng.random()
        if roll < 0.12:
            detections, verdict = rng.randint(6, 28), "malicious"
        elif roll < 0.28:
            detections, verdict = rng.randint(1, 5), "suspicious"
        elif roll < 0.55:
            detections, verdict = 0, "harmless"
        else:
            detections, verdict = 0, "unknown"

        return ReputationAnswer(
            url=url,
            verdict=verdict,
            detections=detections,
            total_engines=total,
            categories=("phishing",) if verdict == "malicious" else (),
            scanned_at=timezone.now() if verdict != "unknown" else None,
            synthetic=True,
        )


class UnavailableFeedProvider(BaseFeedProvider):
    """Always unavailable. Point FEED_PROVIDER here to exercise degradation.

    Used by the tests covering FR-SCH-06 and the partial-scan path: work must
    be deferred rather than dropped, and a scan run with no sources must not
    silently record success.
    """

    name = "unavailable-feeds"
    synthetic = True

    def health(self) -> AdapterHealth:
        return AdapterHealth(
            name=self.name,
            status="unavailable",
            detail="Deliberately unavailable",
            last_error="configured as unavailable",
            last_error_at=datetime.now(UTC),
            synthetic=True,
        )

    def _fail(self) -> None:
        from adapters.base import AdapterUnavailable

        raise AdapterUnavailable(self.name, "configured as unavailable")

    def fetch_certificate_transparency(self, *, cursor: str = "", limit: int = 500) -> FeedBatch:
        self._fail()
        raise AssertionError("unreachable")

    def fetch_newly_registered_domains(self, *, cursor: str = "", limit: int = 500) -> FeedBatch:
        self._fail()
        raise AssertionError("unreachable")

    def resolve_dns(self, host: str) -> DnsAnswer:
        self._fail()
        raise AssertionError("unreachable")

    def lookup_rdap(self, domain: str) -> RdapAnswer:
        self._fail()
        raise AssertionError("unreachable")
