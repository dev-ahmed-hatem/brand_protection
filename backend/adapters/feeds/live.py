"""Live enrichment: DNS, RDAP, TLS, ASN and reputation, against the internet.

The enrichment half of :class:`~adapters.feeds.base.FeedProvider`. The
collection half — certificate transparency, per-apex discovery and
newly-registered-domain ingestion — lives in ``adapters.feeds.collection`` and
is reached through the three methods at the end of this class. The split is
along the line where the two halves stop resembling each other: enrichment is
called three thousand times a scan and is all about caching, and collection is
called once an hour for everybody and is all about cursors.

Four properties the pipeline depends on.

**Cost is controlled here, not by the caller.** ``_process_candidate`` asks for
RDAP on every one of 3,000 permutations per asset per scan. Against a real
registry that is a rate-limit breach within minutes. Three controls make the
volume survivable: a negative cache, because "not registered" is the
overwhelming majority answer and almost never changes between two scans of the
same permutation; a per-registry minute budget; and a shorter positive cache.
None of them changes what the pipeline sees — only how often the network is
asked.

**Exhausting the budget is an unavailability, not an answer.** FR-SCH-06
requires rate-limited work to be deferred rather than dropped. The scan records
a partial run, keeps the findings already raised, and resumes next time.
Returning "not registered" because we did not ask would silently un-raise
findings, which is the one failure mode this module must not have.

**Nothing is probed.** Every call here is an ordinary lookup or an ordinary
TLS handshake on port 443 (D-16, FR-DOM-13). There is no port scanning, no
service fingerprinting and no credential submission anywhere in this file.

**One inference, and it is labelled.** Where a TLD publishes no RDAP service,
registration is inferred from nameserver delegation and recorded as
``dns-inference`` in ``raw``. It is visible in the evidence rather than
indistinguishable from a registry answer.
"""

from __future__ import annotations

import base64
import logging
import socket
import ssl
import time
from datetime import UTC, datetime
from typing import Any

import dns.exception
import dns.resolver
import httpx
from cryptography import x509
from cryptography.x509.oid import ExtensionOID, NameOID
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from adapters.base import AdapterHealth, AdapterUnavailable
from adapters.feeds import collection
from adapters.feeds.base import (
    BaseFeedProvider,
    DnsAnswer,
    FeedBatch,
    NetworkAnswer,
    RdapAnswer,
    ReputationAnswer,
    TlsAnswer,
)

logger = logging.getLogger(__name__)

#: Cache key prefix. Bumped when a cached shape changes, so a deploy does not
#: read yesterday's dataclass back into today's code.
CACHE_PREFIX = "feeds:v1"

#: Registrant values that mean "withheld" rather than a name. Registrars are
#: not consistent about this and RFC 9537 redaction is not yet universal, so
#: the text forms have to be recognised too.
REDACTION_MARKERS = (
    "redacted",
    "not disclosed",
    "withheld",
    "privacy",
    "data protected",
    "gdpr masked",
    "statutory masking enabled",
)


def _key(*parts: object) -> str:
    return ":".join([CACHE_PREFIX, *(str(p) for p in parts)])


def _parse_rdap_datetime(value: object) -> datetime | None:
    """RDAP event dates, which arrive in several spellings of ISO 8601."""
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _vcard_value(entity: dict[str, Any], field: str) -> str:
    """One field out of an RDAP entity's jCard.

    The shape is ``["vcard", [["fn", {}, "text", "Example Inc"], ...]]``, which
    is positional rather than keyed, so it is read by index with every element
    checked. A malformed card is common enough in real registry data that
    raising on one would take out an otherwise good lookup.
    """
    card = entity.get("vcardArray")
    if not isinstance(card, list) or len(card) < 2 or not isinstance(card[1], list):
        return ""
    for row in card[1]:
        if isinstance(row, list) and len(row) >= 4 and row[0] == field:
            value = row[3]
            if isinstance(value, str):
                return value.strip()
            if isinstance(value, list):
                # `adr` arrives as a seven-part array; the country is last.
                parts = [p for p in value if isinstance(p, str) and p.strip()]
                return parts[-1] if parts else ""
    return ""


def _entity_with_role(payload: dict[str, Any], role: str) -> dict[str, Any] | None:
    for entity in payload.get("entities") or []:
        if isinstance(entity, dict) and role in (entity.get("roles") or []):
            return entity
    return None


def _looks_redacted(value: str) -> bool:
    lowered = value.lower()
    return any(marker in lowered for marker in REDACTION_MARKERS)


class LiveFeedProvider(BaseFeedProvider):
    """Real DNS, RDAP, TLS, ASN and reputation lookups.

    One instance per process: adapters are resolved through an ``lru_cache``,
    so the HTTP client and its connection pool are reused across every
    candidate in a scan rather than rebuilt per lookup.
    """

    name = "live-feeds"
    synthetic = False

    def __init__(self) -> None:
        self._client: httpx.Client | None = None
        self._resolver: dns.resolver.Resolver | None = None

    # ── Plumbing ──────────────────────────────────────────────────────────

    @property
    def client(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(
                timeout=settings.FEED_HTTP_TIMEOUT,
                follow_redirects=True,
                headers={
                    "User-Agent": settings.FEED_USER_AGENT,
                    "Accept": "application/json",
                },
            )
        return self._client

    @property
    def resolver(self) -> dns.resolver.Resolver:
        if self._resolver is None:
            resolver = dns.resolver.Resolver()
            # `timeout` is per server, `lifetime` is the budget across all
            # of them. Equal values mean one attempt and no retry, which
            # turns an ordinary slow first lookup into a deferred scan.
            resolver.timeout = settings.FEED_DNS_TIMEOUT
            resolver.lifetime = settings.FEED_DNS_TIMEOUT * 2
            self._resolver = resolver
        return self._resolver

    def _spend(self, bucket: str, limit: int) -> None:
        """Take one unit from a per-minute budget, or defer the work.

        A fixed window rather than a token bucket: it needs one counter and one
        expiry, it is correct across processes because the cache is shared, and
        the worst case — twice the budget across a window boundary — is well
        inside any registry's tolerance. A sliding window would cost a sorted
        set per registry to buy precision nothing here needs.
        """
        if limit <= 0:
            return
        window = int(time.time() // 60)
        key = _key("budget", bucket, window)
        try:
            cache.add(key, 0, timeout=120)
            used = cache.incr(key)
        except ValueError:
            # The key expired between `add` and `incr`. One lookup either way
            # does not matter; charging it to the next window does.
            used = 1
        if used > limit:
            raise AdapterUnavailable(
                self.name,
                f"RDAP budget for {bucket} is spent ({limit}/minute). "
                f"Deferring the remaining lookups (FR-SCH-06).",
            )

    def _note(self, *, ok: bool, detail: str = "") -> None:
        """Remember the last success and the last failure, for the health screen."""
        now = timezone.now()
        if ok:
            cache.set(_key("health", "ok"), now, timeout=None)
        else:
            cache.set(_key("health", "error"), (now, detail[:500]), timeout=None)

    def health(self) -> AdapterHealth:
        last_ok = cache.get(_key("health", "ok"))
        last_error = cache.get(_key("health", "error"))
        error_at, error_detail = last_error if last_error else (None, "")

        status = "available"
        detail = "DNS, RDAP, TLS and ASN enrichment are live"
        detail_ar = "إثراء DNS و RDAP و TLS و ASN يعمل مباشرة"
        if error_at and (not last_ok or error_at > last_ok):
            status = "degraded"
            detail = f"Last lookup failed: {error_detail}"
            detail_ar = "فشل آخر استعلام"

        # Each collection source named rather than summarised. An operator
        # looking at a quiet feed needs to know whether it is quiet or absent,
        # and that answer is a configuration value, not a status word
        # (FR-API-07).
        sources = collection.describe_sources()
        unconfigured = [name for name, value in sources.items() if value == "not configured"]
        if unconfigured:
            status = "degraded" if status == "available" else status
            collection_detail = (
                f"Collection: {', '.join(sorted(unconfigured))} not configured"
            )
            collection_detail_ar = "بعض مصادر الجمع غير مُهيأة"
        else:
            collection_detail = "Collection: CT, crt.sh and NRD configured"
            collection_detail_ar = "مصادر الجمع مُهيأة"

        return AdapterHealth(
            name=self.name,
            status=status,
            detail=f"{detail}. {collection_detail}.",
            detail_ar=f"{detail_ar}. {collection_detail_ar}.",
            last_success_at=last_ok,
            last_error_at=error_at,
            last_error=error_detail,
            rate_limit_total=settings.RDAP_BUDGET_PER_MINUTE,
            rate_limit_window="minute",
            synthetic=False,
        )

    # ── Collection (FR-DOM-05, FR-EASM-01) ────────────────────────────────
    # Delegated to adapters.feeds.collection, which holds the three sources and
    # the cursor rules. Kept out of this class because collection and enrichment
    # fail in different ways and are read by different people: this half is
    # about caching and rate budgets, that half is about resuming.

    def fetch_certificate_transparency(self, *, cursor: str = "", limit: int = 500) -> FeedBatch:
        try:
            batch = collection.fetch_ct_entries(self.client, cursor=cursor, limit=limit)
        except AdapterUnavailable as exc:
            self._note(ok=False, detail=exc.detail or str(exc))
            raise
        self._note(ok=True)
        return batch

    def fetch_newly_registered_domains(self, *, cursor: str = "", limit: int = 500) -> FeedBatch:
        try:
            batch = collection.read_nrd_files(cursor=cursor, limit=limit)
        except AdapterUnavailable as exc:
            self._note(ok=False, detail=exc.detail or str(exc))
            raise
        self._note(ok=True)
        return batch

    def discover_subdomains(self, apex: str, *, limit: int = 200) -> FeedBatch:
        try:
            batch = collection.discover_from_crtsh(self.client, apex, limit=limit)
        except AdapterUnavailable as exc:
            self._note(ok=False, detail=exc.detail or str(exc))
            raise
        self._note(ok=True)
        return batch

    # ── DNS (FR-DOM-07) ───────────────────────────────────────────────────

    def _answers(self, host: str, rdtype: str) -> tuple[str, ...] | None:
        """Records of one type, or ``None`` when the lookup did not complete.

        The distinction is the whole point. An empty tuple means the resolver
        answered and there is no such record; ``None`` means nobody answered.
        Collapsing the two is how a timeout turns into "this domain has no mail
        exchanger", which is a scoring factor, and from there into a finding
        that was never raised.
        """
        try:
            answer = self.resolver.resolve(host, rdtype)
        except (dns.resolver.NoAnswer, dns.resolver.NXDOMAIN):
            return ()
        except (dns.resolver.NoNameservers, dns.exception.Timeout) as exc:
            logger.warning("dns %s lookup for %s did not complete: %s", rdtype, host, exc)
            return None
        return tuple(str(record).rstrip(".") for record in answer)

    def _records(self, host: str, rdtype: str) -> tuple[str, ...]:
        """Records of one type, treating an incomplete lookup as none found.

        Only for the secondary types — MX, NS, TXT, AAAA. Every scoring rule
        they feed adds weight rather than removing it, so losing one to a
        timeout under-scores a candidate. That is the safe direction to fail
        in, and it is logged. The A record does not go through here, because
        losing that one changes the answer rather than softening it.
        """
        return self._answers(host, rdtype) or ()

    def resolve_dns(self, host: str) -> DnsAnswer:
        """A, AAAA, MX, NS, TXT and CNAME for one host.

        A name that does not resolve is a legitimate and common answer, not a
        failure: ``registered_no_dns`` is one of the hosting states FR-DOM-09
        names, and "registered but pointed nowhere" carries its own scoring
        weight.

        A resolver that does not answer at all is a different thing, and it
        raises. ``does_not_resolve`` is a scoring factor, so returning it for a
        lookup that never completed would quietly push a live look-alike below
        the raise threshold — the same failure the RDAP path refuses, in the
        cheaper half of the pipeline.
        """
        cached = cache.get(_key("dns", host))
        if cached is not None:
            return cached

        a_records = self._answers(host, "A")
        cname_records = self._answers(host, "CNAME")
        if a_records is None and cname_records is None:
            self._note(ok=False, detail=f"DNS {host}: no resolver answered")
            raise AdapterUnavailable(
                self.name,
                f"DNS lookup for {host} did not complete. Deferred rather than "
                f"recorded as not resolving (FR-SCH-06).",
            )

        a_records = a_records or ()
        cname_records = cname_records or ()
        aaaa_records = self._records(host, "AAAA")
        ns_records = self._records(host, "NS")
        # MX arrives as "10 mx1.example.com". The pipeline only asks whether
        # mail is possible, so the preference is dropped and the host kept.
        mx_records = tuple(
            record.split()[-1] for record in self._records(host, "MX") if record.split()
        )
        txt_records = tuple(record.strip('"') for record in self._records(host, "TXT"))

        answer = DnsAnswer(
            host=host,
            resolves=bool(a_records or aaaa_records or cname_records),
            a_records=a_records,
            aaaa_records=aaaa_records,
            mx_records=mx_records,
            ns_records=ns_records,
            cname=cname_records[0] if cname_records else "",
            txt_records=txt_records,
            checked_at=timezone.now(),
            synthetic=False,
        )
        cache.set(_key("dns", host), answer, timeout=settings.DNS_CACHE_TTL)
        self._note(ok=True)
        return answer

    # ── RDAP (FR-DOM-06) ──────────────────────────────────────────────────

    def _bootstrap(self) -> dict[str, str]:
        """IANA's TLD-to-RDAP-service map, cached for a day.

        Fetched rather than vendored: the file changes as registries come
        online, and a stale copy baked into the image would quietly stop
        finding new TLDs. A fetch failure is an unavailability — guessing a
        registry endpoint would produce confident nonsense.
        """
        cached = cache.get(_key("rdap", "bootstrap"))
        if cached is not None:
            return cached

        try:
            response = self.client.get(settings.RDAP_BOOTSTRAP_URL)
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            self._note(ok=False, detail=f"RDAP bootstrap: {exc}")
            raise AdapterUnavailable(self.name, f"RDAP bootstrap unavailable: {exc}") from exc

        services: dict[str, str] = {}
        for entry in payload.get("services") or []:
            if not isinstance(entry, list) or len(entry) < 2:
                continue
            tlds, urls = entry[0], entry[1]
            base = next((u for u in urls if isinstance(u, str) and u.startswith("https://")), "")
            if not base:
                continue
            for tld in tlds:
                if isinstance(tld, str):
                    services[tld.lower().strip(".")] = base.rstrip("/")

        cache.set(_key("rdap", "bootstrap"), services, timeout=settings.RDAP_BOOTSTRAP_TTL)
        return services

    def _rdap_base(self, domain: str) -> str:
        """The RDAP service for a domain, matching the longest suffix first.

        Longest first because ``com.sa`` and ``sa`` can both be published, and
        the more specific registry is the authoritative one.
        """
        services = self._bootstrap()
        labels = domain.lower().strip(".").split(".")
        for index in range(1, len(labels)):
            suffix = ".".join(labels[index:])
            if suffix in services:
                return services[suffix]
        return ""

    def lookup_rdap(self, domain: str) -> RdapAnswer:
        """Registration data for one domain, cached hard in both directions.

        A 404 is the answer "no such registration", which is what most of a
        permutation space is. It is cached for longer than a positive answer
        because it is both the common case and the stable one.
        """
        cached = cache.get(_key("rdap", domain))
        if cached is not None:
            return cached

        base = self._rdap_base(domain)
        if not base:
            return self._infer_from_delegation(domain)

        registry = base.split("//", 1)[-1].split("/", 1)[0]
        self._spend(registry, settings.RDAP_BUDGET_PER_MINUTE)

        try:
            response = self.client.get(f"{base}/domain/{domain}")
        except httpx.HTTPError as exc:
            self._note(ok=False, detail=f"RDAP {domain}: {exc}")
            raise AdapterUnavailable(
                self.name, f"RDAP request failed for {domain}: {exc}"
            ) from exc

        if response.status_code == 404:
            answer = RdapAnswer(domain=domain, registered=False, synthetic=False)
            cache.set(_key("rdap", domain), answer, timeout=settings.RDAP_NEGATIVE_TTL)
            self._note(ok=True)
            return answer

        if response.status_code in (429, 503):
            self._note(ok=False, detail=f"RDAP {registry} returned {response.status_code}")
            raise AdapterUnavailable(
                self.name,
                f"{registry} is rate limiting ({response.status_code}). "
                f"Remaining lookups are deferred (FR-SCH-06).",
            )

        if response.status_code >= 400:
            self._note(ok=False, detail=f"RDAP {domain}: HTTP {response.status_code}")
            raise AdapterUnavailable(
                self.name, f"RDAP returned {response.status_code} for {domain}"
            )

        try:
            payload = response.json()
        except ValueError as exc:
            self._note(ok=False, detail=f"RDAP {domain}: malformed JSON")
            raise AdapterUnavailable(
                self.name, f"RDAP sent malformed JSON for {domain}"
            ) from exc

        answer = self._parse_rdap(domain, payload)
        cache.set(_key("rdap", domain), answer, timeout=settings.RDAP_POSITIVE_TTL)
        self._note(ok=True)
        return answer

    def _parse_rdap(self, domain: str, payload: dict[str, Any]) -> RdapAnswer:
        events = {
            str(event.get("eventAction", "")).lower(): _parse_rdap_datetime(event.get("eventDate"))
            for event in payload.get("events") or []
            if isinstance(event, dict)
        }

        registrar_entity = _entity_with_role(payload, "registrar")
        registrar = _vcard_value(registrar_entity, "fn") if registrar_entity else ""

        registrant_entity = _entity_with_role(payload, "registrant")
        registrant = _vcard_value(registrant_entity, "fn") if registrant_entity else ""
        # Three ways a registry says "withheld": RFC 9537 redaction members, no
        # registrant entity at all, or a placeholder in the name itself.
        redacted = bool(payload.get("redacted")) or not registrant or _looks_redacted(registrant)
        if redacted:
            registrant = ""

        country = ""
        for entity in (registrant_entity, registrar_entity):
            if entity:
                country = _vcard_value(entity, "adr")
                if country:
                    break

        nameservers = tuple(
            str(ns.get("ldhName", "")).lower().rstrip(".")
            for ns in payload.get("nameservers") or []
            if isinstance(ns, dict) and ns.get("ldhName")
        )

        return RdapAnswer(
            domain=domain,
            registered=True,
            registrar=registrar,
            registrant=registrant,
            registrant_redacted=redacted,
            registered_at=events.get("registration"),
            expires_at=events.get("expiration"),
            updated_at=events.get("last changed"),
            nameservers=nameservers,
            country=country.upper() if len(country) == 2 else country,
            raw={"source": "rdap", "status": payload.get("status") or []},
            synthetic=False,
        )

    def _infer_from_delegation(self, domain: str) -> RdapAnswer:
        """Registration inferred from nameserver delegation.

        Used only where IANA publishes no RDAP service for the TLD, which is
        still true of a number of ccTLDs. Delegation is not registration — a
        registered domain with no nameservers reads as unregistered here — so
        the answer records how it was reached and carries no registrar or
        dates it cannot know. FR-DOM-06 names WHOIS as the proper fallback;
        this is the cheap stand-in until a WHOIS client exists.
        """
        nameservers = self._answers(domain, "NS")
        if nameservers is None:
            # The inference rests entirely on this one lookup. Without it there
            # is no evidence either way, and "unregistered" would be a guess
            # that silently drops the candidate.
            raise AdapterUnavailable(
                self.name,
                f"No RDAP service for {domain} and the delegation lookup did "
                f"not complete. Deferred rather than guessed.",
            )
        answer = RdapAnswer(
            domain=domain,
            registered=bool(nameservers),
            nameservers=nameservers,
            registrant_redacted=False,
            raw={
                "source": "dns-inference",
                "reason": "no RDAP service published for this TLD",
            },
            synthetic=False,
        )
        ttl = settings.RDAP_POSITIVE_TTL if nameservers else settings.RDAP_NEGATIVE_TTL
        cache.set(_key("rdap", domain), answer, timeout=ttl)
        return answer

    # ── TLS ───────────────────────────────────────────────────────────────

    def inspect_tls(self, host: str) -> TlsAnswer:
        """The certificate a visitor would be served on port 443.

        Verification is deliberately off. An expired, self-signed or
        hostname-mismatched certificate on a look-alike domain is evidence, and
        a verifying client would refuse the handshake and record nothing. The
        certificate is parsed, never trusted.
        """
        cached = cache.get(_key("tls", host))
        if cached is not None:
            return cached

        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE

        der: bytes | None = None
        try:
            with (
                socket.create_connection(
                    (host, 443), timeout=settings.FEED_TLS_TIMEOUT
                ) as raw,
                context.wrap_socket(raw, server_hostname=host) as tls,
            ):
                der = tls.getpeercert(binary_form=True)
        except (OSError, ssl.SSLError) as exc:
            logger.info("tls inspection for %s failed: %s", host, exc)

        if not der:
            answer = TlsAnswer(host=host, has_certificate=False, synthetic=False)
            cache.set(_key("tls", host), answer, timeout=settings.TLS_CACHE_TTL)
            return answer

        certificate = x509.load_der_x509_certificate(der)
        answer = TlsAnswer(
            host=host,
            has_certificate=True,
            issuer=self._common_name(certificate.issuer),
            subject=self._common_name(certificate.subject),
            sans=self._sans(certificate),
            not_before=certificate.not_valid_before_utc,
            not_after=certificate.not_valid_after_utc,
            # The certificate's own start date is the closest thing to a first
            # sighting available without the CT log, which is the next slice.
            first_seen_at=certificate.not_valid_before_utc,
            synthetic=False,
        )
        cache.set(_key("tls", host), answer, timeout=settings.TLS_CACHE_TTL)
        self._note(ok=True)
        return answer

    @staticmethod
    def _common_name(name: x509.Name) -> str:
        attributes = name.get_attributes_for_oid(NameOID.COMMON_NAME)
        if attributes:
            return str(attributes[0].value)
        organisations = name.get_attributes_for_oid(NameOID.ORGANIZATION_NAME)
        return str(organisations[0].value) if organisations else ""

    @staticmethod
    def _sans(certificate: x509.Certificate) -> tuple[str, ...]:
        try:
            extension = certificate.extensions.get_extension_for_oid(
                ExtensionOID.SUBJECT_ALTERNATIVE_NAME
            )
        except x509.ExtensionNotFound:
            return ()
        return tuple(extension.value.get_values_for_type(x509.DNSName))

    # ── Network (ASN and country) ─────────────────────────────────────────

    def lookup_network(self, ip: str) -> NetworkAnswer:
        """ASN and country for an address, over Team Cymru's DNS service.

        DNS rather than an HTTP geolocation API: it needs no key, has no free
        tier to exhaust, and keeps one fewer third party in the data path
        (A-17). IPv6 uses a different zone and is not wired yet, so an IPv6
        address returns an empty answer rather than a wrong one.
        """
        if ":" in ip or ip.count(".") != 3:
            return NetworkAnswer(ip=ip, synthetic=False)

        cached = cache.get(_key("net", ip))
        if cached is not None:
            return cached

        reversed_ip = ".".join(reversed(ip.split(".")))
        records = self._records(f"{reversed_ip}.origin.asn.cymru.com", "TXT")
        if not records:
            return NetworkAnswer(ip=ip, synthetic=False)

        # "13335 | 104.16.0.0/12 | US | arin | 2010-07-14"
        fields = [part.strip() for part in records[0].strip('"').split("|")]
        asn = fields[0].split()[0] if fields and fields[0] else ""
        country = fields[2] if len(fields) > 2 else ""

        as_name = ""
        if asn:
            name_records = self._records(f"AS{asn}.asn.cymru.com", "TXT")
            if name_records:
                name_fields = [p.strip() for p in name_records[0].strip('"').split("|")]
                as_name = name_fields[-1] if name_fields else ""

        answer = NetworkAnswer(
            ip=ip,
            asn=f"AS{asn}" if asn else "",
            as_name=as_name,
            country=country,
            synthetic=False,
        )
        cache.set(_key("net", ip), answer, timeout=settings.NETWORK_CACHE_TTL)
        return answer

    # ── Reputation ────────────────────────────────────────────────────────

    def check_reputation(self, url: str) -> ReputationAnswer:
        """VirusTotal's free tier, when a key is configured.

        With no key the verdict is ``unknown``, never ``harmless``. The scoring
        engine weights `malicious` and `suspicious` and ignores the other two,
        so an unconfigured source contributes nothing rather than contributing
        a clean bill of health nobody issued.
        """
        key = settings.VIRUSTOTAL_API_KEY
        if not key:
            return ReputationAnswer(url=url, verdict="unknown", synthetic=False)

        cached = cache.get(_key("rep", url))
        if cached is not None:
            return cached

        identifier = base64.urlsafe_b64encode(url.encode()).decode().rstrip("=")
        try:
            response = self.client.get(
                f"https://www.virustotal.com/api/v3/urls/{identifier}",
                headers={"x-apikey": key},
            )
        except httpx.HTTPError as exc:
            logger.info("reputation lookup for %s failed: %s", url, exc)
            return ReputationAnswer(url=url, verdict="unknown", synthetic=False)

        if response.status_code != 200:
            # A 404 means nobody has ever submitted this URL, which is an
            # absence rather than a clean verdict. Everything else is noise.
            answer = ReputationAnswer(url=url, verdict="unknown", synthetic=False)
            if response.status_code == 404:
                cache.set(_key("rep", url), answer, timeout=settings.REPUTATION_CACHE_TTL)
            return answer

        stats = response.json().get("data", {}).get("attributes", {}).get("last_analysis_stats", {})
        malicious = int(stats.get("malicious", 0) or 0)
        suspicious = int(stats.get("suspicious", 0) or 0)
        total = sum(int(value or 0) for value in stats.values())

        if malicious:
            verdict = "malicious"
        elif suspicious:
            verdict = "suspicious"
        elif total:
            verdict = "harmless"
        else:
            verdict = "unknown"

        answer = ReputationAnswer(
            url=url,
            verdict=verdict,
            detections=malicious + suspicious,
            total_engines=total,
            scanned_at=timezone.now() if total else None,
            synthetic=False,
        )
        cache.set(_key("rep", url), answer, timeout=settings.REPUTATION_CACHE_TTL)
        return answer
